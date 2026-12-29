"""REL-02.3. Monetary oracles in cents from synthetic statements, independent of the reader."""
import json
from contextlib import contextmanager
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.application.review_commands import ReviewCommandService
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_grouped_balance_controls import ORIGINAL, POSITIONS, original_cells, variant
from tests.test_passive_conversion import FIXTURES, MOVEMENTS, cents, read_export

pytestmark = pytest.mark.real_http
EDITED = [135150, 123120, 122130, 121140, 141140, 133600]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


@contextmanager
def review(tmp_path, raw, pro, *, filename="case.pdf", content_type="application/pdf"):
    with (worker_case(tmp_path, raw, filename=filename, content_type=content_type, include_batch_id=True)
          if pro else public_client(tmp_path)) as session:
        if pro:
            client, job, batch = session
            context = {"job_id": job["job_id"], "batch_id": batch}
            owner = {}
            initial = job["result"]["analysis"]
        else:
            client = session
            context = {}
            owner = {"anonymous_fingerprint": "synthetic-rel023"}
            response = client.post("/convert", data=owner, files={"file": (filename, raw, content_type)})
            assert response.status_code == 200
            initial = response.json()["analysis"]
        identifier = initial["analysis_id"]
        path = tmp_path / ("worker-analyses" if pro else "analyses") / identifier / "analysis.json"
        endpoint = ("/api/pro" if pro else "") + "/convert-edits/" + identifier

        def save(edits, **settings):
            body = {**context, "edits": edits, **settings}
            response = client.post(endpoint, params=owner, json=body)
            assert response.status_code == 200, response.text
            return response.json()

        def export(fmt):
            if fmt == "report":
                raw = ((path.parent / "report.xlsx").read_bytes() if pro else
                       client.get("/report/" + identifier, params=owner).content)
                return list(load_workbook(BytesIO(raw), data_only=True)["Transacoes"].values)[1:]
            return read_export(client, identifier, owner, fmt)

        def reopen():
            stored = json.loads(path.read_text(encoding="utf8"))
            if pro:
                job = client.get("/api/pro/conversion-batches/" + batch).json()["jobs"][0]
                analysis = job["result"]["analysis"]
                for key in ("statement_balance_check", "opening_balance", "closing_balance", "document_parts", "updated_at"):
                    assert analysis[key] == stored[key]
                if stored.get("statement_balance_check"):
                    assert analysis["review_guidance"]["category"] == "financial_discrepancy"
                    assert analysis["pdf_processing_metrics"]["balance_validation_status"] == "review_required"
            return stored

        yield initial, save, export, reopen


def change(row, credit=351.50, **fields):
    return {"row_id": row["transaction_id"], "date": row["date"], "description": row["description"],
            "credit": credit, **fields}


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
@pytest.mark.parametrize("reverse", [False, True])
def test_review_export_reopen_and_restore(tmp_path, pro, reverse):
    with review(tmp_path, variant(reverse=reverse), pro) as (a, save, export, reopen):
        first = a["preview_transactions"][-1 if reverse else 0]
        original = reopen()
        initial_ofx = export("ofx")
        assert initial_ofx["DTASOF"] == ["20261130000000[-3:BRT]"]
        edited = change(first)
        version = save([edited], operation_id="add-one", expected_updated_at=original["updated_at"])
        assert version == save([edited], operation_id="add-one", expected_updated_at=original["updated_at"])
        assert [cents(version[k]) for k in ("total_inflows", "total_outflows", "net_total")] == [55150, -21550, 33600]
        assert [cents(version[k]) for k in ("opening_balance", "closing_balance")] == [100000, 133500]
        check = version["statement_balance_check"]
        assert [cents(check[k]) for k in ("expected_balance", "reported_balance", "difference")] == [133600, 133500, -100]
        assert (check["reference_page"], check["reference_line"], check["reference_date"]) == (
            1, 39 if reverse else 18, "2026-11-01")
        positions = EDITED[::-1] if reverse else EDITED
        amounts = [35150, -12030, -990, -990, 20000, -7540][::-1 if reverse else 1]
        for description in (first["description"], "PIX REVISTO"):
            assert save([change(first, description=description)])["statement_balance_check"] == check
            state = reopen()
            part = state["document_parts"][0]
            assert part["balance_controls"] == original["document_parts"][0]["balance_controls"]
            assert part["requires_review"] and cents(part["calculated_closing_balance"]) == 133600
            assert state["structured_result"]["export"]["recommended_review"]
            assert state["structured_result"]["balances"]["closing_balance"] == 1335
            for rows in (state["preview_transactions"], state["report_transactions"], state["structured_result"]["transactions"]):
                assert [cents(row["running_balance"]) for row in rows] == positions
            for _ in range(2):
                ofx = export("ofx")
                assert ofx["BALAMT"] == ["1335.00"] and [cents(n) for n in ofx["TRNAMT"]] == amounts
                assert ofx["DTASOF"] == initial_ofx["DTASOF"]
                assert len(set(ofx["FITID"])) == 6
                book = export("xlsx")
                assert [cents(r[4]) for r in book["Conversao"][1:]] == positions
                assert [cents(r[1]) for r in book["Resumo"][1:4]] == [100000, 133500, 133600]
                assert [cents(r["amount"]) for r in export("csv")] == amounts
                assert [cents(r[2]) for r in export("report")] == amounts
                assert reopen() == state
        restored = save([change(first, 350.50, action="restore")])
        assert restored["statement_balance_check"] is None
        state = reopen()
        for key in ("document_parts", "pdf_processing_metrics", "opening_balance", "closing_balance",
                    "preview_transactions", "report_transactions", "statement_balance_check"):
            assert state[key] == original[key]
        assert export("ofx") == initial_ofx
        assert [cents(r[4]) for r in export("xlsx")["Conversao"][1:]] == (POSITIONS[::-1] if reverse else POSITIONS)


