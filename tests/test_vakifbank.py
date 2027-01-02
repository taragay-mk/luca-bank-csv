"""Synthetic tests for VakıfBank parser, rule engine, local overrides, and CLI review mode."""

from __future__ import annotations

import zipfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from luca_bank_csv.cli import main as cli_main
from luca_bank_csv.core.formatter import ENCODING
from luca_bank_csv.core.rules import RuleEngine, load_local_rules
from luca_bank_csv.parsers.base import parse_amount
from luca_bank_csv.parsers.detector import detect_parser
from luca_bank_csv.parsers.vakifbank import VakifbankParser


def _build_synthetic_vakifbank_xlsx(path: Path) -> Path:
    """Create a realistic VakıfBank Excel statement using 100% synthetic data."""
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Hesap Hareketleri"

    ws.append(["TÜRKİYE VAKIFLAR BANKASI T.A.O."])
    ws.append(["Müşteri", "ÖRNEK FİRMA LTD. ŞTİ."])
    ws.append(["IBAN", "TR00 0001 5000 0000 0000 0000 01"])
    ws.append(["Döviz Cinsi", "TRY"])
    ws.append([])
    ws.append(["HESAP NO", "İŞLEM TARİHİ", "İŞLEM NO", "TUTAR", "İŞLEM ADI", "AÇIKLAMA"])

    synthetic_rows = [
        [
            "00158007300000001",
            datetime(2026, 12, 15, 9, 10, 0),
            10000001.0,
            15000.00,
            "Batch Yatan",
            "Batch Yatan - Terminal 00991122 İşyeri 123456 'Test'",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 9, 11, 0),
            10000002.0,
            -225.50,
            "Batch Komisyonu",
            "Batch Komisyonu - Terminal 00991122 Komisyon %1,5",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 9, 12, 0),
            10000003.0,
            -350.00,
            "POS Yazılım Donanım Bakım Ücreti Fiziki POS",
            "POS Yazılım Donanım Bakım Ücreti Fiziki POS - Dönem 12/2026",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 10, 0, 0),
            10000004.0,
            8400.00,
            "Alınan havale",
            (
                "ÖRNEK TİCARET LİMİTED ŞİRKETİ .VD:TEST.VN:1234567890 "
                "Sorgu No:555111 TR00 0001 5000 0000 0000 0000 99"
            ),
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 11, 30, 0),
            "10000005.0",
            1250.50,
            "Gelen FAST Anlık Ödeme",
            "TEST YAPI ANONİM ŞİRKETİ, Açıklama: Fatura 2026-01",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 13, 0, 0),
            10000006,
            5000.00,
            "Virman",
            "00158007300000002 no'lu hesaptan gelen",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 13, 5, 0),
            10000007,
            -9964.38,
            "Para İsteme Virman",
            (
                "00158007300000009 hesabına çok uzun açıklamalı döviz transferi "
                "Döviz Satış Kur: 49,8219"
            ),
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 14, 0, 0),
            10000008,
            -12000.00,
            "Maaş Ödemesi",
            "ALİ ÖRNEK - 2026 ARALIK MAAŞ ÖDEMESİ",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 15, 0, 0),
            10000009,
            -1000.00,
            "",
            "AYŞE TEST - İADE ALMAK ÜZERE EMANET OLARAK GÖNDERİLEN",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 15, 30, 0),
            10000010,
            25000.00,
            "Swift",
            "GLOBAL DEMO GMBH / İhracat bedeli Döviz Alış Kur: 45,1234",
        ],
        [
            "00158007300000001",
            datetime(2026, 12, 15, 16, 0, 0),
            10000011,
            -75.00,
            "",
            "TANIMSIZ BANKA MASRAF KALEMİ 2026",
        ],
    ]
    for row in synthetic_rows:
        ws.append(row)

    # Trailing blank and summary rows must be ignored.
    ws.append([])
    ws.append(["TOPLAM", "", "", 31035.62, "", "Genel toplam"])
    ws.append([None, None, None, None, None, None])

    wb.save(path)
    return path


def test_vakifbank_parser_reads_metadata_rows_and_ignores_summary(tmp_path: Path) -> None:
    xlsx_path = _build_synthetic_vakifbank_xlsx(tmp_path / "vakifbank_demo.xlsx")
    parser = detect_parser(xlsx_path)
    assert isinstance(parser, VakifbankParser)

    statement = parser.parse(xlsx_path)
    assert statement.bank == "VakıfBank"
    assert statement.iban == "TR000001500000000000000001"
    assert statement.currency == "TRY"
    assert len(statement.transactions) == 11

    assert statement.transactions[0].doc_no == "10000001"
    assert statement.transactions[4].doc_no == "10000005"
    assert statement.transactions[1].amount == Decimal("-225.5")
    assert statement.transactions[6].tx_type == "Para İsteme Virman"


