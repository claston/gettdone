"""Paid converter teams. File ownership always stays with the signed-in person."""
import hashlib
import secrets
from datetime import datetime, timedelta
from uuid import uuid4

from app.application.black_friday import monthly_window
from app.application.errors import QuotaExceededError
from app.application.prepaid import has_commitment

PLAN = "equipe"
OFFER_PRICE_CENTS = 5990
OFFER_PAGES = 1000
OFFER_SEATS = 5


class TeamError(ValueError):
    def __init__(self, message, *, status=409):
        super().__init__(message)
        self.status = status


def enabled(access):
    return access._use_postgres


def create_plan(conn, *, version, price_cents, pages, seats, public=False):
    """Provision an immutable version; publishing the catalog is a separate operation."""
    if min(version, price_cents, pages) < 1 or seats < 2:
        raise ValueError("Informe preço, franquia e pelo menos duas vagas.")
    conn.execute("""INSERT INTO plan_versions
        (id,code,name,version,currency,price_cents,billing_period,quota_mode,quota_limit,
         quota_window_days,max_upload_size_bytes,max_pages_per_file,max_pages_per_file_ocr,
         batch_conversion_enabled,batch_max_files,is_public,is_active,created_at,team_seats)
        VALUES (%s,'equipe','Equipe',%s,'BRL',%s,'monthly','pages',%s,30,10485760,100,6,
                FALSE,1,%s,TRUE,now()::text,%s)""",
        (f"plan_equipe_v{version}", version, price_cents, pages, public, seats))


