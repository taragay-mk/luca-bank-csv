"""Text cleaning, SQL safety, noise removal, and FX rate preservation."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

MAX_DESCRIPTION_LENGTH = 99

# Characters that cause Luca "Banka SQL Exception (Update)" or break CSV structure.
_SQL_FORBIDDEN_RE = re.compile(r"['\"\\;%]+")

# Normalize non-breaking / exotic spaces, tabs, and line breaks.
_WHITESPACE_RE = re.compile(r"[\r\n\t\xa0\u2007\u202f\u200b]+")
_MULTI_SPACE_RE = re.compile(r" {2,}")

# Unicode punctuation & symbols that violate SQL safety, cp1254 encoding, or Luca conventions.
_UNICODE_REPLACEMENTS = str.maketrans(
    {
        "\u20ba": "TL",  # ₺
        "\u20ac": "EUR",  # €
        "\u2018": "",  # ‘
        "\u2019": "",  # ’
        "\u201c": "",  # “
        "\u201d": "",  # ”
        "\u2013": "-",  # –
        "\u2014": "-",  # —
        "\u2026": "...",  # …
    }
)

# Turkish-aware case mapping tables.
_TR_LOWER_MAP = str.maketrans({"I": "ı", "İ": "i"})
_TR_UPPER_MAP = str.maketrans({"i": "İ", "ı": "I"})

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

_PRESERVED_DOT_SUFFIX_RE = re.compile(r"(?:A\.Ş\.|LTD\.\s*ŞTİ\.|ŞTİ\.|YETK\.)$", re.IGNORECASE)

# FX buy/sell rate patterns (must always be preserved during truncation).
_FX_RATE_RE = re.compile(
    r"(?:"
    r"D[öoÖO]v[İiIı]z\s+(?:Sat[ıiİI][şsŞS]|Al[ıiİI][şsŞS])\s+Kur(?:u)?\s*:?\s*\d+[.,]\d+"
    r"|(?<!\w)Kur(?:u)?\s*:\s*\d+[.,]\d+"
    r")",
    re.UNICODE,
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
_SCIENTIFIC_OR_DOT_ZERO_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?[eE][+-]?\d+$|^[+-]?\d+\.0+$")


def tr_lower(text: str) -> str:
    """Lowercase text with Turkish I/İ rules."""
    return text.translate(_TR_LOWER_MAP).lower()


def tr_upper(text: str) -> str:
    """Uppercase text with Turkish i/ı rules."""
    return text.translate(_TR_UPPER_MAP).upper()


def strip_sql_forbidden(text: str) -> str:
    """Remove characters forbidden by Luca SQL updates and CSV formatting."""
    return _SQL_FORBIDDEN_RE.sub("", text)


def normalize_whitespace(text: str) -> str:
    """Replace line breaks, tabs, and non-breaking spaces with single spaces."""
    text = text.translate(_UNICODE_REPLACEMENTS)
    text = _WHITESPACE_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    return text.strip()


def apply_abbreviations(text: str) -> str:
    """Apply standard Turkish corporate and legal abbreviations."""
    for pattern, replacement in _ABBREVIATIONS:
        text = pattern.sub(replacement, text)
    return text


def _strip_edge_punct(text: str) -> str:
    """Strip stray edge punctuation while preserving trailing abbreviation dots."""
    text = text.lstrip(" ,.-:/").rstrip(" ,-:/")
    while text.endswith(".") and not _PRESERVED_DOT_SUFFIX_RE.search(text):
        text = text[:-1].rstrip(" ,-:/")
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
    text = _strip_edge_punct(text)
    # Clean dangling comma/colon right before a dash separator (keep abbreviation dots).
    text = re.sub(r"[,:]\s*-", " -", text)
    text = re.sub(r"-\s*[,.:]", "- ", text)
    return _strip_edge_punct(_MULTI_SPACE_RE.sub(" ", text))


def extract_fx_rate(text: str) -> tuple[str, str | None]:
    """Extract an FX buy/sell rate clause from text before cleaning or truncation.

    Returns ``(text_without_fx_rate, fx_rate_or_none)``.
    """
    normalized = normalize_whitespace(strip_sql_forbidden(text))
    match = _FX_RATE_RE.search(normalized)
    if not match:
        return normalized, None

    fx_rate = normalize_whitespace(match.group(0))
    without = (normalized[: match.start()] + " " + normalized[match.end() :]).strip()
    without = _strip_edge_punct(_MULTI_SPACE_RE.sub(" ", without))
    return without, fx_rate


def _format_decimal_plain(dec: Decimal) -> str:
    """Format a ``Decimal`` without scientific notation or trailing ``.0``."""
    if dec == dec.to_integral_value():
        return str(int(dec))
    return format(dec, "f").rstrip("0").rstrip(".")


def normalize_doc_no(value: Any) -> str:
    """Convert a transaction/document number to plain text without ``.0`` or exponent."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value:  # NaN
            return ""
        return str(int(value)) if value.is_integer() else _format_decimal_plain(Decimal(str(value)))
    if isinstance(value, Decimal):
        return _format_decimal_plain(value)

    raw = normalize_whitespace(str(value))
    if not raw:
        return ""
    if _SCIENTIFIC_OR_DOT_ZERO_RE.match(raw):
        try:
            return _format_decimal_plain(Decimal(raw))
        except InvalidOperation:
            pass
    return raw


