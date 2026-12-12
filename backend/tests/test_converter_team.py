from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event, current_thread
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from test_canonical_movements_postgres import DSN
from test_canonical_movements_postgres import database as pg_database

from app.adapters.conversion.access import PostgresConversionAccessService
from app.application import converter_team as team
from app.application.errors import QuotaExceededError

pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable local PostgreSQL")


@pytest.fixture
def setup_team(tmp_path, monkeypatch):
    monkeypatch.setenv("CONVERTER_TEAM_ENABLED", "true")
    for repo, _, _, schema, *_ in pg_database.__wrapped__(tmp_path):
        access, owner = repo.test_access, repo.test_user
        with access.db.connect() as conn:
            team.create_plan(conn, version=1, price_cents=5990, pages=800, seats=2)
        access.activate_user_plan(user_id=owner.user_id, plan_code="equipe")
        member = access.register_user(name="Pessoa", email="member@example.test", password="test-password")
        worker = PostgresConversionAccessService(database_url=DSN, database_schema=schema)
        try:
            yield access, owner, member, worker
        finally:
            worker.close()


def test_shared_allowance_and_revocation(setup_team):
    access, owner, member, worker = setup_team
    invite, code = team.invite(access, owner, member.email)
    with pytest.raises(team.TeamError):
        team.invite(access, owner, "another@example.test")
    with pytest.raises(team.TeamError):
        team.accept(access, owner, invite, code)
    with pytest.raises(team.TeamError):
        team.accept(access, member, invite, "invalid")
    team.accept(access, member, invite, code)
    with pytest.raises(team.TeamError):
        team.invite(access, member, "another@example.test")
    team.manage_seat(access, owner, invite, cap=3)
    who = access.resolve_identity(None, member.token)
    assert who.identity_id == member.user_id
    assert not who.batch_conversion_enabled
    assert worker.consume_quota(who, consumed_units=2, idempotency_key="upload-1") == 1
    assert access.consume_quota(who, consumed_units=2, idempotency_key="upload-1") == 1
    access.activate_user_plan(user_id=owner.user_id, plan_code="equipe")
    assert access.get_remaining_quota(who) == 1
    with pytest.raises(QuotaExceededError):
        access.consume_quota(who, consumed_units=2, idempotency_key="upload-2")
    assert team.overview(access, owner)["used"] == 2
    assert team.overview(access, member)["remaining"] == 1
    team.manage_seat(access, owner, invite, remove=True)
    with pytest.raises(QuotaExceededError):
        worker.consume_quota(who, consumed_units=1, idempotency_key="queued")
    assert team.overview(access, owner)["used"] == 2
    assert access.resolve_identity(None, member.token).plan_code is None


def test_last_page_and_monthly_cycle(setup_team):
    access, owner, member, worker = setup_team
    team.accept(access, member, *team.invite(access, owner, member.email))
    identities = [access.resolve_identity(None, actor.token) for actor in (owner, member)]
    access.consume_quota(identities[0], consumed_units=799, idempotency_key="prior")

    def spend(pair):
        writer, identity = pair
        try:
            writer.consume_quota(identity, consumed_units=1, idempotency_key=identity.identity_id)
            return True
        except QuotaExceededError:
            return False

    with ThreadPoolExecutor(2) as executor:
        assert sorted(executor.map(spend, zip((worker, access), identities))) == [False, True]
    assert team.overview(access, owner)["used"] == 800
    future = access.now_provider() + timedelta(days=35)
    access.now_provider = lambda: future
    assert team.overview(access, owner)["remaining"] == 800


