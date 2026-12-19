"""Project a current PDF snapshot without persisting derived export decisions."""
from dataclasses import dataclass

from app.application.ofx_writer import (
    build_ofx_document,
    build_ofx_statement,
    build_statement_response,
    published_fit_ids,
    published_scope,
)
from app.application.statement_currency import declared_units


@dataclass(frozen=True)
class PdfBlock:
    row_ids: tuple[str, ...]
    currency: str | None
    period: dict | None
    closing: float | None
    closing_date: str | None
    available: tuple[float, str] | None
    ledger_zone: str | None


def pdf_export_blocks(content):
    from app.application.ofx_evidence import diagnose_ofx

    units = declared_units(content)
    if not units:
        return None
    blocks = {}
    for d in diagnose_ofx(content, canonical_currency=content.get("_canonical_currency")):
        if d.blocked.intersection({"ambiguous_block", "destination_unconfirmed", "ambiguous_override"}):
            return {}
        period = None
        if ("period" not in d.incomplete and "period_conflict" not in d.blocked
                and "partial_statement" not in d.warnings):
            period = {"basis": "document_metadata", "start_date": d.value("period_start"),
                      "end_date": d.value("period_end"), "start_zone": d.value("start_zone"),
                      "end_zone": d.value("end_zone")}
        available = None
        amount, day = d.value("available_balance"), d.value("available_asof")
        if (amount is not None and day and "rejected_control" not in d.warnings
                and "ambiguous_control" not in d.warnings and "partial_statement" not in d.warnings
                and (not d.value("period_start") or day >= d.value("period_start"))
                and (not d.value("period_end") or day <= d.value("period_end"))):
            available = amount, day
        unit = None if "canonical_currency_conflict" in d.blocked else units[d.block_id]
        source = content["ofx_evidence"]["blocks"].get(d.block_id, {})
        blocks[d.block_id] = PdfBlock(d.row_ids, unit, period,
                                      d.value("closing_balance") if d.ledger_eligible else None,
                                      d.value("ledger_asof"), available, source.get("ledger_zone"))
    return blocks


def build_pdf_statement(transactions, *, row_ids, blocks, generated_at, closing_balance, closing_date,
                        bank_conflict, **identity):
    if not blocks or bank_conflict:
        return build_ofx_statement(transactions, generated_at=generated_at, closing_balance=closing_balance,
                                   closing_date=closing_date, bank_conflict=bank_conflict, **identity)
    if len(blocks) == 1:
        block, = blocks.values()
        return build_ofx_statement(transactions, generated_at=generated_at, closing_balance=closing_balance,
                                   closing_date=closing_date, currency=block.currency, statement_period=block.period,
                                   available_balance=block.available, ledger_zone=block.ledger_zone, **identity)

    # Only the reader's stable partition may split a flat list. Never discard
    # an unbound manual row or assign it a control based on its edited date.
    if [key for block in blocks.values() for key in block.row_ids] != row_ids:
        return build_ofx_statement(transactions, generated_at=generated_at, **identity)
    groups = {}
    offset = 0
    responses = []
    for block in blocks.values():
        items = transactions[offset:offset + len(block.row_ids)]
        offset += len(items)
        groups.setdefault(block.currency, []).extend(items)
        responses.append((block, items))
    sequences = {}
    for currency, items in groups.items():
        account = published_scope(native_scope=None, currency=currency, card=identity["account_type"] == "credit_card",
                                  **identity)
        sequences[currency] = iter(published_fit_ids(items, account))
    return build_ofx_document([
        build_statement_response(items, **identity, currency=block.currency, statement_period=block.period,
                                 closing_balance=block.closing, closing_date=block.closing_date,
                                 available_balance=block.available, ledger_zone=block.ledger_zone,
                                 fit_ids=[next(sequences[block.currency]) for _ in items])
        for block, items in responses
    ], generated_at=generated_at)
