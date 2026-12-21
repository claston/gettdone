"""REL-04.4.1.2. Expectations here are independent of the matching text key."""
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from app.application import conversion_pipeline as pipeline_module
from app.application.conversion.result_persistence import persist_conversion_result
from app.application.default_conversion_pipeline import _resolve_opening_balance, build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.movement_conservation import Controls
from app.application.storage_service import TempAnalysisStorage
from tests.ocr_conversion_http_helpers import public_client
from tests.test_movement_conservation import BASE, convert, encode, interpreted
from tests.test_ofx_corrections import OWNER, cents
from tests.test_passive_conversion import read_export
from tests.test_pdf_description_integrity import HEADER, generate_native_text_pdf

OPEN = ("2026-11-01", "SALDO ANTERIOR", 10000, "")
PAY = ("2026-11-02", "TED LAGO", -12000, "009")
LAST = ("2026-11-04", "SALDO FINAL 李", -2000, "")
MONTH = [OPEN, ("2026-11-02", "PIX HORTA", 3107, "0001"), ("2026-11-04", "BOLETO LUA", -420, "0002"),
         ("2026-12-01", "SALDO ANTERIOR", 12687, ""), ("2026-12-03", "TED MAIA", -500, "111")]
ERROR = "preservar todos os lançamentos"


def postings(data):
    def project(rows):
        return [(r.date, r.description, cents(r.amount), r.document_number or "") for r in rows]
    rows = project(data.report_transactions)
    assert rows == project(data.preview_transactions)
    assert len(rows) == data.transactions_total == len({r.transaction_id for r in data.report_transactions})
    assert sum(r[2] for r in rows) == cents(data.net_total)
    return rows


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_w14_monthly_opening_is_a_checkpoint(fmt):
    data = convert(MONTH, fmt)
    assert postings(data) == [MONTH[1], MONTH[2], MONTH[4]]
    assert [r.source_sequence for r in data.report_transactions] == [2, 3, 5]
    assert (data.total_inflows, data.total_outflows, data.closing_balance) == (31.07, -9.2, 121.87)


@pytest.mark.real_http
@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_w13_debit_closes_by_coincidence(tmp_path, fmt):
    with public_client(tmp_path) as client:
        response = client.post("/convert", data=OWNER, files={"file": ("test." + fmt, encode([OPEN, PAY, LAST], fmt))})
        assert response.status_code == 200
        data = response.json()["analysis"]
        assert [(r["description"], cents(r["amount"])) for r in data["preview_transactions"]] == [
            ("TED LAGO", -12000), ("SALDO FINAL 李", -2000)]
        assert (data["net_total"], data["closing_balance"]) == (-140, -40)
        key = data["analysis_id"]
        assert [(r["description"], cents(r["amount"])) for r in read_export(client, key, OWNER, "csv")] == [
            ("TED LAGO", -12000), ("SALDO FINAL 李", -2000)]
        sheet = read_export(client, key, OWNER, "xlsx")["Conversao"]
        assert [(r[1], cents(r[3])) for r in sheet[1:]] == [("TED LAGO", 12000), ("SALDO FINAL 李", 2000)]
        ofx = client.get(f"/convert-report/{key}", params={**OWNER, "format": "ofx"})
        assert ofx.status_code == 400 and "incompatível" in ofx.text


@pytest.mark.parametrize("line", ["SALDO ANTERIOR: PIX 20,00", "SALDO ANTERIOR - ACERTO 12,45",
                                  "SALDO INICIAL 04/2026 LOJA 13,67", "SALDO INICIAL: PEDIDO 40,00 30,00"])
def test_free_text_does_not_prove_opening(line):
    assert _resolve_opening_balance([], extracted_text="Data Historico Valor Saldo\n" + line) is None


@pytest.mark.parametrize("memo", ["SALDO ANTERIOR: PIX 20,00", "TED LOJA 20,00", "SALDO INICIAL 04/2026 LOJA 13,67"])
def test_grouped_amount_or_position_is_ambiguous(memo, monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    raw = generate_native_text_pdf(([*HEADER, "03/11/2026", "PIX LOJA", "350,50", "27/11/2026", memo, "-75,40"],))
    with pytest.raises(InvalidFileContentError, match="página 1.*valor.*saldo"):
        build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=raw, analysis_id="an_amb")


