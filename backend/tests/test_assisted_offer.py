"""Fictional credits, independent PostgreSQL transactions and a controlled UTC clock."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from test_canonical_movements_postgres import DSN
from test_canonical_movements_postgres import database as pg_database

from app.application import assisted_offer as sale
from app.application import converter_team as team
from app.application import prepaid_delivery as delivery
from app.application.errors import QuotaExceededError
from app.application.prepaid import html_identity

pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable local PostgreSQL")


def account(access, name):
    user = access.register_user(name="Teste", email=f"{name}@example.test", password="test-password")
    with access.db.connect() as conn:
        conn.execute("UPDATE users SET email_verification_status='verified' WHERE id=%s", (user.user_id,))
    return user


def fund(a):
    # Arbitrary test units, no production values or automatic enrollment.
    with a.db.connect() as conn:
        conn.execute("""INSERT INTO assisted_budget(holder_limit,total_limit,attempt_cost,page_cost,ocr_cost,
            loss_limit,projected_loss,stop_operations,stop_sales)
            VALUES (100000,2000000,3,2,5,100,0,false,false)""")


def prior_usage(a, who, count, key):
    # Existing rows before the additive migration count against the same grant.
    with a.db.connect() as conn:
        conn.execute("INSERT INTO assisted_debits VALUES (%s,%s,%s,%s)",
                     (who.prepaid_subscription_id, key, count, a.now_provider()))


def complete(a, who, key):
    from hashlib import sha256

    digest = sha256(key.encode()).hexdigest()
    ticket = delivery.prepare(a, who, key, digest)
    delivery.allocate(a, who, ticket, 1, digest)
    delivery.start(a, who, ticket.job_id, 1, digest)
    delivery.processed(a, who, ticket.job_id, 1, "an_paid_" + key)
    remaining = a.consume_quota(who, idempotency_key=ticket.job_id)
    delivery.deliver(a, who, ticket.job_id, "an_paid_" + key)
    return remaining


@pytest.fixture
def setup(tmp_path, monkeypatch):
    for repo, *_ in pg_database.__wrapped__(tmp_path):
        a = repo.test_access
        fund(a)
        clock = [datetime(2027, 1, 7, 17, tzinfo=timezone.utc)]
        a.now_provider = lambda: clock[0]
        admin, holder = account(a, "operator"), account(a, "holder")
        a.set_user_admin_role(user_id=admin.user_id, is_admin=True)
        monkeypatch.setenv("ASSISTED_OFFER_RECEIVER", "test-receiver")
        monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", holder.user_id)
        yield a, admin.user_id, holder, clock


def reserve(a, holder, key="reserve-1"):
    return sale.reserve(a, holder.user_id, key, sale.VERSION)["order_id"]


def act(a, admin, order, action, key=None, **data):
    return sale.transition(a, admin, order, key or uuid4().hex, action, **data)


def credit(a, admin, order, **changes):
    data = dict(reference=order, bank_id="E" + "1" * 31, amount_cents=1990, currency="BRL",
                receiver="test-receiver", settled_at=a.now_provider(), settled=True)
    return act(a, admin, order, "confirm", **{**data, **changes})


def test_prepaid_expiry_repurchase_and_free_are_independent(setup, monkeypatch):
    a, admin, holder, clock = setup
    free = a.resolve_identity(None, holder.token)
    assert a.consume_quota(free, consumed_units=7) == 3
    with pytest.raises(sale.Conflict):
        reserve(a, holder)
    monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "true")
    order = reserve(a, holder)
    assert order == reserve(a, holder)
    assert html_identity(a, free) == free
    with pytest.raises(sale.Conflict):
        act(a, admin, order, "activate")
    credit(a, admin, order)
    assert html_identity(a, free) == free
    start = clock[0]
    clock[0] += timedelta(minutes=5)
    receipt = act(a, admin, order, "activate")
    assert act(a, admin, order, "activate") == receipt
    who = html_identity(a, free)
    assert who.plan_code == sale.CODE and who.quota_limit == 1200
    assert not who.batch_conversion_enabled and who.batch_max_files == 1
    prior_usage(a, who, 1199, "one")
    with pytest.raises(QuotaExceededError):
        a.consume_quota(who, idempotency_key="unreserved")
    assert a.get_remaining_quota(who) == 1
    assert a.get_remaining_quota(free) == 3
    monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "false")
    for day in range(30):
        clock[0] = start + timedelta(days=day, hours=23, minutes=59, seconds=59)
        assert a.get_remaining_quota(html_identity(a, free)) == 1
    clock[0] = start + timedelta(days=30)
    assert html_identity(a, free) == free
    with pytest.raises(QuotaExceededError):
        a.consume_quota(who, idempotency_key="expired")
    monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "true")
    second = reserve(a, holder, "voluntary")
    with pytest.raises(sale.Conflict):
        credit(a, admin, second)
    credit(a, admin, second, bank_id="E" + "2" * 31)
    act(a, admin, second, "activate")
    assert a.get_remaining_quota(html_identity(a, free)) == 1200
    with pytest.raises(QuotaExceededError):
        a.ensure_quota_available(who)
    assert reserve(a, holder) == order



@pytest.fixture
def enabled(setup, monkeypatch):
    monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "true")
    return setup


def test_private_overview_rechecks_availability_without_reserving(setup, monkeypatch):
    a, admin, holder, clock = setup
    uid = holder.user_id
    assert sale.overview(a, uid)["quote"] is None
    monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "true")
    monkeypatch.setenv("PDF_OCR_MAX_PAGES", "3")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    view = sale.overview(a, uid)
    assert view["quote"]["version"] == sale.VERSION
    assert view["limits"]["scan"]["pages"] == 3
    assert view["limits"]["scan"]["enabled"] is False
    assert view["limits"]["text"]["pages"] == 250
    assert view["orders"] == []
    with a.db.connect() as conn:
        assert not conn.execute("SELECT * FROM assisted_provisions").fetchall()
        conn.execute("UPDATE assisted_budget SET stop_sales=true")
    assert sale.overview(a, uid)["quote"] is None
    with a.db.connect() as conn:
        conn.execute("UPDATE assisted_budget SET stop_sales=false")
    order = reserve(a, holder)
    assert sale.overview(a, uid)["quote"] is None
    credit(a, admin, order)
    clock[0] += timedelta(hours=2)
    assert sale.overview(a, uid)["has_commitment"]
    waiting = sale.overview(a, uid)["orders"][0]
    assert waiting["state"] == "paid" and waiting["available_pages"] == 0
    act(a, admin, order, "activate")
    monkeypatch.delenv("ASSISTED_OFFER_ENABLED")
    view = sale.overview(a, uid)
    assert view["orders"][0]["ends_at"] == waiting["period_end"]
    assert view["orders"][0]["available_pages"] == sale.PAGES
    assert sale.overview(a, admin)["orders"] == []
    clock[0] += timedelta(hours=sale.HOURS)
    assert sale.overview(a, uid)["orders"][0]["state"] == "expired"
    assert not sale.overview(a, uid)["has_commitment"]
    monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "true")
    assert sale.overview(a, uid)["quote"] is not None


def race(*calls):
    from threading import Barrier

    start = Barrier(len(calls))

    def invoke(call):
        start.wait(10)
        try:
            return call()
        except (ValueError, QuotaExceededError):
            return None

    with ThreadPoolExecutor(len(calls)) as executor:
        return list(executor.map(invoke, calls))


def test_tenth_slot_is_cumulative_including_refunds_and_holds(enabled, monkeypatch):
    a, admin, holder, clock = enabled
    users = [holder, *(account(a, f"holder{i}") for i in range(10))]
    monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", ",".join(u.user_id for u in users))
    ids = [reserve(a, user) for user in users[:9]]
    assert all(sale.overview(a, user.user_id)["quote"] for user in users[9:])
    result = race(*(lambda user=user: reserve(a, user) for user in users[9:]))
    assert result.count(None) == 1
    loser = users[9 + result.index(None)]
    assert sale.overview(a, loser.user_id)["availability"] == "full"
    last = next(order for order in result if order)
    now = clock[0]
    clock[0] += timedelta(hours=1)
    with pytest.raises(sale.Conflict):
        reserve(a, loser)
    assert sale.status(a, users[9 + result.index(last)].user_id, last)["state"] == "awaiting_reconciliation"
    act(a, admin, last, "release", reason="no_credit", reconciled=True)
    # Delayed credit after explicit reconciliation may only be investigated/refunded.
    assert credit(a, admin, last, settled_at=now)["state"] == "review"
    with pytest.raises(sale.Conflict):
        act(a, admin, last, "activate")
    act(a, admin, last, "refund", reason="bank_return", reconciled=True, refund_id="R" * 20)
    ids.append(reserve(a, loser))
    for i, order in enumerate(ids):
        credit(a, admin, order, bank_id=f"E{i + 20:031d}", settled_at=now if i < 9 else clock[0])
        act(a, admin, order, "activate")
    act(a, admin, ids[0], "refund", reason="bank_return", reconciled=True, refund_id="S" * 20)
    clock[0] += timedelta(days=31)
    with pytest.raises(sale.Conflict):
        reserve(a, users[9 + result.index(last)], "another")
    with a.db.connect() as conn:
        assert conn.execute("SELECT count(DISTINCT subscription_id) AS n FROM assisted_orders").fetchone()["n"] == 10


def test_concurrent_payments_retry_rollback_and_debits(enabled, monkeypatch):
    from app.adapters.conversion.access import PostgresConversionAccessService

    a, admin, holder, clock = enabled
    other = account(a, "other")
    monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", f"{holder.user_id},{other.user_id}")
    one, two = reserve(a, holder), reserve(a, other)
    issued = race(lambda: credit(a, admin, one), lambda: credit(a, admin, two))
    assert issued.count(None) == 1
    order, user, wrong = (two, other, holder) if issued[0] is None else (one, holder, other)
    free = a.resolve_identity(None, user.token)
    with monkeypatch.context() as m:
        def fail(*args):
            raise RuntimeError("interruption before commit")
        m.setattr(sale, "_event", fail)
        with pytest.raises(RuntimeError):
            act(a, admin, order, "activate", key="retry")
    assert sale.status(a, user.user_id, order)["state"] == "paid"
    assert html_identity(a, free) == free
    assert credit(a, admin, order)["state"] == "paid"
    other_order = two if order == one else one
    credit(a, admin, other_order, bank_id="E" + "8" * 31)
    with pytest.raises(sale.Conflict):
        act(a, admin, order, "refund", reason="bank_return", reconciled=True, refund_id="E" + "8" * 31)
    first, retry = race(lambda: act(a, admin, order, "activate", key="retry"),
                        lambda: act(a, admin, order, "activate"))
    assert first and first == retry
    who = html_identity(a, free)
    with pytest.raises(QuotaExceededError):
        a.get_remaining_quota(replace(who, identity_id=wrong.user_id))
    with pytest.raises(sale.Conflict):
        act(a, admin, order, "cancel", key="retry", reason="withdrawal")
    prior_usage(a, who, 1199, "prior")
    with pytest.raises(QuotaExceededError):
        a.consume_quota(who, consumed_units=1, idempotency_key="prior")
    worker = PostgresConversionAccessService(database_url=DSN, database_schema=a.database_schema,
                                             now_provider=a.now_provider)
    try:
        result = race(lambda: complete(a, who, "a"), lambda: complete(worker, who, "b"))
        assert result.count(0) == result.count(None) == 1
        # A later arrival must not spend the cost of admission once exhausted.
        with pytest.raises(QuotaExceededError):
            delivery.prepare(a, who, "late", "a" * 64)
        clock[0] += timedelta(days=30)
        with pytest.raises(QuotaExceededError):
            worker.ensure_quota_available(who)
        # The first conversion is still unpriced after 30 days. Closing the
        # previous period alone cannot release new sales.
        with pytest.raises(sale.Conflict):
            reserve(a, user, "unsettled")
        done = sale.status(a, admin, order, admin=True)["operations"]
        assert len(done) == 1 and done[0]["actual"] is None
        delivery.reconcile(a, admin, done[0]["job_id"], "settle", 5)
        renewed = race(lambda: reserve(a, user, "again"), lambda: reserve(a, user, "another"))
        assert renewed.count(None) == 1
    finally:
        worker.close()
    with a.db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM user_plan_subscriptions").fetchone()["n"] == 1
        assert conn.execute("SELECT sum(pages) AS n FROM assisted_debits").fetchone()["n"] == 1200


def test_eligibility_in_both_directions_and_version_pin(enabled, monkeypatch):
    a, admin, holder, _ = enabled
    owner = account(a, "team")
    with a.db.connect() as conn:
        team.create_plan(conn, version=1, price_cents=5990, pages=800, seats=3)
    a.activate_user_plan(user_id=owner.user_id, plan_code="equipe")
    seat = team.invite(a, owner, holder.email)
    order = reserve(a, holder)
    with pytest.raises(team.TeamError):
        team.accept(a, holder, *seat)
    with pytest.raises(ValueError):
        a.activate_user_plan(user_id=holder.user_id, plan_code="essencial")
    with a.db.connect() as conn:
        conn.execute("""INSERT INTO plan_versions
            (id,code,name,version,currency,price_cents,billing_period,quota_mode,quota_limit,
             quota_window_days,max_upload_size_bytes,max_pages_per_file,max_pages_per_file_ocr,
             batch_conversion_enabled,batch_max_files,is_public,is_active,created_at)
            VALUES ('bad','individual_prepaid','Synthetic',2,'BRL',1,'monthly','pages',8000,
                    30,10485760,100,6,true,12,true,true,now()::text)""")
    assert all(item["code"] != sale.CODE for item in a.list_public_plans())
    with pytest.raises(ValueError):
        a.activate_user_plan(user_id=holder.user_id, plan_code=sale.CODE.upper())
    with pytest.raises(ValueError):
        a.create_checkout_intent(user_id=None, plan_code=sale.CODE, customer_name="Teste",
                                 customer_email=holder.email, customer_whatsapp="12345678901")
    credit(a, admin, order)
    act(a, admin, order, "activate")
    assert sale.status(a, holder.user_id, order)["available_pages"] == 1200
    with pytest.raises(ValueError):
        a.activate_user_plan(user_id=holder.user_id, plan_code="equipe")
    act(a, admin, order, "reverse", reason="operator_error")
    team.accept(a, holder, *seat)
    for user in (holder, owner):
        monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", user.user_id)
        with pytest.raises(sale.Conflict):
            reserve(a, user, "ineligible")
    assert a.resolve_identity(None, holder.token).plan_code == "equipe"


def test_reconciliation_cancellation_refund_and_late_credit(enabled):
    a, admin, holder, clock = enabled
    free = a.resolve_identity(None, holder.token)
    order = reserve(a, holder)
    for wrong in (dict(amount_cents=1), dict(currency="USD"), dict(settled=False), dict(receiver="another"),
                  dict(reference="another"), dict(settled_at=clock[0] + timedelta(seconds=1))):
        with pytest.raises(sale.Conflict):
            credit(a, admin, order, **wrong)
    clock[0] += timedelta(hours=1)
    assert credit(a, admin, order)["state"] == "review"
    with pytest.raises(sale.Conflict):
        act(a, admin, order, "activate")
    with pytest.raises(sale.Conflict):
        reserve(a, holder, "second")
    act(a, admin, order, "refund", reason="bank_return", refund_id="E" + "9" * 31, reconciled=True)
    order = reserve(a, holder, "second")
    with pytest.raises(sale.Conflict):
        credit(a, admin, order, bank_id="E" + "9" * 31)
    credit(a, admin, order, bank_id="E" + "2" * 31)
    act(a, admin, order, "activate")
    who = html_identity(a, free)
    act(a, admin, order, "cancel", reason="withdrawal")
    assert a.get_remaining_quota(who) == 1200
    act(a, admin, order, "reverse", reason="operator_error")
    with pytest.raises(QuotaExceededError):
        a.consume_quota(who, idempotency_key="revoked")
    assert html_identity(a, free) == free
    with pytest.raises(sale.Conflict):
        act(a, admin, order, "activate")
    with pytest.raises(sale.Conflict):
        act(a, admin, order, "refund", reason="withdrawal", refund_id="R" * 12)
    for _ in range(2):
        act(a, admin, order, "refund", reason="withdrawal", refund_id="R" * 12, reconciled=True)
    with a.db.connect() as conn:
        events = conn.execute("""SELECT actor_id,action FROM assisted_events WHERE order_id=%s
                               AND action IN ('cancel','reverse','refund')""", (order,)).fetchall()
        assert len(events) == 4 and {event["actor_id"] for event in events} == {admin}



@pytest.mark.real_http
def test_private_http_and_authenticated_pdf(enabled, monkeypatch):
    from app.api.conversion.conversion_error_mapper import _build_quota_exceeded_detail
    from app.dependencies import get_access_control_service
    from app.main import app
    from tests.http_runtime import LoopbackClient, serve_http
    from tests.test_followup_conversion_recovery import btg_native

    a, admin, holder, clock = enabled
    # Match the artifact store's clock for the lifetime of this loopback delivery.
    clock[0] = datetime.now(timezone.utc)
    guest = account(a, "guest")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: a)
    holder_session = a.create_user_session(user_id=holder.user_id)
    session = {"Authorization": "Bearer " + holder_session.access_token, "X-OFX-Order": "web"}
    operator = {**session, "Authorization": "Bearer " + a.create_user_session(user_id=admin).access_token}
    path = "/client/assisted-orders"
    body = {"operation_id": "request", "accepted_version": sale.VERSION}
    with serve_http(app) as url, LoopbackClient(base_url=url, timeout=30) as c:
        assert c.post(path, json=body).status_code == 403
        assert c.post(path, headers={"X-OFX-Order": "web"}, json=body).status_code == 401
        assert sale.CODE not in c.get("/plans").text
        quote = c.get(path, headers=session).json()
        assert quote["version"] == sale.VERSION and quote["renewal"] == "manual"
        assert c.get(path, headers={"Authorization": "Bearer " + guest.token}).status_code == 409
        assert c.post(path, headers={**session, "X-OFX-Account": guest.user_id}, json=body).status_code == 403
        assert c.get(path + "/overview", headers=session).json()["orders"] == []
        reserved = c.post(path, headers=session, json=body)
        assert reserved.status_code == 200, reserved.text
        order = reserved.json()["order_id"]
        detail = f"{path}/{order}"
        manage = f"/admin/assisted-orders/{order}"
        assert c.get(detail, headers={"Authorization": "Bearer " + guest.token}).status_code == 409
        assert c.get(detail, headers=session).headers["cache-control"] == "no-store"
        wrong_code = dict(name="Teste", plan_code="unknown", accepted_terms=True, whatsapp="11999999999")
        errors = [c.post("/checkout/intents", json={**wrong_code, "email": person.email}).json()
                  for person in (guest, holder)]
        assert errors[0] == errors[1]
        activate = {"action": "activate", "operation_id": "activate"}
        assert c.post(manage, headers=session, json=activate).status_code == 403
        assert c.post(manage, headers=operator, json=activate).status_code == 409
        proof = dict(operation_id="paid", action="confirm", reference=order, bank_id="E" + "1" * 31,
                     amount_cents=1990, currency="BRL", receiver="test-receiver",
                     settled_at=clock[0].isoformat(), settled=True)
        bad = c.post(manage, headers=operator, json={**proof, "action": "wrong"})
        assert bad.status_code == 400 and proof["bank_id"] not in bad.text
        assert c.post(manage, headers=operator, json=proof).json()["state"] == "paid"
        assert c.post(manage, headers=operator, json=activate).json()["state"] == "active"
        assert c.post(manage, headers=operator, json=proof).json()["state"] == "paid"
        assert c.get(manage, headers=session).status_code == 403
        audit = c.get(manage, headers=operator)
        assert proof["bank_id"] not in audit.text and proof["receiver"] not in audit.text
        assert len(audit.json()["events"]) == 3
        assert "events" not in c.get(detail, headers=session).json()
        pdf = {"file": ("test.pdf", btg_native(), "application/pdf")}
        assert c.post("/convert", headers={**session, "X-OFX-Period": "standard"}, files=pdf).status_code == 409
        assert c.get(detail, headers=session).json()["available_pages"] == sale.PAGES
        result = c.post("/convert", headers=session, files=pdf)
        assert result.status_code == 200, result.text[:200]
        assert result.json()["quota_remaining"] == 1199
        assert c.get(detail, headers=session).json()["available_pages"] == 1199
        view = c.get(path + "/overview", headers=session)
        assert "no-store" in view.headers["cache-control"]
        assert not any(s in view.text for s in ("predicted", "exposure", "operations", "receiver", "digest"))
        item = view.json()["orders"][0]
        assert item["used_pages"] == 1 and item["id"] == order
        recovery = detail + "/results/" + item["receipts"][0]["job_id"]
        assert c.get(recovery, headers={"Authorization": "Bearer " + guest.token}).status_code == 409
        recovered = c.get(recovery, headers=session)
        assert recovered.status_code == 200, recovered.text[:100]
        assert recovered.json()["analysis"]["preview_transactions"] == result.json()["analysis"]["preview_transactions"]
        assert recovered.json()["originals"] == result.json()["analysis"]["preview_transactions"]
        assert "report_transactions" not in recovered.text
        assert c.get(detail, headers=session).json()["available_pages"] == 1199
        assert c.post("/convert", headers={**session, "X-OFX-Period": "other"}, files=pdf).status_code == 409
        for fmt in ("ofx", "csv", "xlsx"):
            download = c.get("/convert-report/" + result.json()["analysis"]["analysis_id"], headers=session, params={"format": fmt})
            assert download.status_code == 200 and download.content
        free = a.resolve_identity(None, holder_session.access_token)
        who = html_identity(a, free)
        prior_usage(a, who, 1199, "used")
        repeat = c.post("/convert", headers=session, files=pdf)
        assert repeat.status_code == 200 and repeat.json()["processing_id"] == result.json()["processing_id"]
        assert repeat.json()["quota_remaining"] == 0
        denied = c.post("/convert", headers={**session, "Idempotency-Key": "new-work"}, files=pdf)
        assert denied.status_code == 429, denied.text
        assert denied.json()["detail"]["reset_at"] is None
        assert a.get_remaining_quota(free) == free.quota_limit
        changed = c.post("/convert-edits/" + result.json()["processing_id"], headers=session, json={
            "edits": [], "bank_branch": "4812", "operation_id": "branch",
            "expected_updated_at": recovered.json()["analysis"]["updated_at"],
        })
        assert changed.status_code == 200
        assert c.get(recovery, headers=session).json()["analysis"]["bank_branch"] == "4812"
        clock[0] += timedelta(days=30)
        assert c.get(recovery, headers=session).status_code == 401
        fresh = {"Authorization": "Bearer " + a.create_user_session(user_id=holder.user_id).access_token}
        assert c.get(recovery, headers=fresh).status_code == 410
        info = _build_quota_exceeded_detail(identity=who, access_control_service=a)
        assert info["reset_at"] is None and info["quota_remaining"] is None
        assert sale.status(a, holder.user_id, order)["state"] == "expired"


def test_additive_upgrade_populated_database_and_rollback(tmp_path, monkeypatch):
    from pathlib import Path
    from urllib.parse import urlparse

    import psycopg

    from alembic import command
    from alembic.config import Config
    from app.application import AccessControlService

    assert urlparse(DSN).hostname in {"localhost", "127.0.0.1"}
    schema = "ofx69_test_" + uuid4().hex
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setenv("DATABASE_URL", DSN)
    monkeypatch.setenv("DATABASE_SCHEMA", schema)
    a = None
    try:
        command.upgrade(config, "20261213_02")
        a = AccessControlService(state_file=tmp_path / "test.json", token_secret="test",
                                 database_url=DSN, database_schema=schema)
        old = account(a, "old")
        a.activate_user_plan(user_id=old.user_id, plan_code="essencial")
        identity = a.resolve_identity(None, old.token)
        assert a.consume_quota(identity, consumed_units=42) == 108
        assert html_identity(a, identity) == identity
        command.upgrade(config, "head")
        fund(a)
        user, admin = account(a, "new"), account(a, "admin")
        a.set_user_admin_role(user_id=admin.user_id, is_admin=True)
        monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "true")
        monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", user.user_id)
        monkeypatch.setenv("ASSISTED_OFFER_RECEIVER", "test-receiver")
        order = reserve(a, user)
        credit(a, admin.user_id, order)
        act(a, admin.user_id, order, "activate")
        who = html_identity(a, a.resolve_identity(None, user.token))
        prior_usage(a, who, 2, "test")
        assert complete(a, who, "migration") == 1197
        command.downgrade(config, "20261213_02")
        assert a.consume_quota(identity, consumed_units=1) == 107
        with a.db.connect() as conn:
            assert not conn.execute("""SELECT 1 FROM user_plan_subscriptions
                WHERE user_id=%s AND status='active'""", (user.user_id,)).fetchone()
        command.upgrade(config, "head")
        assert a.get_remaining_quota(who) == 1197
        assert a.get_remaining_quota(identity) == 107
    finally:
        if a:
            a.close()
        with psycopg.connect(DSN, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')



def test_proxy_runtime_job_compatibility_and_rejection_before_publication(enabled, tmp_path, monkeypatch):
    import json

    from app.adapters.conversion.filesystem_jobs import FilesystemConversionJobRepository
    from app.adapters.conversion.postgres_batches import PostgresConversionBatchRepository
    from app.application.conversion.conversion_runtime_config import ConversionRuntimeConfig
    from app.dependencies import get_access_control_service, get_conversion_job_repository, get_conversion_runtime_config
    from app.main import app
    from app.routers.conversion_batches import get_runtime_access_control_service
    from tests.http_runtime import LoopbackClient, serve_http
    from tests.test_followup_conversion_recovery import btg_native

    a, admin, holder, _ = enabled
    order = reserve(a, holder)
    credit(a, admin, order)
    receipt = act(a, admin, order, "activate")
    session = {"Authorization": "Bearer " + holder.token}
    pg = PostgresConversionBatchRepository(database_url=DSN, database_schema=a.database_schema)
    fs = FilesystemConversionJobRepository(root_dir=tmp_path / "jobs")
    direct = ConversionRuntimeConfig.from_mapping({"CONVERSION_ARCHITECTURE_MODE": "async_aws"})
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: a)
    monkeypatch.setitem(app.dependency_overrides, get_runtime_access_control_service, lambda: a)
    monkeypatch.setitem(app.dependency_overrides, get_conversion_runtime_config, lambda: direct)
    with serve_http(app) as url, LoopbackClient(base_url=url, headers=session, timeout=30) as c:
        runtime = c.get("/api/conversion-runtime").json()
        assert not runtime["direct_batch_enabled"] and runtime["batch_max_files"] == 1
        raw = btg_native()
        files = {"file": ("test.pdf", raw, "application/pdf")}
        stale = c.post("/api/conversion-batches", headers={"Idempotency-Key": "stale"},
                       json={"files": [{"filename": "test.PDF ", "size_bytes": len(raw),
                             "content_type": "application/pdf", "sha256_hex": "1" * 64}]})
        assert stale.status_code == 409
        assert "franquia individual" in stale.json()["detail"]
        monkeypatch.setitem(app.dependency_overrides, get_conversion_job_repository, lambda: fs)
        assert c.post("/api/conversions/upload", files=files).status_code == 200
        payload = json.loads(next(fs.records_dir.glob("job_*.json")).read_text(encoding="utf8"))
        job = payload["job"]
        assert "prepaid_subscription_id" not in job["identity"]
        assert fs.get(job["job_id"]).job.identity.prepaid_subscription_id == receipt["subscription_id"]
        job["identity"]["prepaid_subscription_id"] = "stale"
        assert fs._deserialize_record(payload).job.identity.prepaid_subscription_id == receipt["subscription_id"]
        del job["prepaid_subscription_id"]
        assert fs._deserialize_record(payload).job.identity.prepaid_subscription_id is None
        monkeypatch.setitem(app.dependency_overrides, get_conversion_job_repository, lambda: pg)
        result = c.post("/convert", files=files, headers={"Idempotency-Key": "new-postgres-job"})
        assert result.status_code == 200 and result.json()["quota_remaining"] == 1198
        with a.db.connect() as conn:
            row = conn.execute("SELECT * FROM conversion_jobs WHERE prepaid_subscription_id IS NOT NULL").fetchone()
            assert "prepaid_subscription_id" not in row["identity"]
            assert pg.get(row["job_id"]).job.identity.prepaid_subscription_id == receipt["subscription_id"]
            row["identity"]["prepaid_subscription_id"] = "stale"
            assert pg._record_from_row(row).job.identity.prepaid_subscription_id == receipt["subscription_id"]
            del row["prepaid_subscription_id"]
            assert pg._record_from_row(row).job.identity.prepaid_subscription_id is None
        original = a.consume_quota
        failed_ids = []
        save = a.record_user_conversion

        def capture(**kwargs):
            failed_ids.append(kwargs["processing_id"])
            return save(**kwargs)

        def before_debit(*args, **kwargs):
            act(a, admin, order, "reverse", reason="operator_error")
            return original(*args, **kwargs)

        monkeypatch.setattr(a, "record_user_conversion", capture)
        monkeypatch.setattr(a, "consume_quota", before_debit)
        failed = c.post("/convert", files=files, headers={"Idempotency-Key": "revoked-job"})
        assert failed.status_code == 429 and failed.json()["detail"]["quota_remaining"] is None
        assert failed_ids
        for path in ("/convert-report/", "/report/"):
            assert c.get(path + failed_ids[0]).status_code in (403, 404)
        assert c.get("/api/conversion-runtime").json()["direct_batch_enabled"]



def test_race_with_team_or_legacy_plan_and_no_unverified_sale(enabled, monkeypatch):
    a, _, holder, _ = enabled
    owner = account(a, "manager")
    with a.db.connect() as conn:
        team.create_plan(conn, version=1, price_cents=5990, pages=800, seats=3)
    a.activate_user_plan(user_id=owner.user_id, plan_code="equipe")
    invite = team.invite(a, owner, holder.email)

    def accept():
        team.accept(a, holder, *invite)
        return "joined"

    assert race(lambda: reserve(a, holder), accept).count(None) == 1
    user = account(a, "plan")
    monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", user.user_id)
    assert race(lambda: reserve(a, user),
                lambda: a.activate_user_plan(user_id=user.user_id, plan_code="essencial")).count(None) == 1
    pending = account(a, "pending")
    monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", pending.user_id)
    with a.db.connect() as conn:
        conn.execute("UPDATE users SET email_verification_status='pending' WHERE id=%s", (pending.user_id,))
    with pytest.raises(sale.Conflict):
        reserve(a, pending)


def test_private_right_does_not_grant_batch_editing_or_advanced_ocr(enabled):
    from fastapi import HTTPException

    from app.application.conversion.document_preflight_service import DocumentPreflightService
    from app.application.conversion.pro_conversion import ConversionProQuota, ProConversionPolicy
    from app.application.document_retention import can_edit_documents
    from app.routers.conversion_batches import _require_batch_entitlement

    a, admin, holder, clock = enabled
    order = reserve(a, holder)
    credit(a, admin, order)
    act(a, admin, order, "activate")
    free = a.resolve_identity(None, holder.token)
    who = html_identity(a, free)
    assert not ConversionProQuota(a, ProConversionPolicy(enabled=True)).eligible(who)
    assert not can_edit_documents(a, holder.user_id)
    for count, pro in [(2, False), (1, True)]:
        with pytest.raises(HTTPException) as exc:
            _require_batch_entitlement(who, files_count=count, pro_endpoint=pro, access=a)
        assert exc.value.status_code == 403
    assert DocumentPreflightService().resolve_ocr_max_pages_per_file(who) == 6
    clock[0] -= timedelta(microseconds=1)
    assert html_identity(a, free) == free
    with pytest.raises(QuotaExceededError):
        a.ensure_quota_available(who)
