from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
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
