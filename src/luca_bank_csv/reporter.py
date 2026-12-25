"""Transaction processing pipeline and concise Turkish CLI summary reporting."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from luca_bank_csv.core.cleaner import clean_doc_no
from luca_bank_csv.core.formatter import format_turkish_amount
from luca_bank_csv.core.rules import RuleEngine
from luca_bank_csv.parsers.base import ParsedStatement, ProcessedTransaction


@dataclass(frozen=True)
class ProcessingSummary:
    """Summary statistics produced after converting a bank statement."""

    bank: str
    iban: str
    output_path: Path
    review_path: Path | None
    total_rows: int
    total_inflow: Decimal
    total_outflow: Decimal
    net_sum: Decimal
    unmatched_count: int
    rule_counts: dict[str, int]


def process_statement(statement: ParsedStatement, engine: RuleEngine) -> list[ProcessedTransaction]:
    """Run cleaning and heuristic/local rules across all statement transactions."""
    processed: list[ProcessedTransaction] = []
    for raw in statement.transactions:
        description, matched_rule = engine.apply(
            raw.description,
            raw.amount,
            tx_type=raw.tx_type,
            doc_no=raw.doc_no,
        )
        processed.append(
            ProcessedTransaction(
                date=raw.date,
                amount=raw.amount,
                doc_no=clean_doc_no(raw.doc_no),
                description=description,
                matched_rule=matched_rule,
                raw_description=raw.description,
            )
        )
    return processed


def build_summary(
    *,
    bank: str,
    iban: str,
    output_path: Path,
    review_path: Path | None,
    rows: list[ProcessedTransaction],
) -> ProcessingSummary:
    """Compute totals and per-rule counts for processed transactions."""
    inflow = sum((r.amount for r in rows if r.amount > 0), Decimal("0"))
    outflow = sum((r.amount for r in rows if r.amount < 0), Decimal("0"))
    net = inflow + outflow
    counter = Counter(r.matched_rule for r in rows)
    unmatched = counter.get("UNMATCHED", 0)
    return ProcessingSummary(
        bank=bank,
        iban=iban,
        output_path=output_path,
        review_path=review_path,
        total_rows=len(rows),
        total_inflow=inflow,
        total_outflow=outflow,
        net_sum=net,
        unmatched_count=unmatched,
        rule_counts=dict(counter.most_common()),
    )


def format_summary(summary: ProcessingSummary) -> str:
    """Render a concise Turkish report suitable for terminal output."""
    rule_breakdown = (
        ", ".join(f"{name}={count}" for name, count in summary.rule_counts.items()) or "-"
    )
    lines = [
        f"Banka     : {summary.bank}",
        f"IBAN      : {summary.iban or '-'}",
        f"Çıktı     : {summary.output_path}",
        f"Toplam    : {summary.total_rows} satır",
        f"Giriş     : {format_turkish_amount(summary.total_inflow)}",
        f"Çıkış     : {format_turkish_amount(summary.total_outflow)}",
        f"Net       : {format_turkish_amount(summary.net_sum)}",
        f"Eşleşmeyen: {summary.unmatched_count} satır",
        f"Kurallar  : {rule_breakdown}",
    ]
    if summary.review_path is not None:
        lines.append(f"İnceleme  : {summary.review_path}")
    return "\n".join(lines)