def test_reopening_invitation_during_worker_debit_does_not_deadlock(setup_team, monkeypatch):
    access, owner, member, worker = setup_team
    seat, ticket = team.invite(access, owner, member.email)
    team.accept(access, member, seat, ticket)
    identity = access.resolve_identity(None, member.token)
    subscription_locked, acceptance_waiting = Event(), Event()
    original_lock = team._lock_subscription

    def interleave(conn, sub):
        if current_thread().name.startswith("debit"):
            original_lock(conn, sub)
            subscription_locked.set()
            assert acceptance_waiting.wait(10)
        else:
            # accept() has already locked the user when it reaches this point.
            acceptance_waiting.set()
            original_lock(conn, sub)

    monkeypatch.setattr(team, "_lock_subscription", interleave)
    with ThreadPoolExecutor(1, thread_name_prefix="debit") as debits, ThreadPoolExecutor(1) as accepts:
        debit = debits.submit(worker.consume_quota, identity, consumed_units=7, idempotency_key="concurrent")
        assert subscription_locked.wait(10)
        acceptance = accepts.submit(team.accept, access, member, seat, ticket)
        assert debit.result(timeout=15) == 793
        assert acceptance.result(timeout=15) is None
    assert team.overview(access, owner)["used"] == 7
    assert team.overview(access, member)["remaining"] == 793


def test_concurrent_acceptances_cannot_join_two_teams(setup_team):
    access, owner, member, _ = setup_team
    other = access.register_user(name="Other", email="other@example.test", password="test-password")
    access.activate_user_plan(user_id=other.user_id, plan_code="equipe")
    invitations = [team.invite(access, person, member.email) for person in (owner, other)]

    def accept(invitation):
        try:
            team.accept(access, member, *invitation)
            return True
        except team.TeamError:
            return False

    with ThreadPoolExecutor(2) as executor:
        assert sorted(executor.map(accept, invitations)) == [False, True]
    with access._connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM converter_team_seats WHERE user_id=%s",
                            (member.user_id,)).fetchone()["n"] == 1


def test_member_limit_tracks_saved_cap_and_remaining_shared_balance(setup_team):
    access, owner, member, _ = setup_team
    seat, ticket = team.invite(access, owner, member.email)
    team.accept(access, member, seat, ticket)

    def balance(user):
        identity = access.resolve_identity(None, user.token)
        return identity.quota_limit, access.get_remaining_quota(identity)

    member_identity = access.resolve_identity(None, member.token)
    access.consume_quota(member_identity, consumed_units=6, idempotency_key="before-cap")
    team.manage_seat(access, owner, seat, cap=250)
    assert balance(member) == (250, 244)
    assert balance(owner) == (800, 794)
    owner_identity = access.resolve_identity(None, owner.token)
    access.consume_quota(owner_identity, consumed_units=750, idempotency_key="owner")
    assert balance(member) == (250, 44)
    team.manage_seat(access, owner, seat, cap=0)
    assert balance(member) == (0, 0)
    team.manage_seat(access, owner, seat, cap=None)
    assert balance(member) == (800, 44)


def test_owner_history_only_lists_conversions_charged_to_this_team(setup_team):
    access, owner, member, worker = setup_team
    seat, ticket = team.invite(access, owner, member.email)
    team.accept(access, member, seat, ticket)
    who = access.resolve_identity(None, member.token)
    access.consume_quota(who, consumed_units=6, idempotency_key="document-job")
    fields = dict(user_id=member.user_id, model="csv", conversion_type="csv-conversion", status="Sucesso",
                  transactions_count=1)
    access.record_user_conversion(**fields, processing_id="private", filename="individual.csv")
    worker.record_user_conversion(**fields, processing_id="shared", filename="extrato.csv",
                                  team_charge=(who.team_subscription_id, "document-job"))
    data = team.overview(access, owner)
    assert data["used"] == 6 and data["remaining"] == 794
    assert [(r["filename"], r["email"], r["pages"]) for r in data["conversions"]] == [
        ("extrato.csv", member.email, 6)]
    assert "conversions" not in team.overview(access, member)
    other = access.register_user(name="Outra titular", email="other-owner@example.test", password="test-password")
    access.activate_user_plan(user_id=other.user_id, plan_code="equipe")
    assert team.overview(access, other)["conversions"] == []
    team.manage_seat(access, owner, seat, remove=True)
    assert team.overview(access, owner)["conversions"] == data["conversions"]


