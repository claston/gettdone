"""Synthetic occurrence oracles for REL-04.4.1. All expected amounts are signed cents."""
import csv
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from io import BytesIO, StringIO
from unittest.mock import Mock

import pytest
from openpyxl import Workbook

from app.application.conversion.result_persistence import persist_conversion_result
from app.application.conversion.uploaded_document import ingest_uploaded_document
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.normalization.text import normalize_description_text
from app.application.parsers.pdf.statement_review import apply_statement_review
from app.application.parsers.pdf.verified_statements import VerifiedStatement, _row
from app.application.pdf_parser import _build_verified_statement_result
from tests.ocr_conversion_http_helpers import public_client
from tests.test_ofx_corrections import OWNER, cents, document, entry, statement
from tests.test_passive_conversion import read_export

BASE = [
    ("2028-04-08", "PIX ARCO", 4726, ""),
    ("2028-04-17", "TED PINHEIRO", 1824, ""),
    ("2028-04-30", "TED TRANSFERENCIA", -1367, "004653"),
    ("2028-04-30", "TED DEVOLUCAO", 1367, "004655"),
]


def encode(rows, fmt, *, bank="033", account="000123"):
    if fmt == "ofx":
        return document(statement(*(entry(str(i), str(Decimal(v) / 100), date=d.replace("-", ""), memo=h)
                                    for i, (d, h, v, _) in enumerate(rows)), bank=bank, account=account))
    table = [("date", "description", "amount", "document_number")]
    table.extend((d, h, v / 100, ref) for d, h, v, ref in rows)
    if fmt == "csv":
        stream = StringIO()
        csv.writer(stream).writerows(table)
        return stream.getvalue().encode()
    output = BytesIO()
    book = Workbook()
    for row in table:
        book.active.append(row)
    book.save(output)
    return output.getvalue()


def convert(rows, fmt, **kwargs):
    return build_default_conversion_pipeline().run(filename="extrato." + fmt, raw_bytes=encode(rows, fmt, **kwargs),
                                                    analysis_id="an_cfm").analysis_data


def verify(data, expected, net):
    for projection in (data.preview_transactions, data.report_transactions):
        assert [(r.date, normalize_description_text(r.description), cents(r.amount), r.document_number or "")
                for r in projection] == [(d, normalize_description_text(h), v, ref) for d, h, v, ref in expected]
        assert len({r.transaction_id for r in projection}) == len(expected)
    assert data.transactions_total == len(expected)
    assert cents(data.net_total) == net
    assert cents(data.total_inflows) == sum(max(v, 0) for _, _, v, _ in expected)
    assert cents(data.total_outflows) == sum(min(v, 0) for _, _, v, _ in expected)


