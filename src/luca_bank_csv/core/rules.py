"""Heuristic and YAML-overridable description standardization rules."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from luca_bank_csv.core.cleaner import (
    MAX_DESCRIPTION_LENGTH,
    apply_abbreviations,
    clean_text,
    extract_fx_rate,
    remove_noise,
    sanitize_text,
    strip_edge_punct,
    tr_lower,
    truncate_with_fx,
)

DEFAULT_LOCAL_RULES_FILE = "rules.local.yaml"
MAX_RULES_FILE_BYTES = 1024 * 1024
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
_VALID_MATCH_TYPES = frozenset({"regex", "contains"})
_VALID_DIRECTIONS = frozenset({"any", "in", "out"})

_PERIOD_RE = re.compile(
    r"\b("
    r"(?:20\d{2}\s*[/-]?\s*(?:OCAK|ŞUBAT|MART|NİSAN|MAYIS|HAZİRAN|TEMMUZ|AĞUSTOS|EYLÜL|EKİM|KASIM|ARALIK"
    r"|OCAK|SUBAT|NISAN|HAZIRAN|AGUSTOS|EYLUL|EKIM|0?[1-9]|1[0-2]))"
    r"|(?:(?:OCAK|ŞUBAT|MART|NİSAN|MAYIS|HAZİRAN|TEMMUZ|AĞUSTOS|EYLÜL|EKİM|KASIM|ARALIK"
    r"|SUBAT|NISAN|HAZIRAN|AGUSTOS|EYLUL|EKIM)\s*20\d{2})"
    r"|(?:(?:0?[1-9]|1[0-2])[./-]20\d{2})"
    r")\b",
    re.IGNORECASE,
)

_ACCOUNT_NO_RE = re.compile(r"\b(\d{8,26})\b")

_PREFIX_LABELS_RE = re.compile(
    r"^(?:"
    r"al[ıi]nan\s+havale"
    r"|gelen\s+havale"
    r"|g[öo]nderilen\s+havale"
    r"|giden\s+havale"
    r"|havale"
    r"|gelen\s+fast(?:\s+anl[ıi]k\s+[öo]deme)?"
    r"|giden\s+fast(?:\s+anl[ıi]k\s+[öo]deme)?"
    r"|g[öo]nderilen\s+fast(?:\s+anl[ıi]k\s+[öo]deme)?"
    r"|fast(?:\s+anl[ıi]k\s+[öo]deme)?"
    r"|gelen\s+eft"
    r"|giden\s+eft"
    r"|g[öo]nderilen\s+eft"
    r"|eft"
    r"|swift(?:\s+gelen)?"
    r"|ihracat\s+bedeli"
    r"|maa[şs]\s+[öo]demesi"
    r"|para\s+isteme\s+virman"
    r"|virman"
    r")\s*[-:/]?\s*",
    re.IGNORECASE,
)

_SALARY_KEYWORDS = (
    "maaş",
    "maas",
    "ücret ödemesi",
    "ucret odemesi",
    "personel ödemesi",
    "personel odemesi",
)
_REFUND_ESCROW_KEYWORDS = (
    "iade almak üzere",
    "iade almak uzere",
    "emanet olarak gönderilen",
    "emanet olarak gonderilen",
)
_SWIFT_KEYWORDS = ("swift", "ihracat bedeli", "ihracat bedel")
_VIRMAN_KEYWORDS = ("para isteme virman", "virman")
_POS_BAKIM_KEYWORDS = (
    "pos yazılım donanım bakım",
    "pos yazilim donanim bakim",
    "fiziki pos",
    "pos bakım ücreti",
    "pos bakim ucreti",
)
_POS_KOMISYON_KEYWORDS = ("batch komisyonu", "pos komisyon", "üye işyeri komisyon")
_POS_BATCH_KEYWORDS = ("batch yatan", "pos satış", "pos satis", "üye işyeri")


@dataclass(frozen=True)
class LocalRule:
    """User-defined override rule loaded from ``rules.local.yaml``."""

    name: str
    pattern: str
    template: str
    match_type: str = "regex"
    direction: str = "any"
    compiled: re.Pattern[str] | None = None

    def matches(self, text: str, amount: Decimal) -> re.Match[str] | bool:
        if self.direction == "in" and amount < 0:
            return False
        if self.direction == "out" and amount > 0:
            return False
        if self.match_type == "contains":
            return tr_lower(self.pattern) in tr_lower(text)
        assert self.compiled is not None
        return self.compiled.search(text) or False


def _parse_local_rule(entry: Any) -> LocalRule | None:
    if not isinstance(entry, dict):
        return None
    pattern = str(entry.get("pattern", "")).strip()
    template = str(entry.get("template", "")).strip()
    if not pattern or not template:
        return None
    name = str(entry.get("name", "CUSTOM")).strip() or "CUSTOM"
    match_type = str(entry.get("match_type", "regex")).strip().lower()
    if match_type not in _VALID_MATCH_TYPES:
        raise ValueError(f"Geçersiz match_type ({name}): {match_type!r}")
    direction = str(entry.get("direction", "any")).strip().lower()
    if direction not in _VALID_DIRECTIONS:
        raise ValueError(f"Geçersiz direction ({name}): {direction!r}")
    try:
        compiled = (
            re.compile(pattern, re.IGNORECASE | re.UNICODE) if match_type != "contains" else None
        )
    except re.error as exc:
        raise ValueError(f"Geçersiz regex deseni ({name}): {exc}") from exc
    return LocalRule(
        name=name,
        pattern=pattern,
        template=template,
        match_type=match_type,
        direction=direction,
        compiled=compiled,
    )


def load_local_rules(path: Path | None = None) -> list[LocalRule]:
    """Load optional local override rules from YAML.

    If ``path`` is ``None``, looks for ``rules.local.yaml`` in the current working directory.
    Returns an empty list if the default file does not exist; raises ``FileNotFoundError``
    if an explicit ``path`` does not exist.
    """
    target = path if path is not None else Path.cwd() / DEFAULT_LOCAL_RULES_FILE
    if not target.is_file():
        if path is not None:
            raise FileNotFoundError(f"Yerel kural dosyası bulunamadı: {target}")
        return []
    if target.stat().st_size > MAX_RULES_FILE_BYTES:
        raise ValueError(
            f"Yerel kural dosyası boyut sınırını ({MAX_RULES_FILE_BYTES // 1024} KiB) aştı: "
            f"{target.name}"
        )

    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    if data is None:
        return []
    if not isinstance(data, dict):
        raise ValueError(f"Yerel kural dosyası bir YAML sözlüğü olmalıdır: {target.name}")

    raw_overrides = data.get("overrides", [])
    if not isinstance(raw_overrides, list):
        raise ValueError(f"'overrides' alanı liste olmalıdır: {target.name}")

    rules: list[LocalRule] = []
    for entry in raw_overrides:
        parsed = _parse_local_rule(entry)
        if parsed is not None:
            rules.append(parsed)
    return rules


def _extract_period(text: str) -> str:
    match = _PERIOD_RE.search(text)
    if not match:
        return ""
    return sanitize_text(match.group(1)).upper()


def _extract_party(text: str) -> str:
    """Extract the counterparty (company or person name) from a cleaned bank description."""
    body = _PREFIX_LABELS_RE.sub("", text.strip())
    # Drop trailing explanatory clauses after common separators.
    for splitter in (
        r"\s*,\s*A[çc][ıi]klama\s*:",
        r"\s+A[çc][ıi]klama\s*:",
        r"\s+[-–]\s+",
        r"\s*/\s*",
        r"\s*,\s*",
    ):
        parts = re.split(splitter, body, maxsplit=1, flags=re.IGNORECASE)
        if len(parts) > 1 and parts[0].strip():
            candidate = parts[0].strip()
            # Guard against cutting off immediately at a tiny fragment.
            if len(candidate) >= 3:
                body = candidate
                break

    # Remove trailing generic labels that sometimes remain inside party segment.
    body = re.sub(
        r"\s*(?:[İiIı]ade\s+almak\s+[üu]zere.*|emanet\s+olarak.*|maa[şs]\s+[öo]demesi.*|"
        r"cari\s+hesa[bp].*|fatura\s+bedel.*|ihracat\s+bedel.*|no['’]?lu\s+hesa[bp].*)$",
        "",
        body,
        flags=re.IGNORECASE,
    )
    body = apply_abbreviations(body)
    body = remove_noise(body)
    body = _PERIOD_RE.sub("", body)
    return strip_edge_punct(sanitize_text(body))


def _extract_account_no(text: str) -> str:
    match = _ACCOUNT_NO_RE.search(text)
    return match.group(1) if match else ""


def _render_template(
    template: str,
    *,
    party: str,
    period: str,
    account: str,
    fx_rate: str | None,
    cleaned: str,
    raw: str,
    doc_no: str,
    match: re.Match[str] | bool,
) -> str:
    context: dict[str, Any] = {
        "party": party,
        "period": period,
        "account": account,
        "fx_rate": fx_rate or "",
        "cleaned": cleaned,
        "raw": raw,
        "doc_no": doc_no,
    }
    if isinstance(match, re.Match):
        for idx, group in enumerate(match.groups(), start=1):
            context[f"group{idx}"] = group or ""

    return _PLACEHOLDER_RE.sub(lambda m: str(context.get(m.group(1), "")), template)


def _match_pos_rule(searchable: str) -> str | None:
    """Return the POS rule tag when a transaction matches POS keywords."""
    if any(kw in searchable for kw in _POS_BAKIM_KEYWORDS):
        return "POS_BAKIM"
    if any(kw in searchable for kw in _POS_KOMISYON_KEYWORDS):
        return "POS_KOMISYON"
    if any(kw in searchable for kw in _POS_BATCH_KEYWORDS):
        return "POS_BATCH"
    return None


def _format_virman_label(
    lowered: str,
    account: str,
    amount: Decimal,
    fx_rate: str | None,
) -> str:
    """Build standardized description label for internal transfers (Virman)."""
    is_outgoing_or_fx = amount < 0 or fx_rate is not None or "hesabına" in lowered
    if "hesabından" in lowered and fx_rate is None and amount >= 0:
        is_outgoing_or_fx = False

    if is_outgoing_or_fx:
        return f"Virman ({account} Hesabına Aktarım)" if account else "Virman (Hesaba Aktarım)"
    return f"Virman ({account} Hesabından Gelen)" if account else "Virman (Hesaptan Gelen)"


def _format_salary_desc(party: str, period: str) -> str:
    parts = [party] if party else []
    parts.append(f"{period} MAAŞ ÖDEMESİ" if period else "MAAŞ ÖDEMESİ")
    return " - ".join(parts)


def _match_transfer_tag(searchable: str) -> str | None:
    if "fast" in searchable:
        return "FAST"
    if "havale" in searchable:
        return "HAVALE"
    if "eft" in searchable:
        return "EFT"
    if any(kw in searchable for kw in ("cari hesap", "cari hesaba", "cari ödeme")):
        return "CARI"
    return None


class RuleEngine:
    """Applies optional local YAML overrides and built-in Turkish banking rules."""

    def __init__(self, local_rules: list[LocalRule] | None = None) -> None:
        self.local_rules = local_rules if local_rules is not None else load_local_rules()

    @classmethod
    def from_file(cls, path: Path | None = None) -> RuleEngine:
        return cls(local_rules=load_local_rules(path))

    def _apply_local_rules(
        self,
        combined_raw: str,
        amount: Decimal,
        *,
        party: str,
        period: str,
        account: str,
        fx_rate: str | None,
        cleaned_no_fx: str,
        doc_no: str,
    ) -> tuple[str, str] | None:
        for rule in self.local_rules:
            match = rule.matches(combined_raw, amount)
            if match:
                rendered = _render_template(
                    rule.template,
                    party=party,
                    period=period,
                    account=account,
                    fx_rate=fx_rate,
                    cleaned=cleaned_no_fx,
                    raw=combined_raw,
                    doc_no=doc_no,
                    match=match,
                )
                return (
                    truncate_with_fx(rendered, max_len=MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate),
                    rule.name,
                )
        return None

    def _apply_builtin_rule(
        self,
        combined_raw: str,
        cleaned_no_fx: str,
        searchable: str,
        lowered: str,
        amount: Decimal,
        *,
        party: str,
        period: str,
        account: str,
        fx_rate: str | None,
    ) -> tuple[str, str]:
        pos_tag = _match_pos_rule(searchable)
        if pos_tag is not None:
            kept = clean_text(combined_raw, strip_noise=False, preserve_fx=True)
            return truncate_with_fx(kept, MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate), pos_tag

        if any(kw in searchable for kw in _VIRMAN_KEYWORDS):
            label = _format_virman_label(lowered, account, amount, fx_rate)
            return truncate_with_fx(label, MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate), "VIRMAN"

        if any(kw in searchable for kw in _SALARY_KEYWORDS):
            desc = _format_salary_desc(party, period)
            return truncate_with_fx(desc, MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate), "MAAS"

        if any(kw in searchable for kw in _REFUND_ESCROW_KEYWORDS):
            suffix = "İADE ALMAK ÜZERE EMANET OLARAK GÖNDERİLEN"
            desc = f"{party} - {suffix}" if party else suffix
            return truncate_with_fx(desc, MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate), "IADE_EMANET"

        if any(kw in searchable for kw in _SWIFT_KEYWORDS):
            desc = f"{party} - Swift Gelen" if party else "Swift Gelen"
            return truncate_with_fx(desc, MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate), "SWIFT"

        transfer_tag = _match_transfer_tag(searchable)
        if transfer_tag is not None:
            desc = f"{party} - CARİ HESABA MAHSUBEN" if party else cleaned_no_fx
            return truncate_with_fx(desc, MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate), transfer_tag

        return truncate_with_fx(cleaned_no_fx, MAX_DESCRIPTION_LENGTH, fx_rate=fx_rate), "UNMATCHED"

    def apply(
        self,
        raw_description: str,
        amount: Decimal,
        *,
        tx_type: str = "",
        doc_no: str = "",
    ) -> tuple[str, str]:
        """Return ``(final_description, matched_rule_tag)`` for a transaction."""
        combined_raw = raw_description.strip()
        if tx_type and tr_lower(tx_type) not in tr_lower(combined_raw):
            stripped_type = tx_type.strip()
            combined_raw = f"{stripped_type} - {combined_raw}" if combined_raw else stripped_type

        without_fx, fx_rate = extract_fx_rate(combined_raw)
        cleaned_no_fx = clean_text(without_fx, strip_noise=True, preserve_fx=False)
        lowered = tr_lower(combined_raw)
        searchable = f"{tr_lower(tx_type)} {lowered}".strip()

        party = _extract_party(cleaned_no_fx)
        period = _extract_period(without_fx)
        account = _extract_account_no(without_fx)

        local_match = self._apply_local_rules(
            combined_raw,
            amount,
            party=party,
            period=period,
            account=account,
            fx_rate=fx_rate,
            cleaned_no_fx=cleaned_no_fx,
            doc_no=doc_no,
        )
        if local_match is not None:
            return local_match

        return self._apply_builtin_rule(
            combined_raw,
            cleaned_no_fx,
            searchable,
            lowered,
            amount,
            party=party,
            period=period,
            account=account,
            fx_rate=fx_rate,
        )
