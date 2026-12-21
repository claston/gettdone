"""Synthetic occurrence oracles for REL-04.4.1. All expected amounts are signed cents."""
import csv
import json
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path

import pytest
from openpyxl import Workbook

from app.application.conversion.uploaded_document import ingest_uploaded_document
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.models import CanonicalTransaction, NormalizedTransaction
from app.application.movement_conservation import Controls, verify_publication
from app.application.normalization.text import normalize_description_text
from app.application.parsers.service import ParsedDocument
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


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("suffix", ["SALDO INICIAL", "sáldo   anterior", "SALDO FINAL", "Investimentos",
                                    "Rendimento crédito", "Débito 30/04 13,67", "SALDO INICIAL\nRendimento"])
def test_history_and_order_preserve_each_posting(fmt, suffix):
    original = convert(BASE, fmt)
    rows = [(d, h + " " + suffix if i >= 2 else h, v, "") for i, (d, h, v, _) in enumerate(BASE)]
    changed = convert(rows, fmt)
    verify(changed, rows, 6550)
    assert changed.opening_balance is changed.closing_balance is None
    assert [(r.date, r.amount) for r in original.report_transactions] == [
        (r.date, r.amount) for r in changed.report_transactions]
    permuted = [rows[3], rows[0], rows[2], rows[1], rows[2]]
    recovered = convert(permuted, fmt)
    verify(recovered, permuted, 5183)
    assert Counter((r.date, r.amount) for r in recovered.report_transactions) == (
        Counter((r.date, r.amount) for r in changed.report_transactions) + Counter({("2028-04-30", -13.67): 1}))


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("label", ["Sáldo   Inicial", "SALDO ANTERIOR"])
def test_controls_require_structure(fmt, label):
    movements = [("2028-04-02", "TED SALDO ANTERIOR", -500, ""), ("2028-04-03", "SALDO FINAL", 300, "006")]
    rows = [("2028-04-01", label, 2000, ""), *movements, ("2028-04-30", "Saldo Final", 1800, "")]
    data = convert(rows, fmt)
    verify(data, movements, -200)
    assert (data.opening_balance, data.closing_balance) == (20, 18)


def interpreted(rows, *, text=None, balances=(47.26, 65.50, 51.83, 65.50), pipeline=None):
    transactions = [NormalizedTransaction(d, h, v / 100, "inflow" if v >= 0 else "outflow") for d, h, v, _ in rows]
    sources = [CanonicalTransaction(t.date, t.description, t.amount, t.type, source_page=i // 2 + 1,
                                    source_line=i + 10, external_reference_id=rows[i][3] or None,
                                    running_balance=balances[i]) for i, t in enumerate(transactions)]
    parsed = ParsedDocument("pdf", transactions, canonical_transactions=sources, running_balances=list(balances),
                            extracted_text=text, parse_metrics={"financial_controls_validated": 1,
                            "export_recommendation": "safe_to_export", "verified_opening_balance": 0,
                            "verified_closing_balance": 65.50, "printed_balance_checks": 4})
    return (pipeline or build_default_conversion_pipeline()).run_parsed_document(
        document=ingest_uploaded_document(filename="extrato.pdf", raw_bytes=b"%PDF-1.4"),
        parsed_document=parsed, analysis_id="an_q13", parse_ms=1).analysis_data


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


@pytest.mark.real_http
@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_downloads_and_round_trip_preserve_postings(tmp_path, fmt):
    rows = [(d, h + " SALDO ANTERIOR", v, "") for d, h, v, _ in BASE]
    with public_client(tmp_path) as client:
        result = client.post("/convert", data=OWNER, files={"file": ("test." + fmt, encode(rows, fmt))})
        assert result.status_code == 200, result.text
        data = result.json()["analysis"]
        assert data["opening_balance"] is data["closing_balance"] is None
        key = data["analysis_id"]
        expected = [4726, 1824, -1367, 1367]
        assert [cents(r["amount"]) for r in read_export(client, key, OWNER, "csv")] == expected
        sheet = read_export(client, key, OWNER, "xlsx")["Conversao"]
        assert [cents(r[2] or 0) - cents(r[3] or 0) for r in sheet[1:]] == expected
        ofx = client.get(f"/convert-report/{key}", params={**OWNER, "format": "ofx"})
        assert ofx.status_code == 200
        back = client.post("/convert", data=OWNER, files={"file": ("back.ofx", ofx.content)})
        assert back.status_code == 200, back.text
        assert [cents(r["amount"]) for r in back.json()["analysis"]["preview_transactions"]] == expected


@pytest.mark.parametrize("case", json.loads((Path(__file__).parent / "fixtures/conservation_cases.json").read_text(
    encoding="utf-8")), ids=lambda case: case["id"])
def test_reserved(case):
    for fmt in (["ofx"] if "bank" in case else ["csv", "xlsx"]):
        data = convert(case["rows"], fmt, **{k: case[k] for k in ("bank", "account") if k in case})
        verify(data, case["rows"], case["net"])
        assert data.opening_balance is None
        if fmt == "ofx":
            assert (data.bank_code, data.account_number) == (case["bank"], case["account"])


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


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_single_ted_never_supplies_opening(fmt):
    rows = [*BASE[:2], ("2028-04-30", "TED SALDO INICIAL", -1367, ""), BASE[3]]
    data = convert(rows, fmt)
    assert data.opening_balance is None
    verify(data, rows, 6550)
    assert data.closing_balance is None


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


@pytest.mark.parametrize("line", ["30/04 TED SALDO ANTERIOR 13,67 51,83", "SALDO INICIAL INVESTIMENTO 13,67",
                                  "30/04 TED SALDO INICIAL 13,67"])
def test_free_text_in_a_posting_is_not_opening_evidence(line):
    from app.application.default_conversion_pipeline import _resolve_opening_balance

    assert _resolve_opening_balance([], extracted_text="Data Historico Valor Saldo\n" + line) is None


@pytest.mark.parametrize("mutation", [
    "one", "pair", "repeat", "duplicate", "swap", "cent", "sign", "date", "account", "currency",
    "block", "memo", "reference", "source", "replace_occurrence", "deleted",
])
def test_mutations_after_interpretation_are_localized(mutation, caplog):
    from tests.test_ofx_accounts import block

    raw = document(block("12345", entry("1", "9.90"), entry("2"), entry("3")),
                   block("67890", entry("4", "-15.00")))
    result = build_default_conversion_pipeline().run(filename="test.ofx", raw_bytes=raw, analysis_id="an_scope")
    parsed = result.parsed_document
    preview = result.analysis_data.preview_transactions
    rows = list(result.analysis_data.report_transactions)
    sequences = {i: i + 1 for i in range(4)}

    def check():
        verify_publication(parsed, parsed.transactions, sequences, Controls(), preview, rows)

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
