"""Low-level text sanitization for Luca SQL, GİB e-Defter XML, and cp1254 safety.

Keeping all character-level rules in one module ensures every future bank parser
and output formatter shares a single source of truth.
"""

from __future__ import annotations

import re

# Characters that cause Luca "Banka SQL Exception (Update)" or break CSV structure.
_SQL_FORBIDDEN_RE = re.compile(r"['\"\\;%]+")

# XML 1.0 disallowed C0/C1 control characters, surrogates, non-characters,
# and invisible Unicode formatting characters (BOM, zero-width, soft hyphen, bidi).
_CONTROL_AND_INVISIBLE_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f"
    r"\ud800-\udfff\ufeff\ufffe\uffff]+"
)

# XML / GİB e-Defter / Luca E-Defter Yardımcısı flagged characters.
_AMP_BETWEEN_RE = re.compile(r"(?<=[^\s&])\s*&+\s*(?=[^\s&])")
_EDEFTER_SPACE_RE = re.compile(r"[<>|]+")
_EDEFTER_FORBIDDEN_RE = re.compile(r"[<>&{}\[\]~`^|\ufffd]+")

# Normalize non-breaking / exotic spaces, tabs, and line breaks.
_WHITESPACE_RE = re.compile(r"[\r\n\t\xa0\u2007\u202f]+")
_MULTI_SPACE_RE = re.compile(r" {2,}")

# Unicode punctuation & symbols normalized before SQL/cp1254 stripping.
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

# Combined detector used by `is_edefter_safe`.
_UNSAFE_EDEFTER_CHECK_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f"
    r"\ud800-\udfff\ufeff\ufffd\ufffe\uffff"
    r"'\"\\;%<>&{}\[\]~`^|]"
)


def tr_lower(text: str) -> str:
    """Lowercase text with Turkish I/İ rules."""
    return text.translate(_TR_LOWER_MAP).lower()


def tr_upper(text: str) -> str:
    """Uppercase text with Turkish i/ı rules."""
    return text.translate(_TR_UPPER_MAP).upper()


def normalize_symbols(text: str) -> str:
    """Normalize common currency symbols and Unicode punctuation."""
    return text.translate(_UNICODE_REPLACEMENTS)


def strip_control_chars(text: str) -> str:
    """Remove XML 1.0 invalid control chars, surrogates, and invisible format chars."""
    return _CONTROL_AND_INVISIBLE_RE.sub("", text)


def normalize_whitespace(text: str) -> str:
    """Replace line breaks, tabs, and non-breaking spaces with single spaces."""
    text = normalize_symbols(text)
    text = strip_control_chars(text)
    text = _WHITESPACE_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    return text.strip()


def strip_sql_forbidden(text: str) -> str:
    """Remove characters forbidden by Luca SQL updates and CSV formatting."""
    return _SQL_FORBIDDEN_RE.sub("", text)


def strip_edefter_forbidden(text: str, *, replace_amp_with_ve: bool = True) -> str:
    """Remove characters rejected by GİB e-Defter / Luca E-Defter Yardımcısı XML checks.

    When ``replace_amp_with_ve`` is True, ``&`` between non-whitespace tokens is
    converted to ``" ve "`` (e.g. ``A&B`` -> ``A ve B``) and ``<``/``>``/``|`` become
    spaces before removing remaining forbidden characters.
    """
    text = strip_control_chars(text)
    if replace_amp_with_ve:
        text = _AMP_BETWEEN_RE.sub(" ve ", text)
        text = _EDEFTER_SPACE_RE.sub(" ", text)
    return _EDEFTER_FORBIDDEN_RE.sub("", text)


def sanitize_cp1254(text: str) -> str:
    """Normalize common symbols and drop rare characters outside cp1254."""
    text = normalize_symbols(text)
    try:
        text.encode("cp1254")
        return text
    except UnicodeEncodeError:
        return text.encode("cp1254", errors="ignore").decode("cp1254")


def sanitize_text(text: str) -> str:
    """Run the full Luca SQL + GİB e-Defter + cp1254 sanitization pipeline on free text."""
    text = normalize_symbols(text)
    text = strip_control_chars(text)
    text = strip_sql_forbidden(text)
    text = strip_edefter_forbidden(text, replace_amp_with_ve=True)
    text = normalize_whitespace(text)
    return sanitize_cp1254(text)


def sanitize_identifier(text: str) -> str:
    """Sanitize identifier fields (e.g. ``Evrak No``) without expanding ``&`` to ``ve``."""
    text = normalize_symbols(text)
    text = strip_control_chars(text)
    text = strip_sql_forbidden(text)
    text = strip_edefter_forbidden(text, replace_amp_with_ve=False)
    text = normalize_whitespace(text)
    return sanitize_cp1254(text)


def is_edefter_safe(text: str) -> bool:
    """Return True if ``text`` contains no SQL- or e-Defter/XML-forbidden characters."""
    if _UNSAFE_EDEFTER_CHECK_RE.search(text):
        return False
    try:
        text.encode("cp1254")
    except UnicodeEncodeError:
        return False
    return True