@pytest.mark.parametrize("pro", [False, True])
@pytest.mark.parametrize("value", [125.25, 0, -125.25])
def test_explicit_closing_survives_later_edits_without_inventing_opening(tmp_path, pro, value):
    raw = (FIXTURES / "Extrato-B.pdf").read_bytes()
    with review(tmp_path, raw, pro) as (a, save, export, reopen):
        assert export("ofx")["BALAMT"] == []
        save([], closing_balance=value)
        updated = save([change(a["preview_transactions"][0])])
        assert updated["opening_balance"] is updated["statement_balance_check"] is None
        assert all(row["running_balance"] is None for row in updated["preview_transactions"])
        assert updated["closing_balance"] == reopen()["convert_closing_balance"] == value
        assert export("ofx")["BALAMT"] == [f"{value:.2f}"]
        assert export("ofx")["DTASOF"] == ["20261127000000[-3:BRT]"]
        assert export("xlsx")["Resumo"][2][1] == value


@pytest.mark.parametrize("opening,calculated", [(1000, 133500), (0, 33500), (-1000, -66500)])
def test_manual_opening_only_is_not_an_observed_closing(tmp_path, opening, calculated):
    with review(tmp_path, (FIXTURES / "Extrato-B.pdf").read_bytes(), False) as (_, save, export, reopen):
        saved = save([], opening_balance=opening)
        assert saved["opening_balance"] == reopen()["convert_opening_balance"] == opening
        assert saved["statement_balance_check"] is saved["closing_balance"] is None
        assert cents(saved["preview_transactions"][-1]["running_balance"]) == calculated
        assert export("ofx")["BALAMT"] == []
        assert export("xlsx")["Resumo"][1:3] == [("Saldo anterior revisado", opening), ("Saldo final", None)]


def test_manual_bounds_retain_original_controls_and_independent_difference(tmp_path):
    with review(tmp_path, ORIGINAL, False) as (a, save, export, reopen):
        saved = save([], opening_balance=0, closing_balance=-10)
        assert saved["opening_balance"] == 0 and saved["closing_balance"] == -10
        assert saved["statement_balance_check"]["difference"] == 1000
        assert reopen()["document_parts"][0]["balance_controls"] == a["document_parts"][0]["balance_controls"]
        assert export("ofx")["BALAMT"] == ["-10.00"]
        assert export("ofx")["DTASOF"] == ["20261127000000[-3:BRT]"]
        summary = dict(export("xlsx")["Resumo"][1:])
        assert summary["Saldo anterior informado no PDF"] == 1000
        assert summary["Saldo anterior revisado"] == 0
        assert summary["Saldo final informado no PDF"] == 1335
        assert summary["Saldo final calculado na conversão"] == 335
        assert summary["Saldo final revisado"] == -10


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_manual_same_value_uses_latest_active_day_without_changing_printed_date(tmp_path, pro):
    with review(tmp_path, ORIGINAL, pro) as (a, save, export, reopen):
        last = a["preview_transactions"][-1]
        save([], closing_balance=1335)
        assert export("ofx")["DTASOF"] == ["20261127000000[-3:BRT]"]
        save([{"action": "delete", "row_id": last["transaction_id"]}])
        assert export("ofx")["DTASOF"] == ["20261119000000[-3:BRT]"]
        save([change(last, credit=None, debit=75.40, action="restore")])
        assert export("ofx")["DTASOF"] == ["20261127000000[-3:BRT]"]
        assert reopen()["document_parts"][0]["balance_controls"][-1]["date"] == "2026-11-30"


