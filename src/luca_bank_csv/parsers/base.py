"""Base parser interface and shared data models."""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from luca_bank_csv.core.cleaner import normalize_whitespace

_EXCEL_EPOCH = date(1899, 12, 30)
_CURRENCY_SUFFIX_RE = re.compile(r"\s*(?:TL|TRY|USD|EUR|GBP|CHF|₺|\$|€)\s*$", re.IGNORECASE)
_DATE_FORMATS = (
    "%d.%m.%Y",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d/%m/%Y",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%d-%m-%Y",
)


@dataclass
class RawTransaction:
    """Single transaction extracted from a bank statement before rule processing."""

    date: date
    amount: Decimal
    doc_no: str
    description: str
    tx_type: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedStatement:
    """Structured representation of a parsed bank statement."""

    bank: str
    iban: str
    account_no: str = ""
    currency: str = "TRY"
    transactions: list[RawTransaction] = field(default_factory=list)
    statement_date: date | None = None

    def effective_date(self) -> date:
        """Return explicit statement date, latest transaction date, or today."""
        if self.statement_date is not None:
            return self.statement_date
        if self.transactions:
            return max(tx.date for tx in self.transactions)
        return date.today()


@dataclass
class ProcessedTransaction:
    """Transaction ready to be formatted and written to a Luca CSV file."""

    date: date
    amount: Decimal
    doc_no: str
    description: str
    matched_rule: str
    raw_description: str = ""


class BankParser(ABC):
    """Abstract base class for bank statement parsers.

    New bank parsers (Excel, CSV, or PDF via ``pdfplumber``) should subclass this
    and be registered in ``luca_bank_csv.parsers.detector``.
    """

    bank_name: str = "Unknown"
    supported_extensions: tuple[str, ...] = (".xlsx", ".csv")

    @abstractmethod
    def can_parse(self, path: Path) -> bool:
        """Return True if this parser recognizes ``path`` as a supported statement."""

    @abstractmethod
    def parse(self, path: Path) -> ParsedStatement:
        """Parse ``path`` into a ``ParsedStatement``."""


def parse_date(value: Any) -> date | None:
    """Parse common Turkish/ISO/Excel date values into a ``datetime.date``."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 20000 <= value <= 80000:
            return _EXCEL_EPOCH + timedelta(days=int(value))
        return None

    text = normalize_whitespace(str(value))
    if not text:
        return None

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    # Try date portion only if followed by unexpected time/zone suffix.
    token = text.split(" ")[0]
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(token, fmt).date()
        except ValueError:
            continue
    return None


def _extract_sign(text: str) -> tuple[str, bool]:
    """Strip leading/trailing sign indicators and return ``(unsigned_text, is_negative)``."""
    if text.endswith("-"):
        return text[:-1].strip(), True
    if text.startswith("-"):
        return text[1:].strip(), True
    if text.startswith("+"):
        return text[1:].strip(), False
    return text, False


def _normalize_number_separators(text: str) -> str:
    """Disambiguate Turkish (``1.250,50``) and English (``1,250.50``) decimal formats."""
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            return text.replace(".", "").replace(",", ".")
        return text.replace(",", "")
    if "," in text:
        parts = text.split(",")
        return (
            f"{parts[0]}.{parts[1]}"
            if len(parts) == 2 and len(parts[1]) <= 2
            else text.replace(",", "")
        )
    if "." in text:
        parts = text.split(".")
        return text.replace(".", "") if len(parts) > 2 else text
    return text


def parse_amount(value: Any) -> Decimal | None:
    """Parse Turkish or numeric monetary amounts into a ``Decimal``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"Sonlu olmayan parasal değer reddedildi: {value!r}")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Sonlu olmayan parasal değer reddedildi: {value!r}")
        return Decimal(str(value))

    text = _CURRENCY_SUFFIX_RE.sub("", normalize_whitespace(str(value))).strip()
    text, negative = _extract_sign(text)
    text = text.replace(" ", "")
    if not text:
        return None

    normalized = _normalize_number_separators(text)
    try:
        dec = Decimal(normalized)
    except InvalidOperation:
        return None
    if not dec.is_finite():
        raise ValueError(f"Sonlu olmayan parasal değer reddedildi: {value!r}")
    return -abs(dec) if negative else dec
