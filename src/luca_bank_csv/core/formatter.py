"""Luca MMP CSV formatter: cp1254 encoding, CRLF, semicolon, Turkish numbers."""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from luca_bank_csv.core.cleaner import (
    MAX_DESCRIPTION_LENGTH,
    clean_doc_no,
    sanitize_cp1254,
    strip_control_chars,
    truncate_with_fx,
)

if TYPE_CHECKING:
    from luca_bank_csv.parsers.base import ProcessedTransaction

ENCODING = "cp1254"
LINE_ENDING = "\r\n"
DELIMITER = ";"
CSV_HEADER = ("Tarih", "Tutar", "Evrak No", "Açıklama")
REVIEW_HEADER = ("Tarih", "Tutar", "Evrak No", "Açıklama", "Ham Açıklama", "Kural")

_QUANT = Decimal("0.01")
_NON_ALNUM_RE = re.compile(r"[^A-Z0-9]+")


def format_turkish_date(value: date) -> str:
    """Format a date as ``GG.AA.YYYY``."""
    return value.strftime("%d.%m.%Y")


def format_turkish_amount(amount: Decimal | int | float | str) -> str:
    """Format a monetary amount using Turkish separators (e.g. ``1.250,50``, ``-850,00``)."""
    dec = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    quantized = dec.quantize(_QUANT, rounding=ROUND_HALF_UP)

    if quantized == 0:
        return "0,00"

    sign = "-" if quantized < 0 else ""
    abs_val = abs(quantized)
    # Standard English format: 1,250.50 -> swap separators to 1.250,50
    eng = f"{abs_val:,.2f}"
    tr = eng.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{sign}{tr}"


def normalize_iban(iban: str) -> str:
    """Normalize IBAN for filenames (uppercase alphanumeric, no spaces)."""
    cleaned = _NON_ALNUM_RE.sub("", iban.upper().strip())
    return cleaned or "HESAP"


def build_output_filename(statement_date: date, iban: str, seq: int) -> str:
    """Build ``YYYYAAGG_{IBAN}_{SEQ:03d}.csv`` filename."""
    date_part = statement_date.strftime("%Y%m%d")
    iban_part = normalize_iban(iban)
    return f"{date_part}_{iban_part}_{seq:03d}.csv"


def resolve_output_path(output_dir: Path, statement_date: date, iban: str) -> Path:
    """Return the first non-existing ``YYYYAAGG_{IBAN}_{SEQ:03d}.csv`` path in ``output_dir``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    seq = 1
    while True:
        candidate = output_dir / build_output_filename(statement_date, iban, seq)
        if not candidate.exists():
            return candidate
        seq += 1


def format_csv_row(tx: ProcessedTransaction) -> str:
    """Serialize a single ``ProcessedTransaction`` into a semicolon-delimited Luca row."""
    date_str = format_turkish_date(tx.date)
    amount_str = format_turkish_amount(tx.amount)
    doc_no = clean_doc_no(tx.doc_no)
    description = truncate_with_fx(tx.description, max_len=MAX_DESCRIPTION_LENGTH)
    return DELIMITER.join((date_str, amount_str, doc_no, description))


def render_luca_csv(rows: list[ProcessedTransaction]) -> bytes:
    """Render processed transactions to ``cp1254``-encoded CSV bytes with CRLF endings."""
    lines = [DELIMITER.join(CSV_HEADER)]
    lines.extend(format_csv_row(row) for row in rows)
    payload = sanitize_cp1254(LINE_ENDING.join(lines) + LINE_ENDING)
    return payload.encode(ENCODING, errors="replace")


def write_luca_csv(rows: list[ProcessedTransaction], output_path: Path) -> Path:
    """Write processed transactions to a Luca-compatible CSV file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(render_luca_csv(rows))
    return output_path


def write_review_csv(rows: list[ProcessedTransaction], main_output_path: Path) -> Path:
    """Write only ``UNMATCHED`` transactions to ``<stem>_review.csv`` for inspection."""
    review_path = main_output_path.with_name(f"{main_output_path.stem}_review.csv")
    lines = [DELIMITER.join(REVIEW_HEADER)]
    for tx in rows:
        date_str = format_turkish_date(tx.date)
        amount_str = format_turkish_amount(tx.amount)
        doc_no = clean_doc_no(tx.doc_no)
        desc = truncate_with_fx(tx.description, max_len=MAX_DESCRIPTION_LENGTH)
        raw_desc = sanitize_cp1254(
            strip_control_chars(
                tx.raw_description.replace("\r", " ")
                .replace("\n", " ")
                .replace(DELIMITER, " ")
                .strip()
            )
        )
        rule = sanitize_cp1254(tx.matched_rule)
        lines.append(DELIMITER.join((date_str, amount_str, doc_no, desc, raw_desc, rule)))
    payload = sanitize_cp1254(LINE_ENDING.join(lines) + LINE_ENDING)
    review_path.parent.mkdir(parents=True, exist_ok=True)
    review_path.write_bytes(payload.encode(ENCODING, errors="replace"))
    return review_path