@pytest.mark.parametrize("available", [False, True], ids=["missing", "available"])
def test_only_eligible_ledger_controls_can_supply_a_closing(tmp_path, available):
    raw = variant(replace={"SALDO FINAL": "SALDO FINAL DISPONÍVEL"}) if available else variant(closing=None)
    with review(tmp_path, raw, False) as (a, save, export, reopen):
        saved = save([change(a["preview_transactions"][0])])
        assert saved["closing_balance"] is saved["statement_balance_check"] is None
        assert reopen()["document_parts"][0]["calculated_closing_balance"] == 1336
        assert export("ofx")["BALAMT"] == (["1335.00"] if available else [])
        text = (tmp_path / "analyses" / a["analysis_id"] / "converted.ofx").read_text("cp1252")
        assert "<LEDGERBAL>" not in text
        assert ("<AVAILBAL>" in text) is available
        assert export("ofx")["DTASOF"] == (["20261130000000[-3:BRT]"] if available else [])


def test_printed_position_is_evidence_even_when_a_row_is_deleted_then_restored(tmp_path):
    lines = original_cells()
    lines.insert(lines.index("19/11/2026"), "1.210,40")
    with review(tmp_path, generate_native_text_pdf((lines,)), False) as (a, save, export, reopen):
        first, *_, fee, _, _ = a["preview_transactions"]
        save([{"action": "delete", "row_id": fee["transaction_id"]}])
        save([change(first)])
        saved = save([{"action": "restore", "row_id": fee["transaction_id"], "date": fee["date"],
                       "description": fee["description"], "debit": 9.90}])
        row = saved["preview_transactions"][3]
        assert cents(row["balance_check"]["reported_balance"]) == 121040
        assert cents(row["balance_check"]["expected_balance"]) == 121140
        assert saved["transactions_total"] == len(MOVEMENTS)
        prepared = ReviewCommandService().prepare_export(reopen(), bank_code="341")
        assert prepared.effective_overrides["closing_balance"] == 1335
        assert save([change(first, 350.50)])["preview_transactions"][3]["balance_check"] is None


def test_inferred_opening_does_not_become_independent_validation(tmp_path):
    with review(tmp_path, variant(None), False) as (a, save, export, reopen):
        saved = save([change(a["preview_transactions"][0])])
        part = reopen()["document_parts"][0]
        assert part["opening_origin"] == "inferred" and part["requires_review"]
        assert part["calculated_closing_balance"] == 1336
        assert saved["statement_balance_check"] is None
        assert export("ofx")["BALAMT"] == ["1335.00"]
        assert export("ofx")["DTASOF"] == ["20261130000000[-3:BRT]"]
        assert not reopen()["pdf_processing_metrics"]["financial_controls_validated"]


def test_revert_recovers_an_original_mismatch_not_a_clean_statement(tmp_path):
    with review(tmp_path, variant(closing="1.336,00"), True) as (a, save, export, reopen):
        first = a["preview_transactions"][0]
        assert save([change(first)])["statement_balance_check"] is None
        assert export("ofx")["BALAMT"] == ["1336.00"]
        save([change(first, 350.50)])
        assert reopen()["statement_balance_check"]["difference"] == 1


def test_out_of_period_date_does_not_compare_or_display_stale_calculations(tmp_path):
    with review(tmp_path, ORIGINAL, False) as (a, save, export, reopen):
        first = a["preview_transactions"][0]
        edited = save([change(first, date="2026-10-31")])
        assert edited["statement_balance_check"] is None
        assert all(r["running_balance"] is None for r in edited["preview_transactions"])
        assert export("xlsx")["Resumo"][3][1] is None
        assert reopen()["document_parts"][0]["requires_review"]
        assert save([change(first, 350.50)])["preview_transactions"][-1]["running_balance"] == 1335


def test_legacy_explicit_ofx_setting_is_not_lost_by_a_subsequent_memo_edit(tmp_path):
    with public_client(tmp_path) as client:
        owner = {"anonymous_fingerprint": "synthetic-legacy-ofx"}
        response = client.post("/convert", data=owner, files={"file": ("case.pdf", ORIGINAL, "application/pdf")})
        analysis = response.json()["analysis"]
        identifier = analysis["analysis_id"]
        first = analysis["preview_transactions"][0]
        ofx = client.get("/convert-report/" + identifier, params={**owner, "format": "ofx", "closing_balance": 0})
        assert "<BALAMT>0.00" in ofx.text
        assert "<DTASOF>20261127" in ofx.text
        saved = client.post("/convert-edits/" + identifier, params=owner,
                            json={"edits": [change(first, 350.50, description="PIX REVISTO")]})
        assert saved.json()["closing_balance"] == 0
        assert read_export(client, identifier, owner, "ofx")["BALAMT"] == ["0.00"]
        summary = dict(read_export(client, identifier, owner, "xlsx")["Resumo"][1:])
        assert summary["Saldo final revisado"] == 0
        assert summary["Saldo final informado no PDF"] == 1335
