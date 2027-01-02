"""Normalization and sanitization for transaction/document numbers (``Evrak No``)."""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from luca_bank_csv.core.sanitize import normalize_whitespace, sanitize_identifier

_SCIENTIFIC_OR_DOT_ZERO_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?[eE][+-]?\d+$|^[+-]?\d+\.0+$")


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
        if not math.isfinite(value):
            return ""
        return str(int(value)) if value.is_integer() else _format_decimal_plain(Decimal(str(value)))
    if isinstance(value, Decimal):
        if not value.is_finite():
            return ""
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
    """Normalize and SQL/e-Defter/cp1254-sanitize an ``Evrak No`` value."""
    if isinstance(value, str):
        value = sanitize_identifier(value)
    return sanitize_identifier(normalize_doc_no(value))