def clean_doc_no(value: Any) -> str:
    """Normalize and SQL/cp1254-sanitize an ``Evrak No`` value."""
    if isinstance(value, str):
        value = strip_sql_forbidden(value)
    return sanitize_cp1254(normalize_whitespace(strip_sql_forbidden(normalize_doc_no(value))))


def sanitize_cp1254(text: str) -> str:
    """Normalize common symbols and drop rare characters outside cp1254."""
    text = text.translate(_UNICODE_REPLACEMENTS)
    try:
        text.encode("cp1254")
        return text
    except UnicodeEncodeError:
        return text.encode("cp1254", errors="ignore").decode("cp1254")


def clean_text(text: str, *, strip_noise: bool = True, preserve_fx: bool = True) -> str:
    """Clean description text for Luca compatibility without applying length truncation."""
    if not text:
        return ""
    base = normalize_whitespace(strip_sql_forbidden(text))
    fx_rate: str | None = None
    if preserve_fx:
        base, fx_rate = extract_fx_rate(base)

    base = apply_abbreviations(base)
    if strip_noise:
        base = remove_noise(base)
    base = normalize_whitespace(strip_sql_forbidden(base))
    base = sanitize_cp1254(base)

    if fx_rate:
        fx_rate = sanitize_cp1254(normalize_whitespace(strip_sql_forbidden(fx_rate)))
        if base:
            return f"{base} {fx_rate}"
        return fx_rate
    return base


def _shorten_prefix(prefix: str, max_len: int) -> str:
    """Shorten prefix cleanly to fit within ``max_len`` characters."""
    if max_len <= 0:
        return ""
    prefix = _strip_edge_punct(prefix)
    if len(prefix) <= max_len:
        return prefix

    cut = prefix[:max_len]
    # Prefer breaking at a word boundary if it doesn't discard too much text.
    last_space = cut.rfind(" ")
    if last_space >= max(10, int(max_len * 0.7)):
        candidate = _strip_edge_punct(cut[:last_space])
        if candidate:
            return candidate
    return _strip_edge_punct(cut)


def truncate_with_fx(
    text: str,
    max_len: int = MAX_DESCRIPTION_LENGTH,
    fx_rate: str | None = None,
) -> str:
    """Truncate text to ``max_len`` while NEVER cutting an FX buy/sell rate clause."""
    cleaned = sanitize_cp1254(normalize_whitespace(strip_sql_forbidden(text)))

    if fx_rate is None:
        prefix, extracted_fx = extract_fx_rate(cleaned)
        fx_rate = extracted_fx
    else:
        fx_rate = sanitize_cp1254(normalize_whitespace(strip_sql_forbidden(fx_rate)))
        # Ensure we do not duplicate the FX rate if already present in text.
        prefix = cleaned.replace(fx_rate, " ")
        prefix, _ = extract_fx_rate(prefix)
        prefix = _strip_edge_punct(normalize_whitespace(prefix))

    if not fx_rate:
        return _shorten_prefix(cleaned, max_len)

    if len(fx_rate) >= max_len:
        return fx_rate[:max_len]

    if not prefix:
        return fx_rate

    separator = " "
    full = f"{prefix}{separator}{fx_rate}"
    if len(full) <= max_len:
        return full

    budget = max_len - len(separator) - len(fx_rate)
    short_prefix = _shorten_prefix(prefix, budget)
    if not short_prefix:
        return fx_rate
    return f"{short_prefix}{separator}{fx_rate}"
