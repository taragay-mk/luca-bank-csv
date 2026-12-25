"""Bank description cleaning: abbreviations, noise removal, and public facade.

Character-level safety lives in ``sanitize.py``, ``Evrak No`` handling in ``doc_no.py``,
and FX rate preservation in ``fx.py``. All public helpers are re-exported here for
backward compatibility.
"""

from __future__ import annotations

import re

from luca_bank_csv.core.doc_no import clean_doc_no, normalize_doc_no
from luca_bank_csv.core.fx import (
    MAX_DESCRIPTION_LENGTH,
    extract_fx_rate,
    strip_edge_punct,
    truncate_with_fx,
)
from luca_bank_csv.core.sanitize import (
    is_edefter_safe,
    normalize_symbols,
    normalize_whitespace,
    sanitize_cp1254,
    sanitize_identifier,
    sanitize_text,
    strip_control_chars,
    strip_edefter_forbidden,
    strip_sql_forbidden,
    tr_lower,
    tr_upper,
)

# Backwards-compatible alias for internal callers.
_strip_edge_punct = strip_edge_punct

_MULTI_SPACE_RE = re.compile(r" {2,}")

# Standard Turkish corporate/legal abbreviations (Turkish case-insensitive).
_ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b[Aa][Nn][Oo][Nn][İiIı][Mm]\s+[ŞşSs][İiIı][Rr][Kk][Ee][Tt][İiIı]\.?(?=\s|$|[,.\-)/])"
        ),
        "A.Ş.",
    ),
    (
        re.compile(
            r"\b[Ll][İiIı][Mm][İiIı][Tt][Ee][Dd]\s+[ŞşSs][İiIı][Rr][Kk][Ee][Tt][İiIı]\.?(?=\s|$|[,.\-)/])"
        ),
        "LTD. ŞTİ.",
    ),
    (
        re.compile(
            r"\b[Yy][Ee][Tt][Kk][İiIı][Ll][Ee][Nn][Dd][İiIı][Rr][İiIı][Ll][Mm][İiIı][ŞşSs]\b"
        ),
        "YETK.",
    ),
)

# Noise patterns to strip from descriptions.
_IBAN_RE = re.compile(r"\bTR\s*\d{2}(?:\s*\d{4}){5}\s*\d{2}\b", re.IGNORECASE)
_VN_RE = re.compile(
    r"(?:\.|\s|^)(?:V\.?N\.?|VKN|TCKN)\s*:?\s*\d{10,11}(?=\s|[.,\-)/]|$)",
    re.IGNORECASE,
)
_VD_RE = re.compile(
    r"(?:\.|\s|^)(?:V\.?D\.?)\s*:\s*[^.,;\-\r\n]+?(?=\s*(?:\.?\s*(?:V\.?N\.?|VKN|Sorgu|Ref|TR\d)|[.,;\-]|$))",
    re.IGNORECASE,
)
_QUERY_NO_RE = re.compile(
    r"(?:Sorgu\s*(?:No|Numaras[ıi])?|Ref(?:erans)?\s*(?:No|Numaras[ıi])?|Fi[şs]\s*No|M[üu][şs]teri\s*No)\s*:?\s*[A-Za-z0-9\-/]+",
    re.IGNORECASE,
)
_BRANCH_LABEL_RE = re.compile(
    r"(?:^|[\s,.\-])(?:[ŞşSs]ube(?:\s+Ad[ıi])?|[ŞşSs][Bb]\.?)\s*:\s*[^.,;\-\r\n]+?(?=\s*(?:[.,;\-]|V\.?N\.?|V\.?D\.?|Sorgu|TR\d|$))",
    re.IGNORECASE,
)
_BRANCH_SUFFIX_RE = re.compile(
    r"(?<=\s)(?!A\.Ş\.|LTD\.|ŞTİ\.|TİCARET|SANAYİ|HOLDİNG|BANKASI)[A-ZÇĞİÖŞÜa-zçğıöşü0-9]+\s+"
    r"(?:[ŞşSs][Uu][Bb][Ee][Ss][İiIı]|[ŞşSs][Bb]\.)(?=\s|[.,\-)/]|$)"
)

_EMPTY_PARENS_RE = re.compile(r"\(\s*\)")
_ORPHAN_DASH_RE = re.compile(r"(?:\s*-\s*){2,}")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:])")


def apply_abbreviations(text: str) -> str:
    """Apply standard Turkish corporate and legal abbreviations."""
    for pattern, replacement in _ABBREVIATIONS:
        text = pattern.sub(replacement, text)
    return text


def remove_noise(text: str) -> str:
    """Remove branch names, tax office/number labels, query numbers, and IBANs."""
    text = _IBAN_RE.sub(" ", text)
    text = _VD_RE.sub(" ", text)
    text = _VN_RE.sub(" ", text)
    text = _QUERY_NO_RE.sub(" ", text)
    text = _BRANCH_LABEL_RE.sub(" ", text)
    text = _BRANCH_SUFFIX_RE.sub(" ", text)
    text = _EMPTY_PARENS_RE.sub(" ", text)
    text = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)
    text = _ORPHAN_DASH_RE.sub(" - ", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    # Remove stray leading/trailing separators created after stripping tokens.
    text = strip_edge_punct(text)
    # Clean dangling comma/colon right before a dash separator (keep abbreviation dots).
    text = re.sub(r"[,:]\s*-", " -", text)
    text = re.sub(r"-\s*[,.:]", "- ", text)
    return strip_edge_punct(_MULTI_SPACE_RE.sub(" ", text))


def clean_text(text: str, *, strip_noise: bool = True, preserve_fx: bool = True) -> str:
    """Clean description text for Luca SQL, e-Defter XML, and cp1254 safety."""
    if not text:
        return ""
    base = sanitize_text(text)
    fx_rate: str | None = None
    if preserve_fx:
        base, fx_rate = extract_fx_rate(base)

    base = apply_abbreviations(base)
    if strip_noise:
        base = remove_noise(base)
    base = sanitize_text(base)

    if fx_rate:
        fx_rate = sanitize_text(fx_rate)
        if base:
            return f"{base} {fx_rate}"
        return fx_rate
    return base


__all__ = [
    "MAX_DESCRIPTION_LENGTH",
    "apply_abbreviations",
    "clean_doc_no",
    "clean_text",
    "extract_fx_rate",
    "is_edefter_safe",
    "normalize_doc_no",
    "normalize_symbols",
    "normalize_whitespace",
    "remove_noise",
    "sanitize_cp1254",
    "sanitize_identifier",
    "sanitize_text",
    "strip_control_chars",
    "strip_edge_punct",
    "strip_edefter_forbidden",
    "strip_sql_forbidden",
    "tr_lower",
    "tr_upper",
    "truncate_with_fx",
]
