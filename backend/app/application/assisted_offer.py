"""Assisted Pix orders. All commands run in a single PostgreSQL transaction per transition."""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.application import prepaid_delivery as delivery
from app.application.conversion.document_preflight_service import DocumentPreflightService
from app.application.prepaid import CODE, VERSION, counters, has_commitment, individual_identity, installed, remaining

MAX_HOLDERS = 10
PRICE = 1990
PAGES = 1200
HOURS = 720
RESERVATION = timedelta(hours=1)


class Conflict(ValueError):
    pass


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _require(condition, message="Confira o pedido e a situação do pagamento antes de continuar."):
    if not condition:
        raise Conflict(message)


def _lock(conn):
    # A single small cohort. Serialize capacity, identity of credits and command retries.
    delivery.lock(conn)
    _require(installed(conn), "Oferta indisponível.")


def _retry(conn, actor, key, action, data):
    _require(bool(re.fullmatch(r"[A-Za-z0-9_-]{1,100}", key)))
    signature = _digest(json.dumps([action, data], sort_keys=True, default=str))
    prior = conn.execute("""SELECT request_digest,receipt FROM assisted_events
                            WHERE actor_id=%s AND operation_id=%s""", (actor, key)).fetchone()
    if prior:
        _require(prior["request_digest"] == signature, "Esta operação já foi usada com outros dados.")
        return signature, prior["receipt"]
    return signature, None


