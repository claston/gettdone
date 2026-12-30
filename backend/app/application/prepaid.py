"""Read and spend individual, payment-bound entitlements. No checkout or session dependencies."""
from datetime import timezone

from app.application.conversion.identity import IdentityContext
from app.application.errors import QuotaExceededError

CODE = "individual_prepaid"
VERSION = "plan_individual_prepaid_v1"


def installed(conn):
    # Do not resolve a different tenant's tables via the public search path during rollout.
    return conn.execute("""SELECT to_regclass(quote_ident(current_schema()) || '.assisted_orders')
                           IS NOT NULL AS ready""").fetchone()["ready"]


def has_commitment(conn, user_id, now):
    """Caller owns the holder row lock, shared with checkout and team acceptance."""
    return installed(conn) and conn.execute("""
        SELECT 1 FROM assisted_orders WHERE user_id=%s AND
        (state IN ('reserved','paid') OR (state='review' AND released_at IS NULL)
         OR (state='active' AND ends_at > %s))""",
        (user_id, now)).fetchone() is not None


def _current(conn, user_id, now):
    return conn.execute("""SELECT o.subscription_id,o.pages,o.ends_at
        FROM assisted_orders o
        JOIN users u ON u.id=o.user_id AND u.is_active
        JOIN assisted_payments p ON p.order_id=o.id AND p.refunded_at IS NULL
        JOIN user_plan_subscriptions s ON s.id=o.subscription_id AND s.user_id=o.user_id
            AND s.plan_version_id=o.plan_version_id AND s.status='prepaid'
        WHERE o.user_id=%s AND o.plan_version_id=%s AND o.state='active'
          AND o.activated_at <= %s AND o.ends_at > %s""", (user_id, VERSION, now, now)).fetchone()


def html_identity(access, identity):
    """Only the signed-in, single PDF path can select this meter. Other products keep their identity."""
    if (getattr(access, "_use_postgres", False) is not True or identity.identity_type != "user"
            or identity.plan_code is not None):
        return identity
    with access._connect() as conn:
        if not installed(conn):
            return identity
        period = _current(conn, identity.identity_id, access.now_provider())
    if not period:
        return identity
    return IdentityContext(
        identity_type="user", identity_id=identity.identity_id, plan_code=CODE,
        plan_name="Individual pré-pago", quota_limit=period["pages"], quota_mode="pages",
        quota_window_days=30, max_upload_size_bytes=10485760, max_pages_per_file=100,
        max_pages_per_file_ocr=6, prepaid_subscription_id=period["subscription_id"],
    )


def remaining(conn, period):
    used = conn.execute("""SELECT coalesce(sum(pages),0) AS used FROM assisted_debits
                           WHERE subscription_id=%s""", (period["subscription_id"],)).fetchone()["used"]
    return period["pages"] - used


def quota(access, identity, *, required=0, debit=None, operation=None, expiry=False):
    sub = identity.prepaid_subscription_id
    if not sub or identity.identity_type != "user" or not access._use_postgres:
        raise QuotaExceededError
    with access._connect() as conn:
        # A statement after the lock sees the latest committed debit or revocation.
        conn.execute("SELECT id FROM assisted_orders WHERE subscription_id=%s FOR UPDATE", (sub,))
        now = access.now_provider()
        period = _current(conn, identity.identity_id, now)
        if not period or sub != period["subscription_id"]:
            raise QuotaExceededError
        if expiry:
            return period["ends_at"].astimezone(timezone.utc).isoformat()
        available = remaining(conn, period)
        if debit is not None:
            if not operation or debit < 1:
                raise QuotaExceededError
            prior = conn.execute("""SELECT pages FROM assisted_debits
                WHERE subscription_id=%s AND operation_id=%s""", (sub, operation)).fetchone()
            if prior:
                if prior["pages"] != debit:
                    raise QuotaExceededError
                return available
        if max(required, debit or 0) > available:
            raise QuotaExceededError
        if debit:
            conn.execute("INSERT INTO assisted_debits(subscription_id,operation_id,pages,occurred_at) VALUES (%s,%s,%s,%s)",
                         (sub, operation, debit, now))
        return available - (debit or 0)
