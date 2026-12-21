"""Financial properties, paired transformations and reduced counterexamples."""
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from app.application.conversion.result_persistence import persist_conversion_result
from app.application.conversion.uploaded_document import ingest_uploaded_document
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.parsers.service import ParsedDocument
from app.application.parsers.sheet import parse_operational_sheet_rows
from app.application.storage_service import TempAnalysisStorage
from tests.financial_scenarios import Entry, Statement, generate
from tests.test_pdf_description_integrity import HEADER, generate_native_text_pdf


def cents(amount):
    if amount is None:
        return None
    value = Decimal(str(amount)) * 100
    assert value == int(value)
    return int(value)


def run(case, fmt):
    if case.layout == "split":
        # Only the operational reader supports split columns. Exercise its real rows
        # at the shared classification boundary without claiming public upload support.
        name, raw = "extrato." + fmt, case.render(fmt)
        rows = parse_operational_sheet_rows(name, raw).rows
        return build_default_conversion_pipeline().run_parsed_document(
            document=ingest_uploaded_document(filename=name, raw_bytes=raw),
            parsed_document=ParsedDocument(fmt, rows), analysis_id="an_split", parse_ms=0).analysis_data
    return build_default_conversion_pipeline().run(
        filename="extrato." + fmt, raw_bytes=case.render(fmt), analysis_id="an_context").analysis_data


def observe(data, rows):
    originals = data.source_descriptions or {}
    return [(r.source_sequence, r.date, cents(r.amount), r.document_number or "",
             originals.get(r.transaction_id, r.description)) for r in rows]


def check(case, fmt):
    if case.category != "valid":
        with pytest.raises(InvalidFileContentError, match="registro.*saldo"):
            run(case, fmt)
        return None
    data = run(case, fmt)
    for rows in (data.preview_transactions, data.report_transactions):
        assert observe(data, rows) == case.expected()
        assert len({r.transaction_id for r in rows}) == data.transactions_total == len(case.postings)
    assert cents(data.total_inflows) == sum(max(p.cents, 0) for p in case.postings)
    assert cents(data.total_outflows) == sum(min(p.cents, 0) for p in case.postings)
    assert (cents(data.net_total), cents(data.opening_balance), cents(data.closing_balance)) == (
        case.net, case.opening, case.closing)
    return data


@pytest.mark.parametrize("case,fmt", list(generate(4614, 40)), ids=lambda v: v.family if isinstance(v, Statement) else v)
def test_directed_property(case, fmt):
    check(case, fmt)


@pytest.mark.parametrize("sample", json.loads((Path(__file__).parent / "fixtures/contextual_minima.json").read_text(
    encoding="utf8")), ids=lambda x: x["family"])
def test_reduced_counterexample(sample):
    check(Statement(sample["family"], sample["opening"], tuple(Entry(*row) for row in sample["postings"]),
                    tuple((i, Entry(*row)) for i, *row in sample["controls"]),
                    sample["category"], reverse=sample["reverse"]), "csv")


@pytest.mark.parametrize("field", ["account", "safety"])
def test_publication_metadata_cannot_drift(tmp_path, field):
    from tests.test_passive_conversion import FIXTURES

    result = build_default_conversion_pipeline().run(
        filename="original.pdf", raw_bytes=(FIXTURES / "Extrato-B.pdf").read_bytes(), analysis_id="an_handoff")
    data = result.analysis_data
    if field == "account":
        data.account_number = "changed"
    else:
        data.pdf_processing_metrics["export_recommendation"] = "changed"
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        persist_conversion_result(storage=TempAnalysisStorage(root_dir=tmp_path), pipeline_result=result)
    assert not list(tmp_path.rglob("analysis.json"))


OPEN = Entry("2026-03-01", "SALDO INICIAL", 4720)
PIX = Entry("2026-03-04", "PIX OFICINA", 3721, "007", "CREDIT")
FEE = Entry("2026-03-26", "TARIFA", -800, "008", "DEBIT")
NEXT = Entry("2026-04-01", "SALDO ANTERIOR", 7641)
CASH = Entry("2026-04-08", "SAQUE", -2100, "009", "DEBIT")
REF = Entry(NEXT.day, "SALDO FINAL 03/2026", 7641, "0456")
BASE = Statement("base", 4720, (PIX, FEE, CASH), ((0, OPEN),))


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("case", [
    replace(BASE, family="Y05", observations=((0, OPEN), (2, replace(NEXT, memo="SALDO INICIAL ABRIL")))),
    replace(BASE, family="Y11", postings=(PIX, FEE), observations=((0, OPEN), (2, NEXT))),
    replace(BASE, family="Z7", postings=(PIX, FEE, REF, CASH),
            observations=((0, OPEN), (3, replace(NEXT, cents=15282)))),
    replace(BASE, family="Z6", postings=(PIX, FEE, replace(REF, memo="SALDO ANTERIOR 03/2026"), CASH),
            observations=((0, OPEN), (4, Entry("2026-04-30", "SALDO FINAL", 13182)))),
    Statement("I20", None, (PIX, FEE), ((2, Entry("2026-03-27", "TOTAL", 2921)),)),
    Statement("I21", None, (PIX, FEE), ((1, Entry("2026-03-05", "SUBTOTAL", 3721)),)),
    Statement("J4", 4720, (PIX, FEE), ((0, OPEN), (1, Entry("2026-03-06", "SALDO DO DIA", 8441)),
              (1, Entry("2026-03-07", "SALDO ANTERIOR", 8441)), (2, Entry("2026-03-31", "SALDO FINAL", 7641)))),
], ids=lambda c: c.family)
def test_audit(case, fmt):
    check(case, fmt)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_mid_statement_anchor_does_not_invent_a_global_opening(fmt):
    case = replace(BASE, opening=None, observations=((2, NEXT),))
    data = run(case, fmt)
    assert observe(data, data.report_transactions) == case.expected()
    assert data.opening_balance is None and cents(data.closing_balance) == 5541