def test_invitation_expires_and_other_office_cannot_manage_seat(setup_team):
    access, owner, member, _ = setup_team
    other = access.register_user(name="Outro", email="other@example.test", password="test-password")
    access.activate_user_plan(user_id=other.user_id, plan_code="equipe")
    seat, code = team.invite(access, owner, member.email)
    with pytest.raises(team.TeamError):
        team.manage_seat(access, other, seat, remove=True)
    future = access.now_provider() + timedelta(days=4)
    access.now_provider = lambda: future
    with pytest.raises(team.TeamError):
        team.accept(access, member, seat, code)
    assert team.overview(access, owner)["occupied"] == 1
    assert team.overview(access, member)["invitations"] == []
    team.accept(access, member, *team.invite(access, owner, member.email))
    assert team.overview(access, member)["remaining"] == 800


def test_team_api_binds_invite_to_recipient_and_limits_visibility(setup_team, monkeypatch):
    from fastapi.testclient import TestClient

    from app.dependencies import get_access_control_service, get_contact_service
    from app.main import app

    access, owner, member, _ = setup_team
    messages = []

    class Mailbox:
        async def send_text_email(self, **message):
            messages.append(message)
            return SimpleNamespace(delivery_mode="sent")

    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: access)
    monkeypatch.setitem(app.dependency_overrides, get_contact_service, Mailbox)
    client = TestClient(app)
    owner_headers = {"Authorization": f"Bearer {owner.token}", "X-OFX-Equipe": "web"}
    member_headers = {"Authorization": f"Bearer {member.token}", "X-OFX-Equipe": "web"}
    assert client.get("/client/team").status_code == 401
    new = client.post("/client/team/invitations", headers=owner_headers, json={"email": member.email})
    assert new.status_code == 201 and set(new.json()) == {"id"}
    assert messages[0]["to_email"] == member.email
    seat = new.json()["id"]
    assert "código" not in messages[0]["text"].lower()
    link = next(line for line in messages[0]["text"].splitlines() if line.startswith("https://"))
    parsed = urlsplit(link)
    assert parsed.path == "/login.html" and not parsed.query
    prefix, code = parsed.fragment.split(".")
    assert prefix == f"equipe={seat}" and code not in str(new.json())
    url = f"/client/team/invitations/{seat}/accept"
    assert client.post(url, headers=owner_headers, json={"ticket": code}).status_code == 403
    assert client.post(url, headers=member_headers, json={}).status_code == 403
    assert client.post(url, headers=member_headers, json={"ticket": code}).status_code == 200
    assert client.post(url, headers=member_headers, json={"ticket": code}).status_code == 200
    assert client.delete(f"/client/team/seats/{seat}", headers=member_headers).status_code == 403
    assert client.get("/auth/me", headers=member_headers).json()["plan_code"] == "equipe"
    data = client.get("/client/team", headers=member_headers).json()
    assert data["role"] == "member" and "people" not in data
    assert client.delete(f"/client/team/seats/{seat}", headers=owner_headers).status_code == 200
    assert client.post(url, headers=member_headers, json={"ticket": code}).status_code == 410
    assert client.get("/auth/me", headers=member_headers).json()["plan_code"] is None


def test_local_recipient_can_enter_without_email_delivery(setup_team, monkeypatch):
    from fastapi.testclient import TestClient

    from app.dependencies import get_access_control_service
    from app.main import app

    access, owner, member, _ = setup_team
    monkeypatch.setenv("CONVERTER_TEAM_LOCAL_PREVIEW", "true")
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: access)
    client = TestClient(app, client=("127.0.0.1", 50000))
    headers = {"Authorization": f"Bearer {member.token}", "X-OFX-Equipe": "web"}
    seat, _ = team.invite(access, owner, member.email)
    url = f"/client/team/invitations/{seat}/accept"
    assert TestClient(app).post(url, headers=headers, json={}).status_code == 403
    with monkeypatch.context() as production:
        production.setenv("APP_ENV", "production")
        assert client.post(url, headers=headers, json={}).status_code == 403
    data = client.get("/client/team", headers=headers).json()
    assert data["local_preview"] and [item["id"] for item in data["invitations"]] == [seat]
    assert client.post(url, headers=headers, json={}).status_code == 200
    assert client.get("/auth/me", headers=headers).json()["plan_code"] == "equipe"


