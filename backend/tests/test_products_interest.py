"""Products interest distinguishes visits, visitors and outbound intent."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from app.application.access_control import AccessControlService
from app.application.admin_overview import AdminOverviewService
from app.dependencies import get_access_control_service
from app.main import app
from tests.admin_setup import register_admin
from tests.ocr_conversion_http_helpers import public_client

NOW = datetime(2026, 12, 13, 15, tzinfo=timezone.utc)


def test_interest_counts_distinct_visitors_filters_and_excludes_admin(tmp_path):
    clock = {"now": NOW}
    service = AccessControlService(state_file=tmp_path / "access.json", token_secret="test",
                                   now_provider=lambda: clock["now"])
    try:
        owner = service.register_user(name="Visitor", email="visitor@example.test", password="test-password-strong")
        admin = register_admin(service, name="Admin", email="admin@example.test", password="test-password-strong")
        identities = [service.resolve_identity(anonymous_fingerprint=None, user_token=user.token) for user in (owner, admin)]
        anonymous = service.resolve_identity(anonymous_fingerprint="products-browser", user_token=None)

        def event(identity, name, anchor=""):
            service.record_product_event(identity=identity, event_type=name, page_path="/produtos.html" + anchor)

        for _ in range(3):
            event(identities[0], "products_page_view")
        event(anonymous, "products_page_view")
        event(identities[1], "products_page_view")
        event(identities[1], "products_whatsapp_click", "#documentos")
        event(identities[0], "products_whatsapp_click", "#documentos")
        event(identities[0], "products_whatsapp_click", "#documentos")
        event(identities[0], "products_whatsapp_click", "#financeiro")
        clock["now"] = NOW - timedelta(days=40)
        event(anonymous, "products_whatsapp_click", "#contabil")
        clock["now"] = NOW
        report = AdminOverviewService(service).get_overview(days=30)["products_interest"]
        assert (report["views_count"], report["visitors_count"]) == (4, 2)
        assert (report["whatsapp_clicks_count"], report["interested_visitors_count"], report["interest_rate"]) == (3, 1, 50)
        products = {row["product"]: row for row in report["products"]}
        assert (products["documentos"]["clicks_count"], products["documentos"]["visitors_count"]) == (2, 1)
        assert products["contabil"]["clicks_count"] == 0
        filtered = AdminOverviewService(service).get_overview(identity_type="anonymous")["products_interest"]
        assert (filtered["views_count"], filtered["visitors_count"], filtered["interest_rate"]) == (1, 1, 0)
    finally:
        service.close()


def test_products_events_and_admin_metrics_over_real_http(tmp_path):
    with public_client(tmp_path) as client:
        assert client.post("/auth/anonymous-session", json={}).status_code == 200
        visit = {"event_type": "products_page_view", "page_path": "/produtos.html"}
        # Optional measurement is ignored without analytics consent.
        assert client.post("/telemetry/events", json=visit).status_code == 202
        client.cookies.set("ofx_privacy_preferences_v1", quote(json.dumps({"analytics": True})))
        for _ in range(2):
            assert client.post("/telemetry/events", json=visit).status_code == 202
        assert client.post("/telemetry/events", json={
            "event_type": "products_whatsapp_click", "page_path": "/produtos.html#contabil",
        }).status_code == 202
        assert client.post("/telemetry/events", json={**visit, "page_path": "/produtos.html?email=private"}).status_code == 400
        assert client.get("/admin/dashboard/overview").status_code == 401
        service = app.dependency_overrides[get_access_control_service]()
        register_admin(service, name="Admin", email="products-admin@example.test", password="test-password-strong")
        assert client.post("/admin/auth/login", json={"email": "products-admin@example.test",
                                                      "password": "test-password-strong"}).status_code == 200
        response = client.get("/admin/dashboard/overview?days=1")
        assert response.status_code == 200
        report = response.json()["products_interest"]
        assert (report["views_count"], report["visitors_count"], report["interested_visitors_count"]) == (2, 1, 1)
        # Existing conversion and report contracts still work with the expanded telemetry API.
        raw = b"date,description,amount\n2026-12-13,SYNTHETIC CREDIT,40.00\n"
        response = client.post("/convert", files={"file": ("synthetic.csv", raw, "text/csv")})
        assert response.status_code == 200, response.text
        identifier = response.json()["analysis"]["analysis_id"]
        assert client.get(f"/report/{identifier}").status_code == 200
        assert client.get("/report/nonexistent").status_code == 404
        assert client.post("/analyze").status_code == 405
