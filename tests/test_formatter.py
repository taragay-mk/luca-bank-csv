"""Tests for Luca CSV formatting, cp1254 round-trip, Turkish numbers, and sequence naming."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from luca_bank_csv.core.doc_no import normalize_doc_no
from luca_bank_csv.core.formatter import (
    CSV_HEADER,
    ENCODING,
    format_turkish_amount,
    format_turkish_date,
    render_luca_csv,
    resolve_output_path,
    write_luca_csv,
)
from luca_bank_csv.parsers.base import ProcessedTransaction


def test_format_turkish_date() -> None:
    assert format_turkish_date(date(2026, 12, 15)) == "15.12.2026"
    assert format_turkish_date(date(2026, 1, 5)) == "05.01.2026"


def test_format_turkish_amount() -> None:
    assert format_turkish_amount(Decimal("1250.50")) == "1.250,50"
    assert format_turkish_amount(Decimal("-850")) == "-850,00"
    assert format_turkish_amount(Decimal("0")) == "0,00"
    assert format_turkish_amount(Decimal("-0.001")) == "0,00"
    assert format_turkish_amount(Decimal("1234567.89")) == "1.234.567,89"
    assert format_turkish_amount(Decimal("10.005")) == "10,01"


def test_sequence_auto_increment(tmp_path: Path) -> None:
    iban = "TR000001500000000000000001"
    stmt_date = date(2026, 12, 15)

    first = resolve_output_path(tmp_path, stmt_date, iban)
    assert first.name == "20261215_TR000001500000000000000001_001.csv"
    first.write_bytes(b"")

    second = resolve_output_path(tmp_path, stmt_date, iban)
    assert second.name == "20261215_TR000001500000000000000001_002.csv"
    second.write_bytes(b"")

    third = resolve_output_path(tmp_path, stmt_date, iban)
    assert third.name == "20261215_TR000001500000000000000001_003.csv"


def test_cp1254_round_trip_crlf_and_header(tmp_path: Path) -> None:
    rows = [
        ProcessedTransaction(
            date=date(2026, 12, 15),
            amount=Decimal("1250.50"),
            doc_no="123456.0",
            description="ÖRNEK ŞİRKETİ ğĞüÜşŞıİöÖçÇ - CARİ HESABA MAHSUBEN",
            matched_rule="HAVALE",
        ),
        ProcessedTransaction(
            date=date(2026, 12, 15),
            amount=Decimal("-850.00"),
            doc_no="987'654;321%",
            description=(
                "ÇOK UZUN AÇIKLAMA ÖRNEK FİRMA TİCARET İŞLEMİ "
                "LİMİTED ŞİRKETİ ÖDEMESİ Döviz Satış Kur: 49,8219"
            ),
            matched_rule="VIRMAN",
        ),
    ]

    raw_bytes = render_luca_csv(rows)
    assert b"\r\n" in raw_bytes
    assert b"\n" not in raw_bytes.replace(b"\r\n", b"")

    decoded = raw_bytes.decode(ENCODING)
    lines = decoded.split("\r\n")
    # Trailing CRLF produces final empty string element.
    assert lines[-1] == ""
    lines = lines[:-1]

    assert lines[0] == ";".join(CSV_HEADER)
    assert len(lines) == 3

    cols1 = lines[1].split(";")
    assert cols1 == [
        "15.12.2026",
        "1.250,50",
        "123456",
        "ÖRNEK ŞİRKETİ ğĞüÜşŞıİöÖçÇ - CARİ HESABA MAHSUBEN",
    ]

    cols2 = lines[2].split(";")
    assert cols2[0] == "15.12.2026"
    assert cols2[1] == "-850,00"
    assert cols2[2] == "987654321"
    assert len(cols2[3]) <= 99
    assert "Döviz Satış Kur: 49,8219" in cols2[3]
    for forbidden in ("'", '"', "\\", "%"):
        assert forbidden not in cols2[3]

    out_path = tmp_path / "test.csv"
    write_luca_csv(rows, out_path)
    assert out_path.read_bytes().decode(ENCODING) == decoded


def test_cp1254_formatter_handles_symbols_emoji_and_long_float_doc_no(tmp_path: Path) -> None:
    rows = [
        ProcessedTransaction(
            date=date(2026, 12, 15),
            amount=Decimal("2500.00"),
            doc_no="1.23456789012345e+15",
            description="Örnek ödeme 2.500 ₺ – ‘test’ 🎉",
            matched_rule="HAVALE",
        ),
        ProcessedTransaction(
            date=date(2026, 12, 15),
            amount=Decimal("-100.00"),
            doc_no="9876543210.0",
            description="Abonelik 100 € — “detay”… 🚀",
            matched_rule="UNMATCHED",
        ),
    ]

    raw_bytes = render_luca_csv(rows)
    decoded = raw_bytes.decode(ENCODING)
    lines = decoded.strip().split("\r\n")
    assert len(lines) == 3

    cols1 = lines[1].split(";")
    assert cols1[2] == "1234567890123450"
    assert "TL" in cols1[3]
    assert "₺" not in cols1[3]
    assert "–" not in cols1[3]
    assert "🎉" not in cols1[3]

    cols2 = lines[2].split(";")
    assert cols2[2] == "9876543210"
    assert "EUR" in cols2[3]
    assert "€" not in cols2[3]
    assert "—" not in cols2[3]
    assert "…" not in cols2[3]
    assert "🚀" not in cols2[3]

    out_path = tmp_path / "safe.csv"
    write_luca_csv(rows, out_path)
    assert out_path.read_bytes().decode(ENCODING) == decoded


def test_formatter_outputs_edefter_safe_rows() -> None:
    rows = [
        ProcessedTransaction(
            date=date(2026, 12, 15),
            amount=Decimal("500.00"),
            doc_no="123<456>&789\x02{0}.0",
            description="A&B <TEST> {FİRMA}\x02\ufeff\u200b ödeme | not",
            matched_rule="HAVALE",
        )
    ]
    decoded = render_luca_csv(rows).decode(ENCODING).strip().split("\r\n")
    cols = decoded[1].split(";")
    assert cols[2] == "1234567890"
    assert "A ve B" in cols[3]
    for ch in ("<", ">", "&", "{", "}", "|", "\x02", "\ufeff", "\u200b"):
        assert ch not in cols[3]


def test_amount_and_doc_no_reject_non_finite() -> None:
    for bad in (float("nan"), float("inf"), float("-inf"), Decimal("NaN"), Decimal("Infinity")):
        with pytest.raises(ValueError, match="Sonlu olmayan"):
            format_turkish_amount(bad)
    with pytest.raises(ValueError, match="bool"):
        format_turkish_amount(True)
    with pytest.raises(ValueError):
        format_turkish_amount("abc")

    assert normalize_doc_no(float("inf")) == ""
    assert normalize_doc_no(float("-inf")) == ""
    assert normalize_doc_no(Decimal("NaN")) == ""
    assert normalize_doc_no(Decimal("Infinity")) == ""
