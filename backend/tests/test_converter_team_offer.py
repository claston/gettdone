from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from test_canonical_movements_postgres import DSN
from test_canonical_movements_postgres import database as pg_database
from test_converter_team import setup_team as legacy_setup_team

from app.application import converter_team as team
from app.application.errors import QuotaExceededError
from scripts.configure_converter_team_plan import configure

pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable local PostgreSQL")


@pytest.fixture
def setup_team(tmp_path):
    yield from legacy_setup_team.__wrapped__(tmp_path)


def test_inspection_is_read_only_and_concurrent_initial_publication_is_idempotent(tmp_path):
    for repo, *_ in pg_database.__wrapped__(tmp_path):
        access = repo.test_access
        with access.db.connect() as conn:
            before = conn.execute("SELECT * FROM plan_versions ORDER BY id").fetchall()
            assert configure(conn)["before"] == []
            assert conn.execute("SELECT * FROM plan_versions ORDER BY id").fetchall() == before

        def publish(_):
            with access.db.connect() as conn:
                return configure(conn, apply=True)["published"]

        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(publish, range(2)))
        assert results[0] == results[1]
        assert results[0]["version"] == 1
        with access.db.connect() as conn:
            assert conn.execute("SELECT count(*) AS n FROM plan_versions WHERE code='equipe'").fetchone()["n"] == 1
            assert conn.execute("SELECT * FROM plan_versions WHERE code <> 'equipe' ORDER BY id").fetchall() == before


@pytest.mark.parametrize("obsolete_flag", [None, "false"])
def test_team_access_and_checkout_do_not_require_a_feature_toggle(setup_team, monkeypatch, obsolete_flag):
    access, owner, member, worker = setup_team
    if obsolete_flag is None:
        monkeypatch.delenv("CONVERTER_TEAM_ENABLED", raising=False)
    else:
        monkeypatch.setenv("CONVERTER_TEAM_ENABLED", obsolete_flag)
    assert access.resolve_identity(None, owner.token).plan_code == "equipe"
    with access.db.connect() as conn:
        offer = team.publish_offer(conn)
    assert offer["price_cents"] == 5990 and offer["quota_limit"] == 1000 and offer["team_seats"] == 5
    order = access.create_checkout_intent(user_id=member.user_id, plan_code="equipe",
        customer_name=member.name, customer_email=member.email, customer_whatsapp="11999999999")
    assert order["price_cents"] == 5990 and order["billing_period"] == "monthly"
    access.activate_user_plan(user_id=member.user_id, plan_code="equipe")
    identity = access.resolve_identity(None, member.token)
    assert identity.quota_limit == 1000
    assert worker.consume_quota(identity, consumed_units=1, idempotency_key="without-toggle") == 999


def test_publishing_offer_is_idempotent_and_preserves_existing_contracts(setup_team):
    access, owner, _, _ = setup_team
    identity = access.resolve_identity(None, owner.token)
    access.consume_quota(identity, consumed_units=7, idempotency_key="existing-contract")
    with access.db.connect() as conn:
        before = conn.execute("SELECT * FROM plan_versions WHERE code='equipe'").fetchone()
        first = team.publish_offer(conn)
        again = team.publish_offer(conn)
        legacy = conn.execute("SELECT * FROM plan_versions WHERE id=%s", (before["id"],)).fetchone()
        public = conn.execute("SELECT id FROM plan_versions WHERE code='equipe' AND is_public").fetchall()
    assert first == again and first["version"] == before["version"] + 1
    assert legacy == before
    assert public == [{"id": first["id"]}]
    assert team.overview(access, owner)["remaining"] == 793
    assert team.overview(access, owner)["seats"] == 2
    access.activate_user_plan(user_id=owner.user_id, plan_code="equipe")
    assert access.resolve_identity(None, owner.token).team_subscription_id == identity.team_subscription_id
    # The offer remains available during promotional catalogs as well.
    access.now_provider = lambda: datetime(2026, 11, 25, tzinfo=timezone.utc)
    assert next(p for p in access.list_public_plans() if p["code"] == "equipe")["id"] == first["id"]


def test_five_people_share_one_thousand_pages_and_sixth_person_is_rejected(setup_team):
    access, _, owner, worker = setup_team
    with access.db.connect() as conn:
        team.publish_offer(conn)
    access.activate_user_plan(user_id=owner.user_id, plan_code="equipe")
    people = [owner]
    for index in range(4):
        person = access.register_user(name=f"Member {index}", email=f"person{index}@example.test", password="test-password")
        team.accept(access, person, *team.invite(access, owner, person.email))
        people.append(person)
    overview = team.overview(access, owner)
    assert overview["seats"] == overview["occupied"] == 5
    assert overview["remaining"] == overview["limit"] == 1000
    with pytest.raises(team.TeamError, match="Todas as vagas"):
        team.invite(access, owner, "sixth@example.test")
    for index, person in enumerate(people):
        identity = access.resolve_identity(None, person.token)
        writer = worker if index == 1 else access
        assert writer.consume_quota(identity, consumed_units=200, idempotency_key=f"shared-{index}") == 1000 - 200 * (index + 1)
    assert team.overview(access, owner)["used"] == 1000
    for person in people:
        with pytest.raises(QuotaExceededError):
            access.consume_quota(access.resolve_identity(None, person.token), idempotency_key="over-budget")
