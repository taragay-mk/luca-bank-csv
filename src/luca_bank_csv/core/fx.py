"""FX buy/sell rate extraction and length-safe truncation."""

from __future__ import annotations

import re

from luca_bank_csv.core.sanitize import normalize_whitespace, sanitize_text

MAX_DESCRIPTION_LENGTH = 99

# FX buy/sell rate patterns (must always be preserved during truncation).
_FX_RATE_RE = re.compile(
    r"(?:"
    r"D[öoÖO]v[İiIı]z\s+(?:Sat[ıiİI][şsŞS]|Al[ıiİI][şsŞS])\s+Kur(?:u)?\s*:?\s*\d+[.,]\d+"
    r"|(?<!\w)Kur(?:u)?\s*:\s*\d+[.,]\d+"
    r")",
    re.UNICODE,
)

_PRESERVED_DOT_SUFFIX_RE = re.compile(r"(?:A\.Ş\.|LTD\.\s*ŞTİ\.|ŞTİ\.|YETK\.)$", re.IGNORECASE)
_MULTI_SPACE_RE = re.compile(r" {2,}")


def strip_edge_punct(text: str) -> str:
    """Strip stray edge punctuation while preserving trailing abbreviation dots."""
    text = text.lstrip(" ,.-:/").rstrip(" ,-:/")
    while text.endswith(".") and not _PRESERVED_DOT_SUFFIX_RE.search(text):
        text = text[:-1].rstrip(" ,-:/")
    return text


def extract_fx_rate(text: str) -> tuple[str, str | None]:
    """Extract an FX buy/sell rate clause from text before cleaning or truncation.

    Returns ``(text_without_fx_rate, fx_rate_or_none)``.
    """
    normalized = sanitize_text(text)
    match = _FX_RATE_RE.search(normalized)
    if not match:
        return normalized, None

    fx_rate = normalize_whitespace(match.group(0))
    without = (normalized[: match.start()] + " " + normalized[match.end() :]).strip()
    without = strip_edge_punct(_MULTI_SPACE_RE.sub(" ", without))
    return without, fx_rate


def _shorten_prefix(prefix: str, max_len: int) -> str:
    """Shorten prefix cleanly to fit within ``max_len`` characters."""
    if max_len <= 0:
        return ""
    prefix = strip_edge_punct(prefix)
    if len(prefix) <= max_len:
        return prefix

    cut = prefix[:max_len]
    # Prefer breaking at a word boundary if it doesn't discard too much text.
    last_space = cut.rfind(" ")
    if last_space >= max(10, int(max_len * 0.7)):
        candidate = strip_edge_punct(cut[:last_space])
        if candidate:
            return candidate
    return strip_edge_punct(cut)


def truncate_with_fx(
    text: str,
    max_len: int = MAX_DESCRIPTION_LENGTH,
    fx_rate: str | None = None,
) -> str:
    """Truncate text to ``max_len`` while NEVER cutting an FX buy/sell rate clause."""
    cleaned = sanitize_text(text)

    if fx_rate is None:
        prefix, extracted_fx = extract_fx_rate(cleaned)
        fx_rate = extracted_fx
    else:
        fx_rate = sanitize_text(fx_rate)
        # Ensure we do not duplicate the FX rate if already present in text.
        prefix = cleaned.replace(fx_rate, " ")
        prefix, _ = extract_fx_rate(prefix)
        prefix = strip_edge_punct(normalize_whitespace(prefix))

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