def run_ledger(rows, *, review=False, pipeline=None, balances=(47.26, 65.50, 51.83, 65.50)):
    parsed = [_row(i // 2 + 1, i + 10, d, h, Decimal(v) / 100, balances[i], ref or None)
              for i, (d, h, v, ref) in enumerate(rows)]
    ledger = VerifiedStatement(parsed, "synthetic", Decimal(0), Decimal("65.50"),
                               printed_balance_checks=4, validation_failed=review)
    result = apply_statement_review(_build_verified_statement_result(ledger, ["extrato", "continuação"]))
    pipe = pipeline or build_default_conversion_pipeline()
    doc = ingest_uploaded_document(filename="extrato.pdf", raw_bytes=b"%PDF-1.4")
    return pipe.run_parsed_document(document=doc, parsed_document=pipe.parser.parse(doc, pdf_parser=lambda *_a, **_k: result),
                                    analysis_id="an_q13", parse_ms=1)


def interpreted(rows, **kwargs):
    return run_ledger(rows, **kwargs).analysis_data


@pytest.mark.parametrize("suffixes", [("SALDO INICIAL", ""), ("SALDO INICIAL", "SALDO INICIAL"),
                                      ("LOTE INICIAL", "LOTE INICIAL"), ("SALDO ANTERIOR", "SALDO ANTERIOR")],
                         ids=["Q13", "Q12", "Q14", "Q16"])
def test_validated_postings_keep_provenance(suffixes):
    rows = [*BASE[:2], *((d, (h + " " + s).strip(), v, ref)
             for (d, h, v, ref), s in zip(BASE[2:], suffixes, strict=True))]
    data = interpreted(rows)
    verify(data, rows, 6550)
    assert (data.opening_balance, data.closing_balance) == (0, 65.50)
    assert data.pdf_processing_metrics["export_recommendation"] == "safe_to_export"
    assert [(r.source_sequence, r.source_page, r.source_line, r.running_balance) for r in data.report_transactions] == [
        (1, 1, 10, 47.26), (2, 1, 11, 65.50), (3, 2, 12, 51.83), (4, 2, 13, 65.50)]


def test_amount_equal_to_previous_balance_is_not_a_control():
    rows = [BASE[0], ("2028-04-08", "PIX SALDO INVESTIMENTO", 4726, ""),
            ("2028-04-09", "TED", -2902, "")]
    verify(interpreted(rows, balances=(47.26, None, 65.50)), rows, 6550)


def test_validated_loss_cannot_inherit_safety():
    pipeline = build_default_conversion_pipeline()
    normalize = pipeline.normalize_transactions
    pipeline.normalize_transactions = lambda rows: normalize(rows[:2])
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        interpreted(BASE, pipeline=pipeline)


def test_cent_change_cannot_inherit_safety():
    pipeline = build_default_conversion_pipeline()
    normalize = pipeline.normalize_transactions
    pipeline.normalize_transactions = lambda rows: [replace(t, amount=round(t.amount + 0.01, 2)) for t in normalize(rows)]
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        interpreted(BASE, pipeline=pipeline)


def test_an_authorized_memo_does_not_turn_a_posting_into_an_opening(tmp_path):
    from app.application.storage_service import TempAnalysisStorage

    storage = TempAnalysisStorage(root_dir=tmp_path)
    data = convert(BASE, "csv")
    storage.save_analysis(data)
    row = data.report_transactions[2]
    result = storage.apply_convert_edits(data.analysis_id, [{
        "row_id": row.transaction_id, "date": row.date, "description": "SALDO INICIAL", "debit": 13.67,
    }])
    assert result["opening_balance"] is None
    path = storage.get_convert_report_path(data.analysis_id, "ofx")
    assert path.read_text(encoding="cp1252").count("<STMTTRN>") == 4


@pytest.mark.parametrize("mutation", [
    "one", "pair", "repeat", "duplicate", "swap", "cent", "sign", "date", "account", "currency",
    "block", "memo", "reference", "source", "replace_occurrence", "deleted",
])
def test_mutations_after_interpretation_are_localized(mutation, caplog):
    from app.application.movement_conservation import verify_publication
    from tests.test_ofx_accounts import block

    raw = document(block("12345", entry("1", "9.90"), entry("2"), entry("3")),
                   block("67890", entry("4", "-15.00")))
    result = build_default_conversion_pipeline().run(filename="test.ofx", raw_bytes=raw, analysis_id="an_scope")
    preview = result.analysis_data.preview_transactions
    rows = list(result.analysis_data.report_transactions)

    def check():
        verify_publication(result.publication, preview, rows)

    rows.reverse()
    check()
    rows.reverse()
    if mutation == "one":
        rows.pop()
    elif mutation == "pair":
        del rows[:2]
    elif mutation == "repeat":
        rows.pop(2)
    elif mutation == "duplicate":
        rows.append(rows[2])
    elif mutation == "swap":
        rows[1], rows[3] = replace(rows[1], amount=-15), replace(rows[3], amount=-9.90)
    elif mutation == "replace_occurrence":
        rows[1] = rows[2]
    elif mutation in ("account", "currency", "block"):
        key = {"account": "account_number", "currency": "currency", "block": "block_id"}[mutation]
        rows[0] = replace(rows[0], statement_account={**rows[0].statement_account, key: "changed"})
    else:
        patch = {"cent": {"amount": 9.91}, "sign": {"amount": -9.9}, "date": {"date": "2026-11-02"},
                 "memo": {"description": "SALDO INICIAL"}, "reference": {"document_number": "777"},
                 "source": {"source_line": 99}, "deleted": {"is_deleted": True}}
        rows[0] = replace(rows[0], **patch[mutation])
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        check()
    assert "stage=report" in caplog.text
    assert not any(secret in caplog.text for secret in ("12345", "TARIFA", "9.90"))


@pytest.mark.real_http
def test_independent_reference_detects_agreeing_but_incomplete_exports(tmp_path):
    # Simulate a loss upstream. Financial controls alone cannot see the missing pair.
    with public_client(tmp_path) as client:
        response = client.post("/convert", data=OWNER, files={"file": ("partial.csv", encode(BASE[:2], "csv"))})
        data = response.json()["analysis"]
        assert cents(data["net_total"]) == 6550
        key = data["analysis_id"]
        exported = [cents(v) for v in read_export(client, key, OWNER, "ofx")["TRNAMT"]]
        assert [cents(r["amount"]) for r in read_export(client, key, OWNER, "csv")] == exported
        sheet = read_export(client, key, OWNER, "xlsx")["Conversao"]
        assert [cents(r[2] or 0) - cents(r[3] or 0) for r in sheet[1:]] == exported
        assert Counter(v for _, _, v, _ in BASE) - Counter(exported) == Counter({-1367: 1, 1367: 1})


@pytest.mark.parametrize("review", [False, True])
def test_review_does_not_reclassify_a_confirmed_posting(review):
    rows = [*BASE[:2], ("2028-04-30", "TED SALDO ANTERIOR", -1367, ""), BASE[3]]
    result = interpreted(rows, review=review)
    verify(result, rows, 6550)
    if review:
        assert result.pdf_processing_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_mixed_opening_remains_a_control(fmt):
    result = convert([("2028-04-01", "SALDO ANTERIOR", 10000, ""), *BASE], fmt)
    verify(result, BASE, 6550)
    assert (result.opening_balance, result.closing_balance) == (100, 165.5)


@pytest.mark.parametrize("fmt", ["csv", "xlsx", "ofx"])
@pytest.mark.parametrize("label", ["PAGAMENTO REFERENTE AO SALDO ANTERIOR", "PIX ESTORNO DO SALDO INICIAL",
                                   "PAGTO REFERENTE SALDO ANTERIOR", "COMPRA AJUSTE SALDO ANTERIOR",
                                   "DEVOLUÇÃO DO SALDO ANTERIOR", "DEPÓSITO DE SALDO ANTERIOR",
                                   "AJUSTE DE SALDO ANTERIOR", "TRANSF. PARA COBRIR SALDO ANTERIOR"])
def test_opening_citation_does_not_supply_a_balance_on_reimport(fmt, label):
    rows = [("2028-04-01", label, -1367, ""), ("2028-04-02", "PIX", 1367, "")]
    data = convert(rows, fmt)
    verify(data, rows, 0)
    assert data.opening_balance is None and data.closing_balance is None


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_matching_drops_in_both_projections_cannot_be_saved(fmt):
    result = build_default_conversion_pipeline().run(filename="test." + fmt, raw_bytes=encode(BASE, fmt), analysis_id="an_pair")
    data = result.analysis_data
    for rows in (data.preview_transactions, data.report_transactions):
        del rows[-2:]
    data.transactions_total = 2
    data.total_inflows, data.total_outflows = 65.50, 0
    storage = Mock()
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        persist_conversion_result(storage=storage, pipeline_result=result)
    storage.save_analysis.assert_not_called()


def test_mutating_the_inputs_in_place_cannot_change_the_reference():
    pipe = build_default_conversion_pipeline()
    normalize = pipe.normalize_transactions

    def corrupt(rows):
        rows[0].amount, rows[1].amount = rows[1].amount, rows[0].amount
        return normalize(rows)

    pipe.normalize_transactions = corrupt
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        interpreted(BASE, pipeline=pipe)


def test_stale_delivery_metadata_is_rejected():
    result = run_ledger(BASE, review=True)
    result.analysis_data.pdf_processing_metrics["export_recommendation"] = "safe_to_export"
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        persist_conversion_result(storage=Mock(), pipeline_result=result)


def test_review_history_is_not_opening_evidence(tmp_path):
    from app.application.storage_service import TempAnalysisStorage

    storage = TempAnalysisStorage(root_dir=tmp_path)
    data = convert(BASE, "xlsx")
    storage.save_analysis(data)
    row = data.report_transactions[2]
    storage.apply_convert_edits(data.analysis_id, [{
        "row_id": row.transaction_id, "date": row.date, "description": "SALDO ANTERIOR", "debit": 13.67,
    }])
    assert storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252").count("<STMTTRN>") == 4



def signature(data):
    return Counter((r.date, cents(r.amount), r.document_number, r.source_page, r.source_line)
                   for r in data.report_transactions)


def test_compensation_and_repetition_are_additive():
    # M1 and M2. Vary amounts, keep event dates and roles fixed.
    from random import Random

    rng = Random(4619)
    base = convert(BASE[:2], "csv")
    for _ in range(24):
        value = rng.randint(1, 99999)
        pair = [(BASE[2][0], "PIX LOJA", sign * value, "221") for sign in (-1, 1)]
        augmented = convert(BASE[:2] + pair, "csv")
        repeated = convert(BASE[:2] + pair + pair[:1], "csv")
        assert augmented.net_total == base.net_total
        assert signature(augmented) == signature(base) + signature(convert(pair, "csv"))
        assert augmented.transactions_total == base.transactions_total + 2
        assert signature(repeated) == signature(augmented) + Counter({(BASE[2][0], -value, "221", None, None): 1})
        assert len({r.transaction_id for r in repeated.report_transactions}) == 5


def test_equivalent_presentations_preserve_occurrences():
    # M3, M4, M6 and M7. The posting role is settled before normalization.
    result = run_ledger(BASE)
    data = result.analysis_data
    result.publication.check(replace(data, report_transactions=list(reversed(data.report_transactions))))
    changed = [(d, h + " SALDO ANTERIOR", value, ref) for d, h, value, ref in BASE]
    assert signature(interpreted(changed)) == signature(data)
    under_review = interpreted(changed, review=True)
    assert signature(under_review) == signature(interpreted(changed))
    assert under_review.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    spaced = [(d, "  " + h.lower().replace(" ", "   "), v, ref) for d, h, v, ref in BASE]
    assert signature(convert(spaced, "csv")) == signature(convert(BASE, "csv"))


def test_equivalent_monthly_splits_preserve_postings(monkeypatch):
    # M5. Contiguous months, same account, no corrections across cuts.
    from tests.test_multi_period_statements import bb_month, pdf

    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")

    def read(pages, offset=0):
        data = build_default_conversion_pipeline().run(
            filename="periodo.pdf", raw_bytes=pdf(pages), analysis_id="an_period", max_ocr_pages=0,
        ).analysis_data
        return Counter((r.date, cents(r.amount), r.document_number, r.source_page + offset, r.source_line)
                       for r in data.report_transactions)

    first, second = bb_month(1), bb_month(2, opening=1030)
    combined = read(first + second)
    assert sum(combined.values()) == 4
    assert combined == read(first) + read(second, len(first))


def test_reopening_projects_the_authorized_version(tmp_path):
    # M8. The original ledger remains the oracle for restoration.
    import re

    from app.application.storage_service import TempAnalysisStorage

    storage = TempAnalysisStorage(root_dir=tmp_path)
    result = run_ledger(BASE)
    persist_conversion_result(storage=storage, pipeline_result=result)
    data = result.analysis_data
    key = data.analysis_id
    row = data.report_transactions[2]

    def exported():
        reopened = TempAnalysisStorage(root_dir=tmp_path)
        text = reopened.get_convert_report_path(key, "ofx").read_text(encoding="cp1252")
        return [cents(x) for x in re.findall(r"<TRNAMT>([^<\r\n]+)", text)]

    before = exported()
    assert before == [cents(r.amount) for r in data.preview_transactions]
    storage.apply_convert_edits(key, [{"row_id": row.transaction_id, "action": "delete"}])
    assert exported() == before[:2] + before[3:]
    storage.apply_convert_edits(key, [{
        "row_id": row.transaction_id, "action": "restore", "date": row.date, "description": row.description, "debit": 13.67,
    }])
    assert exported() == before


def test_offsetting_changes_and_swapped_origins_invalidate_an_approved_version():
    # M9 and M10. Same net and gross, different occurrence associations.
    result = run_ledger(BASE)
    data = result.analysis_data
    result.publication.check(data)
    for field in ("amount", "source_line", "source_page", "document_number"):
        rows = list(data.report_transactions)
        left, right = (0, 1) if field == "amount" else (0, 2)
        a, b = rows[left], rows[right]
        rows[left] = replace(a, **{field: getattr(b, field)})
        rows[right] = replace(b, **{field: getattr(a, field)})
        with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
            result.publication.check(replace(data, preview_transactions=rows, report_transactions=rows))


@pytest.mark.parametrize("field", ["amount", "recommendation"])
def test_inconsistent_structured_result_cannot_reach_storage(monkeypatch, field):
    from app.application.conversion import result_persistence

    result = run_ledger(BASE, review=True)
    build = result_persistence.build_structured_conversion_result_from_analysis_data

    def stale(data):
        view = build(data)
        if field == "amount":
            view.transactions[0].amount += 1
        else:
            view.export.recommended_review = False
            view.export.recommendation_code = "safe_to_export"
        return view

    monkeypatch.setattr(result_persistence, "build_structured_conversion_result_from_analysis_data", stale)
    storage = Mock()
    with pytest.raises(InvalidFileContentError, match="preservar todos os lançamentos"):
        persist_conversion_result(storage=storage, pipeline_result=result)
    storage.save_analysis.assert_not_called()


def test_document_recommendation_alone_does_not_prove_posting_role():
    from app.application.models import NormalizedTransaction
    from app.application.parsers.service import ParsedDocument

    rows = [NormalizedTransaction("2029-01-01", "SALDO ANTERIOR", 50, "inflow"),
            NormalizedTransaction("2029-01-02", "VENDA", 10, "inflow")]
    parsed = ParsedDocument("pdf", rows, parse_metrics={"export_recommendation": "safe_to_export"})
    result = build_default_conversion_pipeline().run_parsed_document(
        document=ingest_uploaded_document(filename="test.pdf", raw_bytes=b"%PDF-1.4"),
        parsed_document=parsed, analysis_id="an_legacy", parse_ms=0)
    assert [r.amount for r in result.analysis_data.report_transactions] == [10]
