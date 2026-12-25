"""Tests for SQL safety, text cleaning, abbreviations, noise removal, and FX preservation."""

from __future__ import annotations

from luca_bank_csv.core.cleaner import (
    MAX_DESCRIPTION_LENGTH,
    apply_abbreviations,
    clean_doc_no,
    clean_text,
    extract_fx_rate,
    is_edefter_safe,
    normalize_doc_no,
    normalize_symbols,
    normalize_whitespace,
    remove_noise,
    sanitize_text,
    strip_control_chars,
    strip_edefter_forbidden,
    strip_sql_forbidden,
    truncate_with_fx,
)


def test_strip_sql_forbidden_removes_all_unsafe_chars() -> None:
    raw = 'Test\'s "quoted" \\path; 100% ok'
    cleaned = strip_sql_forbidden(raw)
    for forbidden in ("'", '"', "\\", ";", "%"):
        assert forbidden not in cleaned
    assert cleaned == "Tests quoted path 100 ok"


def test_normalize_whitespace_handles_newlines_and_nbsp() -> None:
    raw = "  ÖRNEK\xa0\xa0FİRMA\r\nTEST\t\tA.Ş.   "
    assert normalize_whitespace(raw) == "ÖRNEK FİRMA TEST A.Ş."


def test_standard_abbreviations_turkish_case_insensitive() -> None:
    assert apply_abbreviations("ÖRNEK TİCARET ANONİM ŞİRKETİ") == "ÖRNEK TİCARET A.Ş."
    assert apply_abbreviations("örnek ticaret anonim şirketi") == "örnek ticaret A.Ş."
    assert apply_abbreviations("DENEME GIDA LİMİTED ŞİRKETİ") == "DENEME GIDA LTD. ŞTİ."
    assert apply_abbreviations("deneme gıda limited şirketi") == "deneme gıda LTD. ŞTİ."
    assert apply_abbreviations("YETKİLENDİRİLMİŞ ÖDEME KURULUŞU") == "YETK. ÖDEME KURULUŞU"


def test_noise_removal_strips_branch_tax_query_and_iban() -> None:
    raw = (
        "ÖRNEK TİCARET A.Ş. KADIKÖY ŞUBESİ "
        ".VD:KADIKÖY.VN:1234567890 Sorgu No:987654321 "
        "TR00 0001 5000 0000 0000 0000 01 Fatura Bedeli"
    )
    cleaned = remove_noise(raw)
    assert "KADIKÖY ŞUBESİ" not in cleaned
    assert ".VD:" not in cleaned
    assert "VN:" not in cleaned
    assert "1234567890" not in cleaned
    assert "Sorgu No" not in cleaned
    assert "TR00" not in cleaned
    assert "ÖRNEK TİCARET A.Ş." in cleaned
    assert "Fatura Bedeli" in cleaned


def test_clean_doc_no_removes_dot_zero_scientific_and_sql_chars() -> None:
    assert normalize_doc_no(123456789.0) == "123456789"
    assert normalize_doc_no(9876543210.0) == "9876543210"
    assert normalize_doc_no("987654321.00") == "987654321"
    assert normalize_doc_no("1.23456E+11") == "123456000000"
    assert normalize_doc_no(1.23456789012345e15) == "1234567890123450"
    assert normalize_doc_no("1.23456789012345e+15") == "1234567890123450"
    assert normalize_doc_no(42) == "42"
    assert normalize_doc_no("001234") == "001234"
    assert normalize_doc_no(None) == ""
    assert clean_doc_no("123'456;789%.0") == "123456789"
    assert clean_doc_no("123456789.0") == "123456789"
    assert clean_doc_no("9876543210.0") == "9876543210"
    assert clean_doc_no("1.23456789012345e+15") == "1234567890123450"


def test_cp1254_normalization_symbols_and_emoji() -> None:
    assert normalize_symbols("kayıt…") == "kayıt..."
    raw = "Ödeme 1.250 ₺ – 100 € — ‘test’ “kayıt”… 🚀🎉"
    cleaned = clean_text(raw)
    assert "₺" not in cleaned
    assert "€" not in cleaned
    assert "–" not in cleaned
    assert "—" not in cleaned
    assert "…" not in cleaned
    assert "🚀" not in cleaned
    assert "🎉" not in cleaned
    assert "TL" in cleaned
    assert "EUR" in cleaned
    assert "test" in cleaned
    assert "kayıt" in cleaned
    cleaned.encode("cp1254")
    assert is_edefter_safe(cleaned)