def test_invitation_cookie_is_temporary_private_and_still_requires_recipient(setup_team, monkeypatch):
    from fastapi.testclient import TestClient

    from app.dependencies import get_access_control_service
    from app.main import app
    from app.routers.converter_team import INVITATION_COOKIE

    access, owner, member, _ = setup_team
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: access)
    monkeypatch.setenv("APP_ENV", "production")
    client = TestClient(app, base_url="https://testserver")
    seat, ticket = team.invite(access, owner, member.email)
    path = "/client/team/invitation-context"
    payload = {"invitation": f"{seat}.{ticket}"}
    guard = {"X-OFX-Equipe": "web"}
    assert client.post(path, json=payload).status_code == 403
    assert client.post(path, json={"invitation": "invalid"}, headers=guard).status_code == 400
    saved = client.post(path, json=payload, headers=guard)
    assert saved.status_code == 204 and not saved.content
    cookie = saved.headers["set-cookie"]
    for attribute in ("HttpOnly", "Secure", "SameSite=strict", "Path=/client/team", "Max-Age=259200"):
        assert attribute in cookie
    assert saved.headers["cache-control"] == "no-store"
    assert client.post(path + "/accept", headers=guard).status_code == 401
    owner_headers = {**guard, "Authorization": f"Bearer {owner.token}"}
    member_headers = {**guard, "Authorization": f"Bearer {member.token}"}
    assert client.post(path + "/accept", headers=owner_headers).status_code == 403
    assert INVITATION_COOKIE in client.cookies
    data = client.get("/client/team", headers=member_headers).json()
    assert data["invitation_pending"] and ticket not in str(data)
    accepted = client.post(path + "/accept", headers=member_headers)
    assert accepted.status_code == 200 and accepted.json()["accepted"]
    assert INVITATION_COOKIE not in client.cookies
    assert team.overview(access, member)["role"] == "member"
    assert client.post(path + "/accept", headers=member_headers).json() == {"accepted": False}


def test_cancelled_invitation_cookie_is_discarded_and_pilot_is_required(setup_team, monkeypatch):
    from fastapi.testclient import TestClient

    from app.dependencies import get_access_control_service
    from app.main import app
    from app.routers.converter_team import INVITATION_COOKIE

    access, owner, member, _ = setup_team
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: access)
    client = TestClient(app, base_url="https://testserver")
    seat, ticket = team.invite(access, owner, member.email)
    path = "/client/team/invitation-context"
    payload = {"invitation": f"{seat}.{ticket}"}
    headers = {"X-OFX-Equipe": "web", "Authorization": f"Bearer {member.token}"}
    assert client.post(path, json=payload, headers=headers).status_code == 204
    team.manage_seat(access, owner, seat, remove=True)
    assert client.post(path + "/accept", headers=headers).status_code == 410
    assert INVITATION_COOKIE not in client.cookies
    monkeypatch.setenv("CONVERTER_TEAM_ENABLED", "false")
    assert client.post(path, json=payload, headers=headers).status_code == 404
    assert INVITATION_COOKIE not in client.cookies