def test_vakifbank_csv_support(tmp_path: Path) -> None:
    csv_path = tmp_path / "vakifbank_demo.csv"
    content = (
        "IBAN;TR00 0001 5000 0000 0000 0000 02\r\n"
        "HESAP NO;İŞLEM TARİHİ;İŞLEM NO;TUTAR;İŞLEM ADI;AÇIKLAMA\r\n"
        "00158007300000002;15.12.2026;1.00001E+08;1.250,50;Alınan havale;DEMO A.Ş. ödeme\r\n"
        "TOPLAM;;;1.250,50;;\r\n"
    )
    csv_path.write_bytes(content.encode(ENCODING))

    parser = detect_parser(csv_path)
    statement = parser.parse(csv_path)
    assert statement.iban == "TR000001500000000000000002"
    assert len(statement.transactions) == 1
    assert statement.transactions[0].doc_no == "100001000"
    assert statement.transactions[0].amount == Decimal("1250.50")


def test_builtin_rules_formatting_and_fx_preservation() -> None:
    engine = RuleEngine(local_rules=[])

    desc, tag = engine.apply("Batch Yatan - 'Test'", Decimal("1500"), tx_type="Batch Yatan")
    assert tag == "POS_BATCH"
    assert "'" not in desc
    assert "Batch Yatan" in desc

    desc, tag = engine.apply("Komisyon %1,5", Decimal("-20"), tx_type="Batch Komisyonu")
    assert tag == "POS_KOMISYON"
    assert "%" not in desc

    desc, tag = engine.apply(
        "Dönem 12/2026",
        Decimal("-350"),
        tx_type="POS Yazılım Donanım Bakım Ücreti Fiziki POS",
    )
    assert tag == "POS_BAKIM"

    desc, tag = engine.apply(
        "ÖRNEK TİCARET LİMİTED ŞİRKETİ .VN:1234567890",
        Decimal("8400"),
        tx_type="Alınan havale",
    )
    assert tag == "HAVALE"
    assert desc == "ÖRNEK TİCARET LTD. ŞTİ. - CARİ HESABA MAHSUBEN"

    desc, tag = engine.apply(
        "TEST YAPI ANONİM ŞİRKETİ, Açıklama: Fatura",
        Decimal("1250.50"),
        tx_type="Gelen FAST Anlık Ödeme",
    )
    assert tag == "FAST"
    assert desc == "TEST YAPI A.Ş. - CARİ HESABA MAHSUBEN"

    desc, tag = engine.apply(
        "00158007300000002 no'lu hesaptan gelen",
        Decimal("5000"),
        tx_type="Virman",
    )
    assert tag == "VIRMAN"
    assert desc == "Virman (00158007300000002 Hesabından Gelen)"

    desc, tag = engine.apply(
        "00158007300000009 hesabına aktarım Döviz Satış Kur: 49,8219",
        Decimal("-9964.38"),
        tx_type="Para İsteme Virman",
    )
    assert tag == "VIRMAN"
    assert desc.startswith("Virman (00158007300000009 Hesabına Aktarım)")
    assert "Döviz Satış Kur: 49,8219" in desc
    assert len(desc) <= 99

    desc, tag = engine.apply("ALİ ÖRNEK - 2026 ARALIK MAAŞ ÖDEMESİ", Decimal("-12000"))
    assert tag == "MAAS"
    assert desc == "ALİ ÖRNEK - 2026 ARALIK MAAŞ ÖDEMESİ"

    desc, tag = engine.apply(
        "AYŞE TEST - İADE ALMAK ÜZERE EMANET OLARAK GÖNDERİLEN",
        Decimal("-1000"),
    )
    assert tag == "IADE_EMANET"
    assert desc == "AYŞE TEST - İADE ALMAK ÜZERE EMANET OLARAK GÖNDERİLEN"

    desc, tag = engine.apply(
        "GLOBAL DEMO GMBH / İhracat bedeli Döviz Alış Kur: 45,1234",
        Decimal("25000"),
        tx_type="Swift",
    )
    assert tag == "SWIFT"
    assert desc == "GLOBAL DEMO GMBH - Swift Gelen Döviz Alış Kur: 45,1234"

    desc, tag = engine.apply("TANIMSIZ BANKA MASRAF KALEMİ 2026", Decimal("-75"))
    assert tag == "UNMATCHED"
    assert desc == "TANIMSIZ BANKA MASRAF KALEMİ 2026"


