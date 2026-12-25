"""Bank statement auto-detector and parser registry."""

from __future__ import annotations

from pathlib import Path

from luca_bank_csv.parsers.base import BankParser
from luca_bank_csv.parsers.vakifbank import VakifbankParser

_PARSERS: list[BankParser] = [
    VakifbankParser(),
]


def get_registered_parsers() -> list[BankParser]:
    """Return a copy of the registered bank statement parsers."""
    return list(_PARSERS)


def register_parser(parser: BankParser) -> None:
    """Register an additional bank parser (e.g., Garanti, Akbank, or PDF parsers)."""
    _PARSERS.append(parser)


def detect_parser(path: Path) -> BankParser:
    """Detect and return the matching ``BankParser`` for ``path``."""
    if not path.is_file():
        raise FileNotFoundError(f"Girdi dosyası bulunamadı: {path}")

    suffix = path.suffix.lower()
    for parser in _PARSERS:
        if suffix in parser.supported_extensions and parser.can_parse(path):
            return parser

    if suffix == ".pdf":
        raise NotImplementedError(
            "PDF ekstre desteği (pdfplumber) henüz etkin değil. "
            "Şu anda Excel (.xlsx) ve CSV (.csv) formatları desteklenmektedir."
        )

    if suffix == ".xls":
        raise ValueError(
            "Eski .xls formatı desteklenmiyor. Lütfen dosyayı .xlsx veya .csv olarak kaydedin."
        )

    raise ValueError(
        f"'{path.name}' dosyası için uygun banka ayrıştırıcısı bulunamadı. "
        f"Desteklenen bankalar: {', '.join(p.bank_name for p in _PARSERS)}"
    )