def publish_offer(conn):
    """Publish the commercial offer once, preserving all subscribed versions and usage."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('converter-team-offer', 0))")
    latest = conn.execute("SELECT * FROM plan_versions WHERE code='equipe' ORDER BY version DESC LIMIT 1").fetchone()
    if not (latest and latest["is_active"] and latest["price_cents"] == OFFER_PRICE_CENTS
            and latest["quota_limit"] == OFFER_PAGES and latest["team_seats"] == OFFER_SEATS
            and latest["billing_period"] == "monthly" and latest["currency"] == "BRL" and latest["quota_mode"] == "pages"):
        version = latest["version"] + 1 if latest else 1
        create_plan(conn, version=version, price_cents=OFFER_PRICE_CENTS, pages=OFFER_PAGES, seats=OFFER_SEATS)
        latest = conn.execute("SELECT * FROM plan_versions WHERE id=%s", (f"plan_equipe_v{version}",)).fetchone()
    conn.execute("UPDATE plan_versions SET is_public=(id=%s) WHERE code='equipe'", (latest["id"],))
    return {key: latest[key] for key in ("id", "code", "version", "price_cents", "currency", "billing_period", "quota_limit", "team_seats")}


def _plan(conn, actor, now):
    return conn.execute("""SELECT p.*, s.id AS subscription_id, s.user_id AS owner_id, s.started_at,
                owner.email AS owner_email, m.page_cap FROM user_plan_subscriptions s
            JOIN plan_versions p ON p.id=s.plan_version_id
            JOIN users owner ON owner.id=s.user_id AND owner.is_active
            JOIN users actor ON actor.id=%s AND actor.is_active
            LEFT JOIN converter_team_seats m ON m.subscription_id=s.id AND m.user_id=%s
            WHERE p.code='equipe' AND s.status='active' AND s.started_at <= %s
              AND (s.ended_at IS NULL OR s.ended_at > %s)
              AND (s.user_id=%s OR (m.id IS NOT NULL AND NOT EXISTS (
                  SELECT 1 FROM user_plan_subscriptions own WHERE own.user_id=%s
                    AND own.status='active' AND (own.ended_at IS NULL OR own.ended_at > %s))))
            LIMIT 1""", (actor, actor, now.isoformat(), now.isoformat(), actor, actor, now.isoformat())).fetchone()


def active_plan(access, actor):
    if enabled(access):
        with access._connect() as conn:
            return _plan(conn, actor, access.now_provider())
    return None


def _lock_subscription(conn, sub):
    conn.execute("SELECT id FROM user_plan_subscriptions WHERE id=%s FOR UPDATE", (sub,))


def _cycle(plan, now):
    return monthly_window(datetime.fromisoformat(plan["started_at"]), now)


def _usage(conn, sub, start, end):
    return conn.execute("""SELECT actor_id, sum(pages) AS used, count(*) AS operations,
                max(occurred_at) AS last_at FROM converter_team_usage
            WHERE subscription_id=%s AND occurred_at >= %s AND occurred_at < %s GROUP BY actor_id""",
                        (sub, start, end)).fetchall()


def _available(plan, actor, usage):
    remaining = plan["quota_limit"] - sum(row["used"] for row in usage)
    if plan["page_cap"] is not None:
        own = sum(row["used"] for row in usage if row["actor_id"] == actor)
        remaining = min(remaining, plan["page_cap"] - own)
    return max(0, remaining)


def quota(access, identity, *, required=0, debit=0, operation=None):
    """Same transaction and serialization point for API/worker debits and seat changes."""
    sub = identity.team_subscription_id
    if not sub or not enabled(access):
        raise QuotaExceededError
    actor = identity.identity_id
    with access._connect() as conn:
        if debit:
            _lock_subscription(conn, sub)
        now = access.now_provider()
        plan = _plan(conn, actor, now)
        if not plan or plan["subscription_id"] != sub:
            raise QuotaExceededError
        remaining = _available(plan, actor, _usage(conn, sub, *_cycle(plan, now)))
        if debit and operation:
            prior = conn.execute("""SELECT actor_id FROM converter_team_usage
                    WHERE subscription_id=%s AND operation_id=%s""", (sub, operation)).fetchone()
            if prior:
                if prior["actor_id"] != actor:
                    raise QuotaExceededError
                return remaining
        if max(required, debit) > remaining:
            raise QuotaExceededError
        if debit:
            conn.execute("""INSERT INTO converter_team_usage
                (subscription_id,operation_id,actor_id,pages,occurred_at) VALUES (%s,%s,%s,%s,%s)""",
                         (sub, operation or uuid4().hex, actor, debit, now))
        return remaining - debit


def _owner_plan(conn, actor, now):
    plan = _plan(conn, actor, now)
    if plan and plan["owner_id"] == actor:
        _lock_subscription(conn, plan["subscription_id"])
        current = _plan(conn, actor, now)
        if current and current["subscription_id"] == plan["subscription_id"]:
            return current
    raise TeamError("Somente a pessoa titular de um plano Equipe ativo pode gerenciar os acessos.", status=403)


def overview(access, user):
    with access._connect() as conn:
        actor, now = user.user_id, access.now_provider()
        plan = _plan(conn, actor, now)
        if not plan:
            incoming = conn.execute("""SELECT m.id, u.name AS owner_name, m.expires_at
                FROM converter_team_seats m JOIN user_plan_subscriptions s ON s.id=m.subscription_id
                JOIN users u ON u.id=s.user_id AND u.is_active WHERE m.email=%s AND m.user_id IS NULL
                AND m.expires_at > %s AND s.status='active' AND (s.ended_at IS NULL OR s.ended_at > %s)
                ORDER BY m.expires_at""", (user.email.lower(), now, now.isoformat())).fetchall()
            return {"role": None, "invitations": incoming}
        sub = plan["subscription_id"]
        start, end = _cycle(plan, now)
        activity = _usage(conn, sub, start, end)
        remaining = _available(plan, actor, activity)
        own = next((row for row in activity if row["actor_id"] == actor), {})
        if plan["owner_id"] != actor:
            return {"role": "member", "remaining": remaining, "used": own.get("used", 0),
                    "cap": plan["page_cap"], "limit": plan["quota_limit"],
                    "owner_email": plan["owner_email"], "reset_at": end}
        seats = conn.execute("""SELECT m.id, m.email, m.page_cap, m.user_id, u.name, m.expires_at
            FROM converter_team_seats m LEFT JOIN users u ON u.id=m.user_id WHERE m.subscription_id=%s
            AND (m.user_id IS NOT NULL OR m.expires_at > %s) ORDER BY m.email""", (sub, now)).fetchall()
        people = [{"user_id": actor, "name": user.name, "email": user.email}, *seats]
        # Keep activity visible after removing or replacing a colleague.
        former_ids = [r["actor_id"] for r in activity if r["actor_id"] not in {p["user_id"] for p in people}]
        if former_ids:
            people.extend(conn.execute("SELECT id AS user_id,name,email FROM users WHERE id=ANY(%s)",
                                       (former_ids,)).fetchall())
        stats = {r["actor_id"]: r for r in activity}
        for person in people:
            record = stats.get(person["user_id"], {})
            person.update(used=record.get("used", 0), operations=record.get("operations", 0),
                          last_at=record.get("last_at"), former=person["user_id"] in former_ids)
        conversions = conn.execute("""SELECT u.email, h.filename, d.pages, d.occurred_at
            FROM converter_team_usage d JOIN users u ON u.id=d.actor_id
            LEFT JOIN user_conversions h ON h.analysis_id=d.processing_id AND h.user_id=d.actor_id
            WHERE d.subscription_id=%s AND d.occurred_at >= %s AND d.occurred_at < %s
            ORDER BY d.occurred_at DESC, d.operation_id""", (sub, start, end)).fetchall()
        return {"role": "owner", "owner_email": user.email, "remaining": remaining, "used": plan["quota_limit"] - remaining,
                "conversions": conversions,
                "limit": plan["quota_limit"], "reset_at": end, "seats": plan["team_seats"],
                "occupied": len(seats) + 1, "people": people}


def invite(access, owner, email):
    email = email.strip().lower()
    if email == owner.email.lower():
        raise TeamError("Seu acesso já ocupa a vaga de titular.")
    with access._connect() as conn:
        now = access.now_provider()
        plan = _owner_plan(conn, owner.user_id, now)
        sub = plan["subscription_id"]
        conn.execute("""DELETE FROM converter_team_seats WHERE subscription_id=%s
                        AND user_id IS NULL AND expires_at <= %s""", (sub, now))
        rows = conn.execute("SELECT email FROM converter_team_seats WHERE subscription_id=%s", (sub,)).fetchall()
        if any(row["email"] == email for row in rows):
            raise TeamError("Este e-mail já tem uma vaga ou um convite pendente.")
        if len(rows) + 1 >= plan["team_seats"]:
            raise TeamError("Todas as vagas estão ocupadas. Remova um acesso ou cancele um convite.")
        seat = uuid4().hex
        code = secrets.token_hex(24)
        conn.execute("""INSERT INTO converter_team_seats(id,subscription_id,email,expires_at,code_digest)
            VALUES (%s,%s,%s,%s,%s)""", (seat, sub, email, now + timedelta(days=3),
                                          hashlib.sha256(code.encode()).hexdigest()))
        return seat, code


def accept(access, user, seat, code=None, *, local_preview=False):
    with access._connect() as conn:
        actor, now = user.user_id, access.now_provider()
        # Serialize acceptances without conflicting with quota's actor FK KEY SHARE.
        conn.execute("SELECT id FROM users WHERE id=%s FOR NO KEY UPDATE", (actor,))
        if has_commitment(conn, actor, now):
            raise TeamError("Confira o pedido ou período individual em andamento antes de entrar na equipe.")
        invitation = conn.execute("SELECT subscription_id, user_id, email FROM converter_team_seats WHERE id=%s",
                                  (seat,)).fetchone()
        unavailable = "Este convite está indisponível. Peça um novo convite à pessoa titular."
        if not invitation:
            raise TeamError(unavailable, status=410)
        if invitation["email"] != user.email.lower():
            raise TeamError("Entre com o e-mail que recebeu o convite.", status=403)
        sub = invitation["subscription_id"]
        _lock_subscription(conn, sub)
        current = _plan(conn, actor, now)
        if current and current["subscription_id"] == sub and invitation["user_id"] == actor:
            return
        if current:
            raise TeamError("Sua conta já faz parte de uma equipe.")
        if conn.execute("""SELECT 1 FROM user_plan_subscriptions WHERE user_id=%s AND status='active'
                AND (ended_at IS NULL OR ended_at > %s)""", (actor, now.isoformat())).fetchone():
            raise TeamError("Sua conta tem uma assinatura ativa. Peça à pessoa titular que convide outro e-mail seu.")
        if not code and not local_preview:
            raise TeamError("Abra o link enviado ao seu e-mail para acessar a equipe.", status=403)
        digest = hashlib.sha256(code.strip().lower().encode()).hexdigest() if code else None
        updated = conn.execute("""UPDATE converter_team_seats m SET user_id=%s, code_digest=NULL
            FROM user_plan_subscriptions s, users owner WHERE m.id=%s AND m.email=%s AND m.user_id IS NULL
            AND (m.code_digest=%s OR %s) AND m.expires_at > %s
            AND s.id=m.subscription_id AND owner.id=s.user_id AND owner.is_active AND s.status='active'
            AND (s.ended_at IS NULL OR s.ended_at > %s)""",
            (actor, seat, user.email.lower(), digest, local_preview and not code, now, now.isoformat()))
        if not updated.rowcount:
            raise TeamError(unavailable, status=410)


def manage_seat(access, owner, seat, *, cap=None, remove=False):
    with access._connect() as conn:
        plan = _owner_plan(conn, owner.user_id, access.now_provider())
        args = (seat, plan["subscription_id"])
        if remove:
            changed = conn.execute("DELETE FROM converter_team_seats WHERE id=%s AND subscription_id=%s", args)
        else:
            if cap is not None and not 0 <= cap <= plan["quota_limit"]:
                raise TeamError("Informe um teto entre zero e a franquia do plano.")
            changed = conn.execute("""UPDATE converter_team_seats SET page_cap=%s
                                    WHERE id=%s AND subscription_id=%s""", (cap, *args))
        if not changed.rowcount:
            raise TeamError("Esta vaga já foi removida. Atualize a equipe.")