def test_grouped_ambiguity_does_not_depend_on_length_of_previous_memo(monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    raw = generate_native_text_pdf(([*HEADER, "04/07/2028", "PIX", "DO CLIENTE", "10,00",
                                     "07/07/2028", "TED CONTRATO 11,25", "-1,25"],))
    with pytest.raises(InvalidFileContentError, match="página 1.*valor.*saldo"):
        build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=raw, analysis_id="an_multi")


def test_reference_and_delimiter_do_not_prove_a_dated_control():
    movement = ("2026-11-04", "SALDO FINAL:", -2000, "705")
    data = convert([OPEN, PAY, movement], "csv")
    assert [r.source_sequence for r in data.report_transactions] == [2, 3]
    assert data.closing_balance == -40


def test_typed_opening_at_month_boundary_cannot_inflate_balance():
    raw = ("Data;Historico;Valor;Tipo\n2027-08-01;SALDO ANTERIOR;30,00;CREDIT\n"
           "2027-08-02;PIX;5,00;CREDIT\n2027-09-01;SALDO ANTERIOR;35,00;CREDIT\n"
           "2027-09-11;TED;-3,00;DEBIT\n").encode()
    data = build_default_conversion_pipeline().run(filename="m.csv", raw_bytes=raw, analysis_id="an_m").analysis_data
    assert (data.closing_balance, data.net_total) == (32, 2)
    assert [r.source_sequence for r in data.report_transactions] == [2, 4]


@pytest.mark.parametrize("validated", [True, False])
def test_selection_cannot_silently_authorize_a_loss(monkeypatch, validated):
    monkeypatch.setattr(pipeline_module, "classify_controls", lambda *a, **kw: Controls(frozenset({1, 2})))
    with pytest.raises(InvalidFileContentError, match=ERROR):
        interpreted(BASE) if validated else convert(BASE, "csv")


def test_selection_cannot_reintroduce_a_control(monkeypatch):
    monkeypatch.setattr(pipeline_module, "classify_controls", lambda *a, **kw: Controls())
    with pytest.raises(InvalidFileContentError, match=ERROR):
        convert([OPEN, PAY], "csv")


@pytest.mark.parametrize("mutation", ["value", "pair", "pop", "account"])
def test_in_place_normalization_cannot_change_its_reference(mutation):
    pipeline = build_default_conversion_pipeline()
    normalize = pipeline.normalize_transactions

    def change(rows):
        if mutation == "account":
            rows[0].statement_account["account_number"] = "000000099"
        elif mutation == "pop":
            rows.pop()
        else:
            rows[0].amount += 1
            if mutation == "pair":
                rows[1].amount -= 1
        return normalize(rows)

    pipeline.normalize_transactions = change
    with pytest.raises(InvalidFileContentError, match=ERROR):
        if mutation == "account":
            pipeline.run(filename="case.ofx", raw_bytes=encode(BASE, "ofx"), analysis_id="an_scope")
        else:
            interpreted(BASE, pipeline=pipeline)


@pytest.mark.parametrize("mutation", ["pair", "id", "position", "regions", "late_cent"])
def test_built_analysis_must_still_match_the_validated_set(monkeypatch, mutation):
    from tests.test_passive_conversion import FIXTURES

    build = pipeline_module.AnalysisData

    def change(**kwargs):
        data = build(**kwargs)
        rows = data.report_transactions
        if mutation == "pair":
            del rows[1:3]
        elif mutation == "id":
            rows[0].transaction_id = rows[1].transaction_id
        elif mutation == "position":
            rows[0].running_balance = 999.99
        elif mutation == "regions":
            assert rows[0].source_regions
            rows[0].source_regions.clear()
        else:
            rows[0].amount = round(rows[0].amount + 0.01, 2)
        return data

    monkeypatch.setattr(pipeline_module, "AnalysisData", change)
    with pytest.raises(InvalidFileContentError, match=ERROR):
        if mutation == "regions":
            build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=(FIXTURES / "Extrato-B.pdf").read_bytes(),
                                                    analysis_id="an_real_regions")
        else:
            convert(BASE, "csv")