def test_extract_fx_rate_sell_and_buy() -> None:
    base, rate = extract_fx_rate("Virman 00158007301234567 Döviz Satış Kur: 49,8219 açıklama")
    assert rate == "Döviz Satış Kur: 49,8219"
    assert "49,8219" not in base

    base2, rate2 = extract_fx_rate("Swift Gelen GLOBAL TEST GMBH Döviz Alış Kur: 45,1234")
    assert rate2 == "Döviz Alış Kur: 45,1234"
    assert "GLOBAL TEST GMBH" in base2


def test_truncate_with_fx_preserves_full_rate_within_99_chars() -> None:
    long_prefix = (
        "ÇOK UZUN BİR AÇIKLAMA METNİ ÖRNEK ULUSLARARASI DIŞ TİCARET VE SANAYİ "
        "HOLDİNG KURUMSAL TRANSFER İŞLEMİ"
    )
    fx = "Döviz Satış Kur: 49,8219"
    raw = f"{long_prefix} {fx}"
    assert len(raw) > MAX_DESCRIPTION_LENGTH

    result = truncate_with_fx(raw, max_len=MAX_DESCRIPTION_LENGTH)
    assert len(result) <= MAX_DESCRIPTION_LENGTH
    assert result.endswith(fx)
    assert fx in result


def test_truncate_without_fx_enforces_99_chars() -> None:
    raw = "A " * 80
    result = truncate_with_fx(raw, max_len=MAX_DESCRIPTION_LENGTH)
    assert len(result) <= MAX_DESCRIPTION_LENGTH


def test_clean_text_end_to_end_sql_and_fx() -> None:
    raw = (
        "Alınan\xa0havale - 'ÖRNEK; \"TİCARET\"' LİMİTED ŞİRKETİ "
        ".VD:TEST.VN:1234567890 Sorgu No:555% \\TR000001500000000000000001 "
        "Döviz Alış Kur: 45,1234"
    )
    cleaned = clean_text(raw)
    for forbidden in ("'", '"', "\\", ";", "%"):
        assert forbidden not in cleaned
    assert "LTD. ŞTİ." in cleaned
    assert "Döviz Alış Kur: 45,1234" in cleaned
    assert "TR000001500000000000000001" not in cleaned
    assert is_edefter_safe(cleaned)


def test_edefter_control_and_xml_chars_removed() -> None:
    raw = (
        "A&B <TEST> {ODEME} [2026] ~not `ref` ^1 | "
        "kontrol\x00\x02\x0b\x0c\x1f\x7f\x85\ufeff\u200b\ufffd"
    )
    cleaned = clean_text(raw)
    assert is_edefter_safe(cleaned)
    assert "A ve B" in cleaned
    assert "TEST" in cleaned
    assert "ODEME" in cleaned
    assert "2026" in cleaned
    for forbidden in (
        "<",
        ">",
        "&",
        "{",
        "}",
        "[",
        "]",
        "~",
        "`",
        "^",
        "|",
        "\x00",
        "\x02",
        "\ufffd",
    ):
        assert forbidden not in cleaned


def test_edefter_amp_and_xml_helpers() -> None:
    assert strip_control_chars("ab\x00\x02\x1f\u200b\ufeffcd") == "abcd"
    assert strip_edefter_forbidden("A&B", replace_amp_with_ve=True) == "A ve B"
    assert strip_edefter_forbidden("A.Ş. & LTD.", replace_amp_with_ve=True) == "A.Ş. ve LTD."
    assert strip_edefter_forbidden("A && B", replace_amp_with_ve=True) == "A ve B"
    assert strip_edefter_forbidden("a<b>c|d", replace_amp_with_ve=True) == "a b c d"
    assert sanitize_text("& ÖRNEK &") == "ÖRNEK"
    assert clean_doc_no("123<456>&789\x02{0}%.0") == "1234567890"
    assert is_edefter_safe("A.Ş. - Döviz Satış Kur: 49,8219 (12/2026)")
    assert not is_edefter_safe("A & B")
    assert not is_edefter_safe("TEST {1}")
    assert not is_edefter_safe("BAD\x02CHAR")
    assert not is_edefter_safe("TAG<1>")
