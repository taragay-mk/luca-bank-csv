"""VakıfBank Excel (.xlsx) and CSV (.csv) statement parser."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from decimal import Decimal
from pathlib import Path
from typing import Any

from luca_bank_csv.core.cleaner import clean_doc_no, normalize_whitespace, tr_upper
from luca_bank_csv.parsers.base import (
    BankParser,
    ParsedStatement,
    RawTransaction,
    parse_amount,
    parse_date,
)

_IBAN_EXTRACT_RE = re.compile(r"TR\s*\d{2}(?:\s*\d{4}){5}\s*\d{2}|TR\d{24}", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")

_REQUIRED_HEADERS = ("HESAP NO", "ISLEM TARIHI", "TUTAR", "ACIKLAMA")
_SUMMARY_ROW_PREFIXES = (
    "TOPLAM",
    "GENEL TOPLAM",
    "DEVIR",
    "SATIR SAYISI",
    "DONEM TOPLAMI",
    "BAKIYE",
)
_CSV_ENCODINGS = ("utf-8-sig", "cp1254", "iso-8859-9", "utf-8")
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 500
MAX_ZIP_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_ROWS = 200_000


class StatementLimitError(ValueError):
    """Raised when an input file violates size, archive, or row safety limits."""


def _ascii_header(value: Any) -> str:
    """Normalize a header cell to ASCII uppercase for resilient Turkish column matching."""
    if value is None:
        return ""
    text = tr_upper(normalize_whitespace(str(value)))
    translation = str.maketrans(
        {
            "İ": "I",
            "Ş": "S",
            "Ğ": "G",
            "Ü": "U",
            "Ö": "O",
            "Ç": "C",
            "I": "I",
        }
    )
    return text.translate(translation)


def _validate_file_size(path: Path) -> None:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise StatementLimitError(
            f"Dosya boyutu limiti ({MAX_FILE_BYTES // (1024 * 1024)} MB) aşıldı: {path.name}"
        )


def _validate_xlsx_zip(path: Path) -> None:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise StatementLimitError(f"Geçersiz veya bozuk Excel dosyası: {path.name}") from exc

    if len(infos) > MAX_ZIP_ENTRIES:
        raise StatementLimitError(
            f"Excel arşivinde çok fazla girdi var ({len(infos)} > {MAX_ZIP_ENTRIES}): {path.name}"
        )

    total_uncompressed = 0
    for info in infos:
        if info.flag_bits & 0x1:
            raise StatementLimitError(f"Şifreli Excel dosyası desteklenmiyor: {path.name}")
        if info.file_size < 0:
            raise StatementLimitError(f"Geçersiz ZIP girdi boyutu: {path.name}")
        total_uncompressed += info.file_size
        if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
            raise StatementLimitError(
                f"Excel açılmış boyut limiti ({MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MB) "
                f"aşıldı: {path.name}"
            )


def _read_rows_xlsx(path: Path) -> list[list[Any]]:
    import openpyxl

    _validate_file_size(path)
    _validate_xlsx_zip(path)
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        ws = wb.active
        if ws is None:
            return []
        rows: list[list[Any]] = []
        for row in ws.iter_rows(values_only=True):
            rows.append(list(row))
            if len(rows) > MAX_ROWS:
                raise StatementLimitError(f"Excel satır limiti ({MAX_ROWS}) aşıldı: {path.name}")
        return rows
    finally:
        wb.close()


def _read_rows_csv(path: Path) -> list[list[Any]]:
    _validate_file_size(path)
    raw_bytes = path.read_bytes()
    content: str | None = None
    for encoding in _CSV_ENCODINGS:
        try:
            content = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if content is None:
        raise ValueError(f"CSV kodlaması okunamadı (UTF-8 veya CP1254 bekleniyor): {path.name}")

    sample = content[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    rows: list[list[Any]] = []
    for row in csv.reader(io.StringIO(content, newline=""), delimiter=delimiter):
        rows.append(list(row))
        if len(rows) > MAX_ROWS:
            raise StatementLimitError(f"CSV satır limiti ({MAX_ROWS}) aşıldı: {path.name}")
    return rows


def _read_rows(path: Path) -> list[list[Any]]:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return _read_rows_xlsx(path)
    if suffix == ".csv":
        return _read_rows_csv(path)
    raise ValueError(f"Desteklenmeyen dosya uzantısı: {suffix}")


def _find_iban_in_row(row: list[Any], joined: str) -> str:
    """Extract normalized IBAN from a metadata row."""
    match = _IBAN_EXTRACT_RE.search(joined)
    if match:
        return _SPACE_RE.sub("", match.group(0)).upper()

    for idx, cell in enumerate(row):
        if cell is not None and "IBAN" in _ascii_header(cell):
            for candidate in row[idx + 1 :]:
                if candidate is None:
                    continue
                cand_match = _IBAN_EXTRACT_RE.search(str(candidate))
                if cand_match:
                    return _SPACE_RE.sub("", cand_match.group(0)).upper()
    return ""


def _find_account_no_in_row(row: list[Any]) -> str:
    """Extract account number from a metadata row containing a ``HESAP`` label."""
    for idx, cell in enumerate(row):
        if cell is not None and "HESAP" in _ascii_header(cell):
            for candidate in row[idx + 1 :]:
                val = clean_doc_no(candidate)
                if val and any(ch.isdigit() for ch in val):
                    return val
    return ""


def _find_currency_in_text(upper_joined: str) -> str | None:
    """Extract currency code from a metadata row if present."""
    for code in ("USD", "EUR", "GBP", "CHF", "TRY", "TL"):
        if re.search(rf"\b{code}\b", upper_joined):
            return "TRY" if code == "TL" else code
    return None


def _extract_metadata(rows: list[list[Any]], header_idx: int) -> tuple[str, str, str]:
    """Extract ``(iban, account_no, currency)`` from rows above the transaction table."""
    iban = ""
    account_no = ""
    currency = "TRY"

    limit = header_idx if header_idx >= 0 else min(len(rows), 40)
    for row in rows[:limit]:
        cells = [normalize_whitespace(str(c)) for c in row if c is not None and str(c).strip()]
        if not cells:
            continue
        joined = " ".join(cells)
        upper_joined = _ascii_header(joined)

        if not iban and "IBAN" in upper_joined:
            iban = _find_iban_in_row(row, joined)

        if not account_no and ("HESAP NO" in upper_joined or "HESAP NUMARASI" in upper_joined):
            account_no = _find_account_no_in_row(row)

        if "DOVIZ" in upper_joined or "PARA BIRIMI" in upper_joined:
            detected = _find_currency_in_text(upper_joined)
            if detected is not None:
                currency = detected

    return iban, account_no, currency


def _classify_header_cell(cell: str, col_map: dict[str, int]) -> str | None:
    """Map a normalized header cell to a canonical column key."""
    if "HESAP NO" in cell and "account_no" not in col_map:
        return "account_no"
    if "ISLEM TARIHI" in cell and "date" not in col_map:
        return "date"
    if cell == "ISLEM NO" or ("ISLEM NO" in cell and "doc_no" not in col_map):
        return "doc_no"
    if cell in ("TUTAR", "ISLEM TUTARI") or (
        "TUTAR" in cell and "BAKIYE" not in cell and "amount" not in col_map
    ):
        return "amount"
    if ("ISLEM ADI" in cell or "ISLEM TURU" in cell or "ISLEM TIPI" in cell) and (
        "tx_type" not in col_map
    ):
        return "tx_type"
    if "ACIKLAMA" in cell and "description" not in col_map:
        return "description"
    if cell in ("B/A", "BORC/ALACAK", "TIPI") and "direction" not in col_map:
        return "direction"
    if cell in ("FIS NO", "DEKONT NO", "REFERANS NO", "EVRAK NO") and (
        "fallback_doc_no" not in col_map
    ):
        return "fallback_doc_no"
    return None


def _map_header_columns(normalized: list[str]) -> dict[str, int]:
    """Build column name -> index map from normalized table header cells."""
    col_map: dict[str, int] = {}
    for col_idx, cell in enumerate(normalized):
        if not cell:
            continue
        key = _classify_header_cell(cell, col_map)
        if key is not None:
            col_map[key] = col_idx
    return col_map


def _find_header_row(rows: list[list[Any]]) -> tuple[int, dict[str, int]]:
    """Locate the transaction table header row and return ``(row_index, col_map)``."""
    for idx, row in enumerate(rows):
        normalized = [_ascii_header(cell) for cell in row]
        if all(any(req == cell or req in cell for cell in normalized) for req in _REQUIRED_HEADERS):
            return idx, _map_header_columns(normalized)
    return -1, {}


def _cell(row: list[Any], idx: int | None) -> Any:
    if idx is None or idx >= len(row):
        return None
    return row[idx]


def _is_summary_or_blank(row: list[Any], col_map: dict[str, int]) -> bool:
    if not any(cell is not None and str(cell).strip() != "" for cell in row):
        return True

    first_non_empty = next(
        (_ascii_header(cell) for cell in row if cell is not None and str(cell).strip()),
        "",
    )
    if any(first_non_empty.startswith(prefix) for prefix in _SUMMARY_ROW_PREFIXES):
        return True

    raw_date = _cell(row, col_map.get("date"))
    raw_amount = _cell(row, col_map.get("amount"))
    if raw_date is None and raw_amount is None:
        return True
    if parse_date(raw_date) is None:
        return True
    return parse_amount(raw_amount) is None


class VakifbankParser(BankParser):
    """Parser for VakıfBank Excel (.xlsx) and CSV (.csv) account statements."""

    bank_name = "VakıfBank"
    supported_extensions = (".xlsx", ".csv")

    def can_parse(self, path: Path) -> bool:
        try:
            rows = _read_rows(path)
        except StatementLimitError:
            raise
        except Exception:
            return False

        header_idx, _ = _find_header_row(rows)
        if header_idx < 0:
            return False

        top_text = _ascii_header(
            " ".join(str(cell) for row in rows[: max(header_idx + 1, 15)] for cell in row if cell)
        )
        if "VAKIFBANK" in top_text or "VAKIFLAR BANKASI" in top_text:
            return True

        iban, _, _ = _extract_metadata(rows, header_idx)
        # VakıfBank EFT/bank code in Turkish IBANs is 00015 (TRxx 0001 5...).
        if iban.startswith("TR") and len(iban) == 26 and iban[4:9] == "00015":
            return True

        # Fall back to exact VakıfBank header layout match.
        return True

    def parse(self, path: Path) -> ParsedStatement:
        rows = _read_rows(path)
        header_idx, col_map = _find_header_row(rows)
        if header_idx < 0:
            raise ValueError(
                "VakıfBank işlem tablosu başlığı bulunamadı "
                "(beklenen sütunlar: HESAP NO, İŞLEM TARİHİ, TUTAR, AÇIKLAMA)."
            )

        iban, account_no, currency = _extract_metadata(rows, header_idx)
        transactions: list[RawTransaction] = []

        for row_idx, row in enumerate(rows[header_idx + 1 :], start=header_idx + 2):
            if _is_summary_or_blank(row, col_map):
                continue

            tx_date = parse_date(_cell(row, col_map.get("date")))
            amount = parse_amount(_cell(row, col_map.get("amount")))
            if tx_date is None or amount is None:
                continue

            if "direction" in col_map:
                raw_dir = _cell(row, col_map["direction"])
                direction = _ascii_header(raw_dir)
                if direction in ("B", "BORC"):
                    if amount > Decimal(0):
                        amount = -amount
                elif direction in ("A", "ALACAK"):
                    if amount < Decimal(0):
                        amount = abs(amount)
                else:
                    raise ValueError(
                        f"Satır {row_idx}: geçersiz veya eksik B/A yön kodu ({raw_dir!r})."
                    )

            raw_doc_no = _cell(row, col_map.get("doc_no"))
            if raw_doc_no is None or str(raw_doc_no).strip() == "":
                raw_doc_no = _cell(row, col_map.get("fallback_doc_no"))
            doc_no = clean_doc_no(raw_doc_no)

            raw_desc = _cell(row, col_map.get("description"))
            description = "" if raw_desc is None else str(raw_desc)

            raw_type = _cell(row, col_map.get("tx_type"))
            tx_type = "" if raw_type is None else normalize_whitespace(str(raw_type))

            row_acc = clean_doc_no(_cell(row, col_map.get("account_no")))
            if not account_no and row_acc:
                account_no = row_acc

            transactions.append(
                RawTransaction(
                    date=tx_date,
                    amount=amount,
                    doc_no=doc_no,
                    description=description,
                    tx_type=tx_type,
                    extra={"account_no": row_acc} if row_acc else {},
                )
            )

        return ParsedStatement(
            bank=self.bank_name,
            iban=iban,
            account_no=account_no,
            currency=currency,
            transactions=transactions,
        )
