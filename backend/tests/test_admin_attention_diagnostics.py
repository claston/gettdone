import csv
import io
import json
from datetime import datetime, timezone

import pytest

from app.dependencies import get_access_control_service
from app.main import app
from tests.http_runtime import LoopbackClient
from tests.test_admin_dashboard_api import _build_dashboard_client
from tests.test_admin_dashboard_http_real_api import _run_http_server
from tests.test_admin_statement_periods import NOW, job

URL = "/admin/dashboard/attention.csv"


def record(service, identifier, user=None, **kwargs):
    fields = dict(filename="private.pdf", model="Sicredi", conversion_type="pdf-conversion", status="Falha",
                  transactions_count=0, pages_count=1, scanned_likely=False, ocr_used=False,
                  ocr_pages_processed=0, duration_ms=50, error_code="insufficient_text", error_stage="parse")
    fields.update(kwargs)
    if user:
        service.record_user_conversion(user_id=user, processing_id=identifier,
                                       created_at=service.now_provider().isoformat(), **fields)
    else:
        service.record_anonymous_conversion_event(event_id=identifier, anonymous_fingerprint="private", **fields)


def rows(response):
    assert response.status_code == 200
    decoded = response.content.decode("utf-8-sig")
    assert "private" not in decoded
    return {r["identificador"]: r for r in csv.DictReader(io.StringIO(decoded), delimiter=";")}


@pytest.mark.real_http
def test_attention_diagnostics_http(tmp_path):
    with _run_http_server(tmp_path) as base, LoopbackClient(timeout=10) as client:
        url = base + URL + "?date=2026-09-09"
        assert client.get(url).status_code == 401
        service = app.dependency_overrides[get_access_control_service]()
        user = service.register_user(name="Synthetic", email="user@example.com", password="strong-pass")
        token = service.create_user_session(user_id=user.user_id).access_token
        assert client.get(url, headers={"Authorization": f"Bearer {token}"}).status_code == 403
        record(service, "evt_sicredi", error_subcode="financial_validation_failed", ocr_attempted=True,
               ocr_used=True, ocr_engine="aws_textract", selected_parser="layout_specific_controlled_ocr",
               document_type="bank_statement", layout_inference_name="sicredi_signed_balance_columns_ocr_v1",
               failure_diagnostics={"layout_bank_code": "748", "parser_completed": False,
                                    "missing_signals": ["amount_pattern", "private"], "error_detail_excerpt": "private"})
        record(service, "evt_timeout", ocr_attempted=True, ocr_engine="tesseract",
               failure_diagnostics={"bank_code": "748", "parser_completed": True})
        record(service, "evt_legacy", model="Não identificado", error_subcode="private_message",
               ocr_engine="private message", failure_diagnostics={"parser_completed": "private"})
        assert client.post(base + "/admin/auth/login",
                           json={"email": "admin@example.com", "password": "admin-pass"}).status_code == 200
        record(service, "evt_unknown", layout_inference_name="unknown", warning_types=["manual_review_recommended"])
        response = client.get(url)
        assert "conversoes-atencao-2026-09-09.csv" in response.headers["content-disposition"]
        data = rows(response)
        assert data["evt_unknown"]["layout_reconhecido"] == "unknown"
        assert data["evt_unknown"]["recomendacao_revisao"] == "review_recommended"
        sicredi = data["evt_sicredi"]
        assert sicredi["codigo_erro"] == "insufficient_text"
        assert sicredi["subcodigo_erro"] == "financial_validation_failed"
        assert sicredi["codigo_bancario"] == "748" and sicredi["origem_codigo_bancario"] == "layout"
        assert sicredi["parser_concluido"] == "não" and sicredi["parser"] == "layout_specific_controlled_ocr"
        assert sicredi["ocr_tentado"] == sicredi["usa_ocr"] == "sim"
        assert sicredi["motor_ocr"] == "aws_textract" and sicredi["sinais_ausentes"] == "amount_pattern"
        timeout = data["evt_timeout"]
        assert timeout["ocr_tentado"] == "sim" and timeout["usa_ocr"] == "não"
        assert timeout["parser_concluido"] == "sim" and timeout["origem_codigo_bancario"] == "diagnostico"
        legacy = data["evt_legacy"]
        assert legacy["ocr_tentado"] == legacy["usa_ocr"] == "não"
        assert legacy["parser_concluido"] == legacy["codigo_bancario"] == legacy["layout_reconhecido"] == ""
        assert legacy["recomendacao_revisao"] == ""
        assert set(rows(client.get(url + "&identity_type=registered"))) == {"an_http_dashboard"}
        assert client.get(base + URL + "?date=2026-02-30").status_code == 400


def test_attention_day_boundaries_and_default(tmp_path):
    client, service, clock, user = _build_dashboard_client(tmp_path)
    try:
        for index, stamp in enumerate(["15T02:59:59.999999", "15T03:00:00", "16T02:59:59.999999", "16T03:00:00"]):
            clock["now"] = datetime.fromisoformat("2026-12-" + stamp + "+00:00")
            record(service, f"evt_{index}", user if index % 2 else None)
        clock["now"] = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
        client.post("/admin/auth/login", json={"email": "admin@example.com", "password": "admin-pass"})
        assert list(rows(client.get(URL + "?date=2026-12-15"))) == ["evt_2", "evt_1"]
        assert list(rows(client.get(URL))) == ["evt_3"]
    finally:
        app.dependency_overrides.clear()
        service.close()


@pytest.mark.parametrize("owner_ok,expired", [(True, False), (False, False), (True, True)])
def test_sales_review_uses_only_matching_unexpired_result(tmp_path, owner_ok, expired):
    client, service, clock, user = _build_dashboard_client(tmp_path)
    try:
        clock["now"] = NOW
        identifier = job(service, job_id="sales", owner=user if owner_ok else "other", period=None, expired=expired)
        with service._connect() as conn:
            conn.execute("UPDATE conversion_jobs SET result_payload=?", (json.dumps({"analysis": {
                "bank_code": "001", "pdf_processing_metrics": {"export_recommendation": "review_recommended",
                "export_recommendation_reason": "private message"}}}),))
            conn.commit()
        record(service, identifier, user, model="Vendas", document_type="acquirer_sales_report", status="Sucesso",
               transactions_count=2, error_code=None, error_stage=None, canonical_warning_transactions_count=1)
        client.post("/admin/auth/login", json={"email": "admin@example.com", "password": "admin-pass"})
        sales = rows(client.get(URL))[identifier]
        assert sales["tipo_documento"] == "acquirer_sales_report"
        assert sales["recomendacao_revisao"] == ("review_recommended" if owner_ok and not expired else "")
        assert sales["codigo_bancario"] == ("001" if owner_ok and not expired else "")
    finally:
        app.dependency_overrides.clear()
        service.close()