def test_numbered_restart_needs_independent_evidence():
    case = replace(BASE, observations=((0, OPEN), (2, replace(NEXT, ref="000"))), category="ambiguous")
    check(case, "csv")


def test_interrupted_periods_require_review_even_if_balances_agree():
    from app.application.pdf_review_guidance import build_pdf_review_guidance

    end = Entry("2026-03-31", "SALDO FINAL", 7641)
    for month, needs_review in [("04", False), ("06", True)]:
        case = replace(BASE, postings=(PIX, FEE, replace(CASH, day=f"2026-{month}-08")),
                       observations=((0, OPEN), (2, end), (2, replace(NEXT, day=f"2026-{month}-01"))))
        data = check(case, "csv")
        guidance = build_pdf_review_guidance(data)
        if needs_review:
            assert guidance["category"] == "validation_incomplete"
            assert "períodos" in guidance["message"] and data.statement_balance_check is None
        else:
            assert guidance is None


@pytest.mark.parametrize("memo,amount", [("TOTAL", -2100), ("TOTAL DE DÉBITOS", 2100),
                                         ("SALDO DO DIA", 5541)])
def test_period_controls_do_not_sum_previous_periods(memo, amount):
    case = replace(BASE, observations=((0, OPEN), (2, NEXT), (3, Entry("2026-04-30", memo, amount))))
    check(case, "csv")


def test_two_equal_aggregate_labels_cannot_erase_a_documented_posting():
    transfer = replace(PIX, memo="TOTAL", day="2026-03-05")
    case = replace(BASE, postings=(PIX, transfer, FEE),
                   observations=((0, OPEN), (3, Entry("2026-03-31", "TOTAL", 6642))))
    check(case, "xlsx")


@pytest.mark.parametrize("memo", ["SALDO INICIAL MARÇO", "SALDO ANTERIOR - LOJA"])
def test_unresolved_grouped_opening_does_not_hide_a_dated_amount(memo, monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    raw = generate_native_text_pdf(([*HEADER, "03/11/2026", "PIX", "350,50", "27/11/2026", memo, "-75,40"],))
    with pytest.raises(InvalidFileContentError, match="página 1.*saldo"):
        build_default_conversion_pipeline().run(filename="x.pdf", raw_bytes=raw, analysis_id="an_conflict")


@pytest.mark.parametrize("relation", range(1, 13), ids=lambda i: f"M{i:02d}")
def test_paired_transformation(relation):
    before = BASE
    after = BASE
    fmt = "csv"
    delta = extra = 0
    if relation == 1:
        after = replace(before, observations=((0, OPEN), (2, NEXT)))
    elif relation == 2:
        before = replace(BASE, postings=(PIX, FEE))
        after = replace(before, observations=((0, OPEN), (2, NEXT)))
    elif relation == 3:
        after = replace(before, postings=(PIX, FEE, REF, CASH))
        delta, extra = 7641, 1
    elif relation == 4:
        after = replace(before, postings=(PIX, replace(PIX, cents=-3721, direction="DEBIT"), PIX, FEE, CASH))
        extra = 2
    elif relation == 5:
        after = replace(before, observations=((0, OPEN), (3, Entry(CASH.day, "TOTAL GERAL", 821))))
    elif relation == 6:
        after = replace(before, postings=(replace(PIX, memo="Recebimento\nSALDO ANTERIOR"), FEE, CASH))
    elif relation == 7:
        after = replace(before, postings=(replace(PIX, ref="00000001"), replace(FEE, ref="20260304"), CASH))
    elif relation == 8:
        fmt = "xlsx"
    elif relation == 9:
        after = replace(before, postings=(replace(PIX, cents=3722), FEE, CASH))
        delta = 1
    elif relation == 10:
        after = replace(before, postings=(PIX, PIX, FEE, CASH))
        delta, extra = 3721, 1
    elif relation == 11:
        before = replace(BASE, observations=((0, OPEN), (2, NEXT)))
        after = replace(before, reverse=True)
    else:
        after = replace(before, category="ambiguous", observations=(
            (0, OPEN), (3, Entry("2026-04-30", "SALDO FINAL", -731, "", "DEBIT"))))
    original = check(before, "csv")
    changed = check(after, fmt)
    if relation == 12:
        assert changed is None and original.transactions_total == 3
        return
    assert cents(changed.net_total) - cents(original.net_total) == delta
    assert cents(changed.closing_balance) - cents(original.closing_balance) == delta
    assert changed.transactions_total - original.transactions_total == extra


@pytest.mark.parametrize("memo,value,reverse", [
    ("TED LOJA 20,00", "-75,40", True), ("TED LOJA 20,00", "75,40", False),
    ("TED LOJA 20,00 REF", "-75,40", False), ("TED LOJA 20,00 10,00", "-75,40", False),
    ("TED LOJA +20,00", "-75,40", False), ("SALDO ANTERIOR: PIX 20,00", "75,40", False),
])
def test_competing_grouped_columns(memo, value, reverse, monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    one = ["03/11/2026", "PIX RECEBIDO ALFA", "350,50"]
    two = ["27/11/2026", memo, value]
    raw = generate_native_text_pdf((HEADER + (two + one if reverse else one + two),))
    with pytest.raises(InvalidFileContentError, match="página 1.*valor.*saldo"):
        build_default_conversion_pipeline().run(filename="x.pdf", raw_bytes=raw, analysis_id="an_columns")