def _event(conn, actor, key, action, signature, order, now, reason=None):
    receipt = {"order_id": order["id"], "state": order["state"], "subscription_id": order["subscription_id"],
               "ends_at": order["ends_at"].astimezone(timezone.utc).isoformat() if order["ends_at"] else None,
               "cancel_requested": bool(order["cancelled_at"])}
    kind = {"reserve": "holder", "expire": "system"}.get(action, "admin")
    conn.execute("""INSERT INTO assisted_events
        (order_id,actor_id,actor_kind,operation_id,action,request_digest,occurred_at,reason,receipt)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (order["id"], actor, kind, key, action, signature, now, reason, Jsonb(receipt)))
    return receipt


def _holder(conn, user_id):
    user = conn.execute("""SELECT id,email,is_active,email_verification_status,initial_access_pending
                           FROM users WHERE id=%s FOR NO KEY UPDATE""", (user_id,)).fetchone()
    _require(user, "Conta indisponível.")
    return user


def _eligible(conn, user, now):
    _require(user["is_active"] and user["email_verification_status"] == "verified"
             and not user["initial_access_pending"], "Verifique sua conta para continuar.")
    conflict = conn.execute("""SELECT 1 FROM user_plan_subscriptions s
        LEFT JOIN converter_team_seats m ON m.subscription_id=s.id
        WHERE (s.user_id=%s OR m.user_id=%s) AND s.status='active'
          AND (s.ended_at IS NULL OR s.ended_at > %s)
        UNION ALL SELECT 1 FROM checkout_intents WHERE (user_id=%s OR lower(customer_email)=%s)
          AND status IN ('REQUESTED','AWAITING_PAYMENT','pending') LIMIT 1""",
        (user["id"], user["id"], now.isoformat(), user["id"], user["email"].lower())).fetchone()
    _require(not conflict, "Confira os pedidos, assinaturas e acessos de equipe desta conta.")


def _expire(conn, user_id, now):
    expired = conn.execute("""UPDATE assisted_orders SET state='expired' WHERE user_id=%s
        AND state='active' AND ends_at <= %s RETURNING *""", (user_id, now)).fetchone()
    if expired:
        conn.execute("UPDATE user_plan_subscriptions SET status='ended' WHERE id=%s", (expired["subscription_id"],))
        _event(conn, user_id, "expiry:" + expired["id"], "expire", _digest(expired["id"]), expired, now)


def _receiver(user_id):
    receiver = os.getenv("ASSISTED_OFFER_RECEIVER", "").strip()
    invited = os.getenv("ASSISTED_OFFER_HOLDERS", "").split(",")
    _require(os.getenv("ASSISTED_OFFER_ENABLED") == "true" and receiver and user_id in invited,
             "Oferta indisponível.")
    return receiver


def terms(access, user_id):
    """Private quotation only. Reservation always rechecks eligibility and capacity under lock."""
    _require(access._use_postgres, "Oferta indisponível.")
    _receiver(user_id)
    return {"version": VERSION, "price_cents": PRICE, "currency": "BRL", "pages": PAGES,
            "duration_hours": HOURS, "starts_on": "payment_confirmation", "renewal": "manual",
            "payment": "assisted_pix", "channel": "html", "file_type": "pdf", "max_files": 1,
            "ocr": "standard", "reservation_minutes": int(RESERVATION.total_seconds() / 60)}


def _limits():
    from app.application.pdf_ocr import _get_pdf_ocr_max_file_bytes, is_pdf_ocr_enabled
    from app.application.pdf_parser import is_textract_enabled

    policy = DocumentPreflightService()
    identity = individual_identity("", {"pages": PAGES, "subscription_id": None})
    result = {}
    for kind, scan in (("scan", True), ("text", False), ("unknown", None)):
        size = policy.resolve_max_upload_size_bytes(identity=identity, scanned_likely=scan, estimated_pages_count=1)
        result[kind] = {"pages": policy.resolve_max_pages_per_file(identity=identity, scanned_likely=scan),
                        "bytes": min(size, _get_pdf_ocr_max_file_bytes()) if scan else size}
    result["scan"]["enabled"] = is_pdf_ocr_enabled() or is_textract_enabled()
    return result


def overview(access, user_id):
    """Recover the holder's own orders even after sales close. No write or capacity claim."""
    result = {"quote": None, "orders": [], "availability": "unavailable", "has_commitment": False}
    if not access._use_postgres:
        return result
    with access.db.connect() as conn:
        if not installed(conn):
            return result
        try:
            offer = terms(access, user_id)
        except Conflict:
            if not conn.execute("SELECT 1 FROM assisted_orders WHERE user_id=%s LIMIT 1", (user_id,)).fetchone():
                return result
            offer = None
        _lock(conn)
        rows = conn.execute("SELECT id FROM assisted_orders WHERE user_id=%s ORDER BY accepted_at DESC, id",
                            (user_id,)).fetchall()
        now = access.now_provider().astimezone(timezone.utc)
        result.update(limits=_limits(), as_of=now, has_commitment=has_commitment(conn, user_id, now))
        result["orders"] = [_status(conn, user_id, row["id"], now, False) for row in rows]
        if offer:
            try:
                _, now = _check_sale(access, conn, _holder(conn, user_id), offer["version"])
                delivery.check_provision(conn, now, offer["pages"])
            except CapacityReached:
                result["availability"] = "full"
            except (Conflict, delivery.Unavailable):
                pass
            else:
                result.update(quote=offer, availability="eligible")
        return result


class CapacityReached(Conflict):
    pass


def _check_sale(access, conn, user, version):
    user_id = user["id"]
    receiver = _receiver(user_id)
    _require(version == VERSION, "Oferta indisponível.")
    plan = conn.execute("""SELECT 1 FROM plan_versions WHERE id=%s AND code=%s AND version=1
        AND price_cents=%s AND currency='BRL' AND billing_period='prepaid'
        AND quota_mode='pages' AND quota_limit=%s AND quota_window_days=30
        AND NOT batch_conversion_enabled AND batch_max_files=1
        AND NOT is_public AND NOT is_active FOR SHARE""", (VERSION, CODE, PRICE, PAGES)).fetchone()
    _require(plan, "Oferta indisponível.")
    now = access.now_provider().astimezone(timezone.utc)
    _eligible(conn, user, now)
    _require(not has_commitment(conn, user_id, now), "Já existe um pedido ou período em aberto.")
    # Refunded or reversed activations still count. Re-purchase by the same holder uses no new slot.
    seats = conn.execute("""SELECT DISTINCT user_id FROM assisted_orders
        WHERE subscription_id IS NOT NULL OR state IN ('reserved','paid')
            OR (released_at IS NULL AND state IN ('review','reversed'))""").fetchall()
    if len(seats) >= MAX_HOLDERS and not any(row["user_id"] == user_id for row in seats):
        raise CapacityReached("Não há vagas disponíveis.")
    return receiver, now


def reserve(access, user_id, key, version):
    _require(access._use_postgres, "Oferta indisponível.")
    with access.db.connect() as conn:
        _lock(conn)
        user = _holder(conn, user_id)
        signature, prior = _retry(conn, user_id, key, "reserve", version)
        if prior:
            return prior
        receiver, now = _check_sale(access, conn, user, version)
        _expire(conn, user_id, now)
        order = conn.execute("""INSERT INTO assisted_orders
            (id,user_id,plan_version_id,price_cents,currency,pages,duration_hours,receiver_digest,
             email_digest,accepted_at,reserved_until,state)
            VALUES (%s,%s,%s,%s,'BRL',%s,%s,%s,%s,%s,%s,'reserved') RETURNING *""",
            (uuid4().hex, user_id, version, PRICE, PAGES, HOURS, _digest(receiver),
             _digest(user["email"].lower()), now, now + RESERVATION)).fetchone()
        try:
            delivery.provision(conn, order["id"], now)
        except delivery.Unavailable:
            raise Conflict("Novos pedidos estão temporariamente indisponíveis.") from None
        return _event(conn, user_id, key, "reserve", signature, order, now)


def _confirm(conn, order, now, *, reference, bank_id, amount_cents, currency, receiver, settled_at, settled):
    _require(reference == order["id"] and settled is True and amount_cents == order["price_cents"]
             and currency == order["currency"] and _digest(receiver.strip()) == order["receiver_digest"]
             and isinstance(settled_at, datetime) and settled_at.utcoffset() is not None and settled_at <= now
             and re.fullmatch(r"E[A-Z0-9]{31}", bank_id.upper()))
    digest = _digest(bank_id.upper())
    _require(not conn.execute("SELECT 1 FROM assisted_payments WHERE refund_digest=%s", (digest,)).fetchone())
    prior = conn.execute("""SELECT * FROM assisted_payments WHERE credit_digest=%s OR order_id=%s""",
                         (digest, order["id"])).fetchone()
    if prior:
        _require(prior["order_id"] == order["id"] and prior["credit_digest"] == digest
                 and prior["settled_at"] == settled_at)
        return order["state"]
    _require(order["state"] in ("reserved", "released"))
    conn.execute("""INSERT INTO assisted_payments(order_id,credit_digest,settled_at,confirmed_at)
                    VALUES (%s,%s,%s,%s)""", (order["id"], digest, settled_at, now))
    if (order["state"] != "reserved" or order["cancelled_at"]
            or not order["accepted_at"] <= settled_at < order["reserved_until"]):
        return "review"
    return "paid"


def _activate(conn, order, user, now):
    if order["state"] == "active":
        return "active"
    _require(delivery.installed(conn) and conn.execute(
        "SELECT 1 FROM assisted_provisions WHERE order_id=%s", (order["id"],)).fetchone(),
        "Confirme a disponibilidade do serviço antes de ativar o pedido.")
    _require(order["state"] == "paid" and not order["cancelled_at"]
             and order["email_digest"] == _digest(user["email"].lower()))
    _eligible(conn, user, now)
    pay = conn.execute("SELECT confirmed_at FROM assisted_payments WHERE order_id=%s AND refunded_at IS NULL",
                       (order["id"],)).fetchone()
    _require(pay)
    start = pay["confirmed_at"].astimezone(timezone.utc)
    end = start + timedelta(hours=order["duration_hours"])
    _require(start <= now < end)
    sub = "sub_" + uuid4().hex
    # Separate status keeps old monthly readers from treating this grant as a rolling subscription.
    conn.execute("""INSERT INTO user_plan_subscriptions(id,user_id,plan_version_id,status,started_at,ended_at)
        VALUES (%s,%s,%s,'prepaid',%s,%s)""",
        (sub, user["id"], order["plan_version_id"], start.isoformat(), end.isoformat()))
    conn.execute("""UPDATE assisted_orders SET subscription_id=%s,activated_at=%s,ends_at=%s
                    WHERE id=%s""", (sub, now, end, order["id"]))
    return "active"


def _close(conn, order, now, action, data):
    state = order["state"]
    _require(data.get("reason") in {"withdrawal", "no_credit", "duplicate", "operator_error", "bank_return"})
    if action == "cancel":
        _require(state in {"reserved", "paid", "active"})
        conn.execute("UPDATE assisted_orders SET cancelled_at=coalesce(cancelled_at,%s) WHERE id=%s",
                     (now, order["id"]))
        return state
    if action == "release":
        _require(state == "reserved" and (order["cancelled_at"] or now >= order["reserved_until"])
                 and data.get("reconciled") is True and data["reason"] == "no_credit")
        conn.execute("UPDATE assisted_orders SET released_at=%s WHERE id=%s", (now, order["id"]))
        return "released"
    if action == "reverse":
        _require(state in ("active", "paid", "reversed") and data["reason"] in {"operator_error", "duplicate"})
    elif action == "refund":
        reference = data.get("refund_id", "").upper()
        _require(re.fullmatch(r"[A-Z0-9]{12,64}", reference) and data.get("reconciled") is True
                 and data["reason"] != "no_credit")
        refund = conn.execute("""UPDATE assisted_payments SET refund_digest=%s,refunded_at=coalesce(refunded_at,%s)
            WHERE order_id=%s AND NOT EXISTS (SELECT 1 FROM assisted_payments WHERE credit_digest=%s)
            AND (refund_digest IS NULL OR refund_digest=%s)
            AND NOT EXISTS (SELECT 1 FROM assisted_payments WHERE order_id<>%s AND refund_digest=%s)
            RETURNING order_id""", (_digest(reference), now, order["id"], _digest(reference), _digest(reference),
                                    order["id"], _digest(reference))).fetchone()
        _require(refund)
    else:
        raise Conflict("Ação indisponível.")
    if order["subscription_id"]:
        conn.execute("""UPDATE user_plan_subscriptions SET status='ended'
            WHERE id=%s AND status='prepaid'""", (order["subscription_id"],))
    return "refunded" if action == "refund" else "reversed"


def transition(access, actor, order_id, key, action, **data):
    _require(access._use_postgres)
    with access.db.connect() as conn:
        _lock(conn)
        _require(conn.execute("SELECT 1 FROM users WHERE id=%s AND is_active AND is_admin FOR SHARE",
                              (actor,)).fetchone(), "Acesso administrativo necessário.")
        signature, prior = _retry(conn, actor, key, action, [order_id, data])
        if prior:
            return prior
        row = conn.execute("SELECT user_id FROM assisted_orders WHERE id=%s", (order_id,)).fetchone()
        _require(row and row["user_id"] != actor)
        user = _holder(conn, row["user_id"])
        order = conn.execute("SELECT * FROM assisted_orders WHERE id=%s FOR UPDATE", (order_id,)).fetchone()
        now = access.now_provider().astimezone(timezone.utc)
        if order["state"] == "active" and now >= order["ends_at"]:
            _expire(conn, user["id"], now)
            order["state"] = "expired"
        if action == "confirm":
            state = _confirm(conn, order, now, **data)
        elif action == "activate":
            state = _activate(conn, order, user, now)
        else:
            state = _close(conn, order, now, action, data)
        order = conn.execute("UPDATE assisted_orders SET state=%s WHERE id=%s RETURNING *",
                             (state, order_id)).fetchone()
        return _event(conn, actor, key, action, signature, order, now, data.get("reason"))


def status(access, user_id, order_id, *, admin=False):
    _require(access._use_postgres)
    with access.db.connect() as conn:
        _lock(conn)
        if admin:
            _require(conn.execute("SELECT 1 FROM users WHERE id=%s AND is_active AND is_admin",
                                  (user_id,)).fetchone(), "Acesso administrativo necessário.")
            holder = conn.execute("SELECT user_id FROM assisted_orders WHERE id=%s", (order_id,)).fetchone()
            _require(holder, "Pedido indisponível.")
            user_id = holder["user_id"]
        return _status(conn, user_id, order_id, access.now_provider(), admin)


def _status(conn, user_id, order_id, now, admin):
    _require(conn.execute("""SELECT 1 FROM assisted_orders WHERE id=%s AND user_id=%s FOR SHARE""",
                          (order_id, user_id)).fetchone(), "Pedido indisponível.")
    order = conn.execute("""SELECT id,plan_version_id,price_cents,currency,pages,duration_hours,state,
        accepted_at,reserved_until,cancelled_at,subscription_id,activated_at,ends_at,confirmed_at,refunded_at
        FROM assisted_orders o LEFT JOIN assisted_payments p ON o.id=p.order_id
        WHERE o.id=%s AND o.user_id=%s""", (order_id, user_id)).fetchone()
    if order["state"] == "active" and now >= order["ends_at"]:
        order["state"] = "expired"
    if order["state"] == "reserved" and now >= order["reserved_until"]:
        order["state"] = "awaiting_reconciliation"
    order.update(counters(conn, order))
    order["used_pages"] = order["debited_pages"] - order["compensated_pages"]
    order["period_end"] = order["ends_at"]
    if order["state"] == "paid":
        order["period_end"] = order["confirmed_at"] + timedelta(hours=order["duration_hours"])
    if delivery.installed(conn):
        order.update(delivery.summary(conn, order["subscription_id"], admin=admin))
        if order["subscription_id"]:
            order["in_progress"] = bool(conn.execute("""SELECT 1 FROM assisted_attempts
                WHERE subscription_id=%s AND state NOT IN ('released','delivered','compensated') LIMIT 1""",
                (order["subscription_id"],)).fetchone())
    order["available_pages"] = (remaining(conn, order) if order["state"] == "active"
                                and now >= order["activated_at"] else 0)
    if admin:
        order["as_of"] = now
        order["user_id"] = user_id
        order["events"] = conn.execute("""SELECT action,actor_id,actor_kind,occurred_at,reason,operation_id
            FROM assisted_events WHERE order_id=%s ORDER BY occurred_at, operation_id""", (order_id,)).fetchall()
    return order