def test_invitation_survives_signup_and_email_confirmation_in_another_tab(setup_team, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    from app.dependencies import get_access_control_service, get_contact_service
    from app.main import app
    from tests.http_runtime import serve_http
    from tests.test_email_verification_api import _FakeEmailService

    access, owner, _, _ = setup_team
    access.email_verification_required = True
    email, password = "new-member@example.test", "strong-password"
    seat, ticket = team.invite(access, owner, email)
    mailbox = _FakeEmailService()
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: access)
    monkeypatch.setitem(app.dependency_overrides, get_contact_service, lambda: mailbox)
    monkeypatch.setenv("CONVERTER_TEAM_LOCAL_PREVIEW", "false")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    with serve_http(app) as api, sync_playwright() as playwright:
        # A .localhost hostname keeps the frontend/API on the same ephemeral port.
        base = api.replace("127.0.0.1", "team.localhost")
        monkeypatch.setenv("AUTH_EMAIL_VERIFICATION_FRONTEND_URL", base + "/verificar-email.html")
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context()
        context.route("https://**", lambda route: route.abort())
        first = context.new_page()
        first.goto(f"{base}/login.html#equipe={seat}.{ticket}")
        expect(first).to_have_url(base + "/login.html?next=%2Fclient-area.html%23team-section")
        cookie = next(item for item in context.cookies() if item["name"] == "ofx_team_invitation")
        assert cookie["httpOnly"] and cookie["sameSite"] == "Strict"
        assert cookie["path"] == "/client/team"
        assert ticket not in first.evaluate("document.cookie")
        first.locator("#signup-link").click()
        first.locator("#name").fill("Pessoa convidada")
        first.locator("#email").fill(email)
        first.locator("#password").fill(password)
        first.locator("#accepted-terms").check()
        first.locator("#signup-form button[type=submit]").click()
        expect(first).to_have_url(base + "/verificar-email.html?pending=1")
        assert len(mailbox.messages) == 1
        blocked = first.evaluate("""async payload => {
            const response = await fetch('/auth/session/login', {method: 'POST',
                headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
            return {status: response.status, body: await response.json()};
        }""", {"email": email, "password": password})
        assert blocked["status"] == 403
        assert blocked["body"]["detail"]["code"] == "email_verification_required"
        confirmation = mailbox.messages[0]["text"].split("Confirme seu e-mail: ", 1)[1].splitlines()[0]
        second = context.new_page()
        second.goto(confirmation)
        expect(second.locator("#status-msg")).to_contain_text("E-mail confirmado com sucesso")
        assert second.evaluate("sessionStorage.getItem('ofx_team_invitation')") is None
        second.locator("#login-link").click()
        second.locator("#email").fill(email)
        second.locator("#password").fill(password)
        second.locator("#login-form button[type=submit]").click()
        expect(second.locator("#team-summary")).to_contain_text("Disponíveis para você: 800 páginas")
        data = second.evaluate("async () => (await fetch('/client/team')).json()")
        assert data["role"] == "member" and not data.get("local_preview")
        assert second.evaluate("localStorage.getItem('ofx_team_invitation')") is None
        assert not any(item["name"] == "ofx_team_invitation" for item in context.cookies())
        assert team.overview(access, owner)["occupied"] == 2
        browser.close()


def test_downgrade_preserves_team_contract_and_usage(setup_team, monkeypatch):
    from pathlib import Path

    from sqlalchemy.exc import DBAPIError

    from alembic import command
    from alembic.config import Config

    access, owner, _, _ = setup_team
    who = access.resolve_identity(None, owner.token)
    access.consume_quota(who, consumed_units=7, idempotency_key="recorded")
    monkeypatch.setenv("DATABASE_URL", DSN)
    monkeypatch.setenv("DATABASE_SCHEMA", access.database_schema)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.downgrade(config, "20261211_01")
    command.upgrade(config, "head")
    with pytest.raises(DBAPIError, match="Keep the team schema"):
        command.downgrade(config, "20261128_01")
    assert team.overview(access, owner)["remaining"] == 793
    access.record_user_conversion(user_id=owner.user_id, processing_id="kept", filename="kept.csv",
                                  model="csv", conversion_type="csv-conversion", status="Sucesso",
                                  transactions_count=1, team_charge=(who.team_subscription_id, "recorded"))
    with pytest.raises(DBAPIError, match="history links"):
        command.downgrade(config, "20261211_01")
    assert team.overview(access, owner)["conversions"][0]["filename"] == "kept.csv"