def test_pdf_regions_survive_normal_delivery():
    from tests.test_passive_conversion import FIXTURES

    result = build_default_conversion_pipeline().run(
        filename="case.pdf", raw_bytes=(FIXTURES / "Extrato-B.pdf").read_bytes(), analysis_id="an_regions")
    first = result.analysis_data.report_transactions[0]
    assert first.source_regions
    assert first.source_regions == result.analysis_data.preview_transactions[0].source_regions
    assert first.source_regions == result.parsed_document.canonical_transactions[0].source_regions


def test_reordered_report_preserves_export_memos_and_statement_membership(monkeypatch):
    pipeline = build_default_conversion_pipeline()
    run = pipeline.run_parsed_document

    def with_blocks(**kwargs):
        parts = [dict(id=key, included_in_statement=True, pages=[i]) for i, key in enumerate(("one", "two"), 1)]
        evidence = tuple(dict(count=2, validated=True, ledger_date=None) for _ in parts)
        kwargs["parsed_document"] = replace(kwargs["parsed_document"], document_parts=parts, block_evidence=evidence,
                                             source_page_texts=("", ""))
        return run(**kwargs)

    monkeypatch.setattr(pipeline, "run_parsed_document", with_blocks)
    rows = [(BASE[0][0], "PIX Arco!", *BASE[0][2:]), *BASE[1:]]
    before = interpreted(rows, pipeline=pipeline)
    verify = pipeline_module.verify_publication

    def reverse(reference, preview, report):
        report.reverse()
        verify(reference, preview, report)

    monkeypatch.setattr(pipeline_module, "verify_publication", reverse)
    after = interpreted(rows, pipeline=pipeline)
    assert [r.source_sequence for r in after.report_transactions] == [4, 3, 2, 1]
    assert after.source_descriptions == before.source_descriptions
    for key, offset in [("one", 0), ("two", 2)]:
        ids = [r.transaction_id for r in before.preview_transactions[offset:offset + 2]]
        assert before.ofx_evidence["blocks"][key]["row_ids"] == after.ofx_evidence["blocks"][key]["row_ids"] == ids


def test_totals_must_match_the_source_even_when_net_is_unchanged(monkeypatch):
    monkeypatch.setattr(pipeline_module, "monetary_totals", lambda rows: (80.17, -14.67, 65.5))
    with pytest.raises(InvalidFileContentError, match=ERROR):
        interpreted(BASE)


def test_export_memo_is_bound_even_when_search_key_is_unchanged(tmp_path):
    data = [("2027-11-09", "TED €", -300, "087")]
    result = build_default_conversion_pipeline().run(filename="x.csv", raw_bytes=encode(data, "csv"), analysis_id="an_raw")
    row = result.analysis_data.report_transactions[0]
    assert result.analysis_data.source_descriptions[row.transaction_id] == "TED €"
    result.analysis_data.source_descriptions[row.transaction_id] = "TED £"
    with pytest.raises(InvalidFileContentError, match=ERROR):
        persist_conversion_result(storage=TempAnalysisStorage(root_dir=tmp_path), pipeline_result=result)


@pytest.mark.parametrize("action", ["amount", "id", "bounds", "both"])
def test_m11_m12_mutation_before_storage(tmp_path, action):
    def run():
        return build_default_conversion_pipeline().run(filename="x.csv", raw_bytes=encode(BASE, "csv"), analysis_id="an_icf")

    original = run()
    storage = TempAnalysisStorage(root_dir=tmp_path / "control")
    persist_conversion_result(storage=storage, pipeline_result=original)
    changed = run()
    data = changed.analysis_data
    assert postings(data) == postings(original.analysis_data)
    if action == "both":
        for rows in (data.report_transactions, data.preview_transactions):
            rows[0].amount, rows[1].amount = 47.27, 18.23
        assert sum(cents(r.amount) for r in data.report_transactions) == cents(data.net_total)
    elif action == "bounds":
        data.closing_balance = 12
    elif action == "id":
        data.report_transactions[0].transaction_id = "txn_changed"
    else:
        data.report_transactions[0].amount = 47.27
    storage = TempAnalysisStorage(root_dir=tmp_path / "changed")
    with pytest.raises(InvalidFileContentError, match=ERROR):
        persist_conversion_result(storage=storage, pipeline_result=changed)
    assert not list((tmp_path / "changed").iterdir())


