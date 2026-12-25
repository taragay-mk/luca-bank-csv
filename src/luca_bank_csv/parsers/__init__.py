"""Bank statement parsers and format auto-detection."""

from luca_bank_csv.parsers.base import (
    BankParser,
    ParsedStatement,
    ProcessedTransaction,
    RawTransaction,
)
from luca_bank_csv.parsers.detector import detect_parser, get_registered_parsers
from luca_bank_csv.parsers.vakifbank import VakifbankParser

__all__ = [
    "BankParser",
    "ParsedStatement",
    "ProcessedTransaction",
    "RawTransaction",
    "VakifbankParser",
    "detect_parser",
    "get_registered_parsers",
]