def test_local_rules_override_builtin(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.local.yaml"
    rules_file.write_text(
        """
overrides:
  - name: OZEL_MASRAF
    match_type: contains
    pattern: "TANIMSIZ BANKA MASRAF"
    direction: out
    template: "BANKA MASRAFLARI - {cleaned}"
""",
        encoding="utf-8",
    )
    engine = RuleEngine.from_file(rules_file)
    desc, tag = engine.apply("TANIMSIZ BANKA MASRAF KALEMİ 2026", Decimal("-75"))
    assert tag == "OZEL_MASRAF"
    assert desc.startswith("BANKA MASRAFLARI -")


def test_cli_end_to_end_and_review_file(tmp_path: Path, capsys) -> None:
    xlsx_path = _build_synthetic_vakifbank_xlsx(tmp_path / "ekstre.xlsx")
    out_dir = tmp_path / "out"

    exit_code = cli_main([str(xlsx_path), "-o", str(out_dir), "--review"])
    assert exit_code == 0

    stdout = capsys.readouterr().out
    assert "Toplam    : 11 satır" in stdout
    assert "Eşleşmeyen: 1 satır" in stdout

    main_csv = out_dir / "20261215_TR000001500000000000000001_001.csv"
    review_csv = out_dir / "20261215_TR000001500000000000000001_001_review.csv"
    assert main_csv.is_file()
    assert review_csv.is_file()

    review_lines = review_csv.read_bytes().decode(ENCODING).strip().split("\r\n")
    assert len(review_lines) == 2
    assert "UNMATCHED" in review_lines[1]
    assert "TANIMSIZ BANKA MASRAF KALEMİ 2026" in review_lines[1]

    # Second run auto-increments sequence number to 002.
    exit_code2 = cli_main([str(xlsx_path), "-o", str(out_dir)])
    assert exit_code2 == 0
    assert (out_dir / "20261215_TR000001500000000000000001_002.csv").is_file()


def test_parser_hardening_limits_direction_and_non_finite(tmp_path: Path) -> None:
    for bad in (float("inf"), float("-inf"), Decimal("NaN"), Decimal("Infinity"), "NaN", "inf"):
        with pytest.raises(ValueError, match="Sonlu olmayan"):
            parse_amount(bad)

    corrupt = tmp_path / "corrupt.xlsx"
    corrupt.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="bozuk Excel"):
        detect_parser(corrupt)

    bomb = tmp_path / "many.xlsx"
    with zipfile.ZipFile(bomb, "w") as zf:
        for i in range(505):
            zf.writestr(f"e{i}.xml", b"<a/>")
    with pytest.raises(ValueError, match="çok fazla girdi"):
        detect_parser(bomb)

    bad_dir_csv = tmp_path / "bad_dir.csv"
    bad_dir_csv.write_bytes(
        (
            "HESAP NO;İŞLEM TARİHİ;B/A;TUTAR;AÇIKLAMA\r\n"
            "00158007300000002;15.12.2026;X;100,00;Test\r\n"
        ).encode(ENCODING)
    )
    with pytest.raises(ValueError, match="B/A"):
        VakifbankParser().parse(bad_dir_csv)

    multiline_csv = tmp_path / "multi.csv"
    multiline_csv.write_bytes(
        (
            "HESAP NO;İŞLEM TARİHİ;TUTAR;AÇIKLAMA\r\n"
            '00158007300000002;15.12.2026;250,00;"Satır 1\nSatır 2"\r\n'
        ).encode(ENCODING)
    )
    stmt = VakifbankParser().parse(multiline_csv)
    assert len(stmt.transactions) == 1
    assert "Satır 2" in stmt.transactions[0].description


def test_rules_and_cli_hardening(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_local_rules(tmp_path / "missing.yaml")

    bad_regex = tmp_path / "bad_regex.yaml"
    bad_regex.write_text(
        'overrides:\n  - name: BAD\n    pattern: "[unclosed"\n    template: "{cleaned}"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="regex"):
        load_local_rules(bad_regex)

    # Format string attribute traversal is not evaluated.
    safe_tpl = tmp_path / "tpl.yaml"
    safe_tpl.write_text(
        'overrides:\n  - name: SAFE\n    match_type: contains\n    pattern: "TEST"\n'
        '    template: "{cleaned.__class__} {cleaned}"\n',
        encoding="utf-8",
    )
    engine = RuleEngine.from_file(safe_tpl)
    desc, tag = engine.apply("TEST ODEME", Decimal("10.00"))
    assert tag == "SAFE"
    assert "cleaned.__class__" in desc
    assert "class str" not in desc

    # --output-dir pointing to an existing file returns exit code 1.
    out_file = tmp_path / "not_a_dir"
    out_file.write_text("x", encoding="utf-8")
    xlsx_path = _build_synthetic_vakifbank_xlsx(tmp_path / "ok.xlsx")
    assert cli_main([str(xlsx_path), "-o", str(out_file)]) == 1
