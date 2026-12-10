from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.application.normalization.text import normalize_upper_text

_BANKS_FILE = Path(__file__).resolve().parent.parent / "data" / "banks_br.json"


@dataclass(frozen=True)
class BankRecord:
    code: str
    name: str
    short_name: str
    aliases: tuple[str, ...]
    active: bool


_EXTRA_BANK_RECORDS = (
    # Asaas confirms code 461: https://www.asaas.com/sobre-nos
    BankRecord(
        code="461", name="ASAAS GESTÃO FINANCEIRA INSTITUIÇÃO DE PAGAMENTO S.A.",
        short_name="Asaas", aliases=("Asaas", "Asaas IP S.A.", "Asaas I.P. S.A."), active=True,
    ),
    # Uniprime do Iguaçu confirms its clearing institution as 099 (page 5):
    # https://www.uniprime.com.br/uploads/singular-demonstrativo/2024/08/iguacu-2024-1724933264.pdf
    BankRecord(
        code="099", name="Uniprime Central Nacional - Central Nacional de Cooperativa de Crédito",
        short_name="Uniprime", aliases=("Uniprime", "Uniprime Central", "Uniprime Central Nacional", "Uniprime do Iguaçu"),
        active=True,
    ),
    # Ailos confirms 085 for its cooperatives: https://www.ailos.coop.br/perguntas
    BankRecord(
        code="085", name="Ailos", short_name="Ailos",
        aliases=("Ailos", "Cecred", "Viacredi", "Viacredi Alto Vale", "Viacredi AV"), active=True,
    ),
    BankRecord(
        code="348",
        name="Banco XP S.A.",
        short_name="Banco XP",
        aliases=("XP Empresas", "Banco XP S.A."),
        active=True,
    ),
    BankRecord(
        code="084",
        name="SISPRIME DO BRASIL - COOPERATIVA DE CRÉDITO",
        short_name="Sisprime do Brasil",
        aliases=(
            "Sisprime",
            "Sisprime do Brasil",
            "SISPRIME DO BRASIL - COOPERATIVA DE CREDITO",
        ),
        active=True,
    ),
    BankRecord(
        code="082",
        name="Banco Topázio S.A.",
        short_name="Banco Topázio",
        aliases=(
            "Banco Topázio",
            "Banco Topazio",
            "Banco Topazio S.A.",
        ),
        active=True,
    ),
    BankRecord(
        code="133",
        name=(
            "Confederação Nacional das Cooperativas Centrais de Crédito e Economia Familiar e Solidária "
            "- Cresol Confederação"
        ),
        short_name="Cresol",
        aliases=(
            "Cresol",
            "Cresol Confederação",
            "Cresol Confederacao",
            "Confederacao Nacional das Cooperativas Centrais de Credito e Economia Familiar e Solidaria",
        ),
        active=True,
    ),
    BankRecord(
        code="136",
        name="Cooperativa Central de Credito Unicred do Brasil - Unicred do Brasil",
        short_name="Unicred",
        aliases=(
            "Unicred",
            "Unicred do Brasil",
            "Cooperativa Central de Credito Unicred do Brasil",
            "Cooperativa Central de Crédito Unicred do Brasil",
        ),
        active=True,
    ),
    BankRecord(
        code="197",
        name="Stone Instituicao de Pagamento S.A.",
        short_name="Stone",
        aliases=(
            "Stone",
            "Stone Instituicao de Pagamento S.A.",
            "Stone Instituição de Pagamento S.A.",
        ),
        active=True,
    ),
    BankRecord(
        code="533",
        name="SRM Bank Instituicao de Pagamento S.A.",
        short_name="SRM Bank",
        aliases=(
            "SRM Bank",
            "SRM Bank Instituicao de Pagamento S.A.",
            "SRM Bank Instituicao de Pagamento S/A",
            "Trust",
        ),
        active=True,
    ),
    # Banco Central lists CloudWalk as 542: https://www.bcb.gov.br/content/estabilidadefinanceira/str1/ParticipantesSTR.pdf
    BankRecord(
        code="542",
        name="CloudWalk Instituição de Pagamento e Serviços S.A.",
        short_name="InfinitePay",
        aliases=("CloudWalk", "CloudWalk IP S.A.", "CloudWalk Instituição de Pagamento"),
        active=True,
    ),
)


@lru_cache(maxsize=1)
def load_bank_catalog() -> tuple[BankRecord, ...]:
    try:
        payload = json.loads(_BANKS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()

    rows = payload.get("banks")
    if not isinstance(rows, list):
        return ()

    records: list[BankRecord] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        code = _normalize_code(item.get("compe"))
        if not code:
            continue
        aliases_raw = item.get("aliases")
        aliases = tuple(str(value).strip() for value in aliases_raw if str(value).strip()) if isinstance(aliases_raw, list) else ()
        records.append(
            BankRecord(
                code=code,
                name=str(item.get("name") or "").strip(),
                short_name=str(item.get("short_name") or "").strip(),
                aliases=aliases,
                active=bool(item.get("active", True)),
            )
        )
    existing_codes = {record.code for record in records}
    for extra_record in _EXTRA_BANK_RECORDS:
        if extra_record.code not in existing_codes:
            records.append(extra_record)
    return tuple(records)


def resolve_bank_code_from_name(bank_name: str | None) -> str | None:
    normalized_target = normalize_upper_text(bank_name or "")
    if not normalized_target:
        return None

    for record in load_bank_catalog():
        candidates = (record.name, record.short_name, *record.aliases)
        normalized_candidates = {normalize_upper_text(value) for value in candidates if value}
        if normalized_target in normalized_candidates:
            return record.code
    return None


def normalize_bank_code(value: str | None) -> str | None:
    return _normalize_code(value)


def list_bank_options(*, include_inactive: bool = False) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for record in load_bank_catalog():
        if not include_inactive and not record.active:
            continue
        label_name = record.short_name or record.name or "Banco"
        items.append(
            {
                "code": record.code,
                "name": record.name,
                "short_name": record.short_name,
                "label": f"{label_name} ({record.code})",
                "aliases": list(record.aliases),
            }
        )
    items.sort(key=lambda item: item["label"])
    return items


def _normalize_code(value: object) -> str | None:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if not digits:
        return None
    return digits.zfill(3)
