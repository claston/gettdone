from datetime import datetime, timezone
from uuid import uuid4

import pytest

from tests.test_marketing_campaign_api import campaign, prepare  # noqa: F401
from tests.test_marketing_email_api import login, marketing, unsubscribe_path  # noqa: F401

BASE = "/admin/marketing/campaigns/black-friday-last-day"
TEMPLATE = "black-friday-last-day-2026"


@pytest.fixture
def black_campaign(request, monkeypatch):
    result = request.getfixturevalue("campaign")
    result[1].now_provider = lambda: datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    monkeypatch.setenv("BLACK_FRIDAY_2026_ENABLED", "true")
    return result


def test_black_campaign_is_independent_and_sends_entire_eligible_list_once(black_campaign):
    client, access, user, mailer = black_campaign
    assert client.get(BASE).status_code == 401
    assert client.post(BASE + "/prepare", json={"expected_eligible": 1}).status_code == 401
    assert client.post(BASE + "/send-next", json={"confirmed": True}).status_code == 401
    access.register_user(name="Outra", email="other@example.com", password="strong-pass",
                         product_updates_opt_in=True, product_updates_consent_version=2,
                         product_updates_opted_in_at="2026-11-29T10:00:00+00:00")
    login(client)
    assert prepare(client, 2).status_code == 200  # Existing guide keeps its own history.
    preview = client.get(BASE)
    assert preview.status_code == 200
    assert preview.headers["cache-control"] == "no-store"
    assert preview.json()["send_allowed"] is True
    assert preview.json()["prepared"] is False
    assert client.post(BASE + "/prepare", json={"expected_eligible": 1}).status_code == 409
    assert client.post(BASE + "/prepare", json={"expected_eligible": 2}).json()["total"] == 2
    assert not mailer.messages
    assert client.post(BASE + "/send-next", json={"confirmed": False}).status_code == 400
    for _ in range(3):
        assert client.post(BASE + "/send-next", json={"confirmed": True}).status_code == 200
    assert {message["to_email"] for message in mailer.messages} == {user.email, "other@example.com"}
    assert len(mailer.messages) == 2
    message = mailer.messages[-1]
    assert message["subject"] == "Amanhã é o último dia da Black Friday OFX Simples"
    assert message["idempotency_key"].startswith(f"marketing-campaign/{TEMPLATE}/")
    for body in (message["text"], message["html"]):
        assert "30/11/2026" in body and "23h59" in body and "Brasília" in body
        assert all(price in body for price in ("19,90", "29,90", "59,90"))
        assert "pagamento único" in body and "sem renovação automática" in body
        assert "https://www.ofxsimples.com.br/planos.html" in body
        assert "{{" not in body
    assert client.get("/admin/marketing/statement-guide").json()["pending"] == 2
    path = unsubscribe_path(mailer)
    assert client.get(path).status_code == 200
    assert client.get(BASE).json()["eligible"] == 2
    assert client.post(path).status_code == 200
    assert client.get(BASE).json()["eligible"] == 1
    assert client.post(BASE + "/prepare", json={"expected_eligible": 1}).json()["sent"] == 2


@pytest.mark.parametrize("instant,allowed", [
    ("2026-11-29T02:59:59+00:00", False),
    ("2026-11-29T03:00:00+00:00", True),
    ("2026-11-30T02:59:59+00:00", True),
    ("2026-11-30T03:00:00+00:00", False),
    ("2026-12-01T03:00:00+00:00", False),
])
def test_tomorrow_message_is_only_available_on_november_29_in_brasilia(black_campaign, instant, allowed):
    client, access, _, mailer = black_campaign
    access.now_provider = lambda: datetime.fromisoformat(instant)
    login(client)
    assert client.get(BASE).json()["send_allowed"] is allowed
    response = client.post(BASE + "/prepare", json={"expected_eligible": 1})
    assert response.status_code == (200 if allowed else 409)
    assert not mailer.messages


@pytest.mark.parametrize("disabled", [False, True])
def test_prepared_campaign_cannot_send_after_midnight_or_if_offer_disabled(black_campaign, monkeypatch, disabled):
    client, access, _, mailer = black_campaign
    login(client)
    assert client.post(BASE + "/prepare", json={"expected_eligible": 1}).status_code == 200
    if disabled:
        monkeypatch.setenv("BLACK_FRIDAY_2026_ENABLED", "false")
    else:
        access.now_provider = lambda: datetime(2026, 11, 30, 3, tzinfo=timezone.utc)
        login(client)
    summary = client.get(BASE).json()
    assert summary["send_allowed"] is False and summary["unavailable_reason"]
    assert client.post(BASE + "/send-next", json={"confirmed": True}).status_code == 409
    assert not mailer.messages


@pytest.mark.parametrize("column,value", [
    ("product_updates_opt_in", 0), ("is_active", 0), ("email_verification_status", "pending"),
    ("product_updates_consent_version", 1), ("email", "changed@example.com"),
])
def test_black_campaign_rechecks_consent_and_identity_before_each_send(black_campaign, column, value):
    client, access, user, mailer = black_campaign
    login(client)
    assert client.post(BASE + "/prepare", json={"expected_eligible": 1}).status_code == 200
    with access._connect() as conn:
        access._execute(conn, f"UPDATE users SET {column} = ? WHERE id = ?", (value, user.user_id))
        conn.commit()
    assert client.post(BASE + "/send-next", json={"confirmed": True}).json()["skipped"] == 1
    assert not mailer.messages


def test_black_test_email_uses_configured_recipient_and_never_prepares_campaign(black_campaign):
    client, access, user, mailer = black_campaign
    login(client)
    request_id = str(uuid4())
    response = client.post("/admin/marketing/test-email", json={"request_id": request_id, "template_id": TEMPLATE})
    assert response.status_code == 200, response.text
    assert mailer.messages[0]["subject"].startswith("[TESTE] Amanhã")
    assert mailer.messages[0]["to_email"] == user.email
    assert mailer.messages[0]["idempotency_key"] == f"marketing-test/{TEMPLATE}/{request_id}"
    assert client.get(BASE).json()["prepared"] is False
    with access._connect() as conn:
        access._execute(conn, "UPDATE users SET product_updates_consent_version = 1 WHERE id = ?", (user.user_id,))
        conn.commit()
    assert client.post("/admin/marketing/test-email", json={"request_id": str(uuid4()), "template_id": TEMPLATE}).status_code == 409


def test_unknown_campaign_cannot_prepare_or_send(black_campaign):
    client, _, _, mailer = black_campaign
    login(client)
    assert client.get("/admin/marketing/campaigns/unknown").status_code == 404
    assert client.post("/admin/marketing/campaigns/unknown/prepare", json={"expected_eligible": 1}).status_code == 404
    assert not mailer.messages