def test_m01_m02_m05_m06_m09_source_variations():
    original = [OPEN, PAY, (LAST[0], "PAGAMENTO", -2000, "")]
    baseline = convert(original, "csv")
    assert postings(baseline) == original[1:]
    changed = convert([OPEN, PAY, LAST], "csv")
    assert postings(changed) == [PAY, LAST]
    assert changed.closing_balance == baseline.closing_balance == -40
    alternate = [("2026-11-01", " sÁldo   ANTERIOR: ", 10000, ""), PAY, LAST]
    assert postings(convert(alternate, "csv")) == postings(changed) == postings(convert(alternate, "xlsx"))
    with_ref = convert([OPEN, PAY, (*LAST[:3], "005")], "csv")
    assert [r[:3] for r in postings(with_ref)] == [r[:3] for r in postings(changed)]
    assert postings(with_ref)[-1][3] == "005"
    assert postings(convert([PAY, LAST], "csv")) == postings(changed)


def test_m03_m04_m07_m08_signed_multiset():
    def result(rows):
        data = convert(rows, "xlsx")
        return Counter(postings(data)), cents(data.net_total)

    original, net = result(BASE)
    pair = [("2028-04-30", "FRETE", v, "") for v in (-37, 37)]
    assert result(BASE + pair) == (original + Counter(pair), net)
    assert result(BASE + BASE[:1]) == (original + Counter(BASE[:1]), net + BASE[0][2])
    assert result(BASE[::-1]) == (original, net)
    changed = [(*BASE[0][:2], BASE[0][2] + 1, ""), *BASE[1:]]
    assert result(changed) == (original - Counter(BASE[:1]) + Counter(changed[:1]), net + 1)


def test_m10_restore_recovers_export_and_identity(tmp_path):
    storage = TempAnalysisStorage(root_dir=tmp_path)
    data = convert(BASE, "csv")
    storage.save_analysis(data)
    key = data.analysis_id

    def records():
        return storage.get_convert_report_path(key, "ofx").read_text("cp1252").split("<BANKTRANLIST>")[1]

    before = records()
    ident = data.report_transactions[2].transaction_id
    for action, fields in [("update", dict(description="SALDO INICIAL", date=BASE[2][0], debit=13.68)),
                           ("delete", {}), ("restore", dict(date=BASE[2][0], description=BASE[2][1],
                                                            debit=13.67, document_number=BASE[2][3]))]:
        storage.apply_convert_edits(key, [dict(action=action, row_id=ident, **fields)])
        current = records()
        assert current.count("<STMTTRN>") == (3 if action == "delete" else 4)
        assert (current == before) == (action == "restore")


@pytest.mark.parametrize("case", json.loads((Path(__file__).parent / "fixtures/classification_cases.json").read_text(
    encoding="utf-8")), ids=lambda case: case["id"])
def test_frozen_challenge(case):
    for fmt in ("csv", "xlsx"):
        if case.get("conflict"):
            with pytest.raises(InvalidFileContentError, match="saldo"):
                convert(case["rows"], fmt)
            continue
        data = convert(case["rows"], fmt)
        expected = [case["rows"][i - 1] for i in case["active"]]
        assert [(d, c, ref) for d, _, c, ref in postings(data)] == [(d, c, ref) for d, _, c, ref in expected]
        assert [r.source_sequence for r in data.report_transactions] == case["active"]
        assert (data.opening_balance, data.closing_balance) == tuple(
            None if case[key] is None else case[key] / 100 for key in ("opening", "closing"))
