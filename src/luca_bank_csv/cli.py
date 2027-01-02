"""Command-line interface for ``luca-csv``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from luca_bank_csv import __version__
from luca_bank_csv.core.formatter import resolve_output_path, write_luca_csv, write_review_csv
from luca_bank_csv.core.rules import RuleEngine
from luca_bank_csv.parsers.detector import detect_parser
from luca_bank_csv.reporter import build_summary, format_summary, process_statement


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="luca-csv",
        description=(
            "Türkiye banka ekstrelerini Luca MMP uyumlu 4 sütunlu CSV dosyasına dönüştürür."
        ),
    )
    parser.add_argument(
        "input_file",
        type=Path,
        help="Dönüştürülecek banka ekstre dosyası (.xlsx veya .csv).",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Çıktı CSV dosyasının yazılacağı dizin (varsayılan: ./output).",
    )
    parser.add_argument(
        "--review",
        action="store_true",
        help="Eşleşmeyen (UNMATCHED) satırları *_review.csv dosyasına ayrıca yazar.",
    )
    parser.add_argument(
        "--rules",
        type=Path,
        default=None,
        help="Opsiyonel yerel kural dosyası yolu (varsayılan: ./rules.local.yaml).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def run(
    input_file: Path,
    output_dir: Path,
    *,
    review: bool = False,
    rules_path: Path | None = None,
) -> int:
    """Execute the statement conversion workflow and print summary."""
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"Çıktı dizini yolu bir dosya olamaz: {output_dir}")
    parser = detect_parser(input_file)
    statement = parser.parse(input_file)
    engine = RuleEngine.from_file(rules_path)
    processed_rows = process_statement(statement, engine)

    output_path = resolve_output_path(
        output_dir=output_dir,
        statement_date=statement.effective_date(),
        iban=statement.iban,
    )
    write_luca_csv(processed_rows, output_path)

    review_path: Path | None = None
    if review:
        unmatched_rows = [row for row in processed_rows if row.matched_rule == "UNMATCHED"]
        if unmatched_rows:
            review_path = write_review_csv(unmatched_rows, output_path)

    summary = build_summary(
        bank=statement.bank,
        iban=statement.iban,
        output_path=output_path,
        review_path=review_path,
        rows=processed_rows,
    )
    print(format_summary(summary))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Console script entrypoint for ``luca-csv``."""
    arg_parser = build_parser()
    args = arg_parser.parse_args(argv)
    try:
        return run(
            input_file=args.input_file,
            output_dir=args.output_dir,
            review=args.review,
            rules_path=args.rules,
        )
    except (FileNotFoundError, ValueError, NotImplementedError, OSError, yaml.YAMLError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
