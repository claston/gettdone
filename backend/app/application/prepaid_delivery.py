"""PostgreSQL is the authority for paid attempts. All costs are integer micro-BRL.

Short transactions share the assisted-order lock. No network IO while holding it.
An in-flight operation is never stolen on timeout. An operator must confirm that
execution stopped before releasing pages. Unconfirmed costs stay committed.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import uuid4

from app.application import prepaid
from app.application.conversion.contracts.preflight import DocumentPreflightResult
from app.application.conversion.document_preflight_service import DocumentPreflightService
from app.application.errors import AnalysisAccessDeniedError, AnalysisNotFoundError, QuotaExceededError

TERMINAL = ("delivered", "released", "compensated")
_execution = ContextVar("prepaid_execution", default=None)


class Unavailable(QuotaExceededError):
    """Economic stop or previous attempt requiring assistance."""

    message = ("A conversão individual está temporariamente indisponível. "
               "Confira a situação do envio com o atendimento antes de tentar novamente.")


@dataclass(frozen=True)
class Ticket:
    job_id: str
    subscription_id: str
    user_id: str
    replay: bool = False


def check_pdf(identity, scanned, pages, size):
    if type(pages) is not int or pages < 1:
        raise QuotaExceededError
    DocumentPreflightService().build_policy(
        identity=identity, filename="upload.pdf", staged_upload_size_bytes=size,
        preflight_result=DocumentPreflightResult(scanned, pages),
    )
    return pages


def installed(conn):
    return conn.execute("""SELECT to_regclass(quote_ident(current_schema()) || '.assisted_attempts')
                           IS NOT NULL AS ready""").fetchone()["ready"]


def lock(conn):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('individual-prepaid',0))")


def _require(condition):
    if not condition:
        raise QuotaExceededError


def _policy(conn):
    row = conn.execute("SELECT * FROM assisted_budget WHERE singleton FOR SHARE").fetchone()
    if not row or row["stop_operations"]:
        raise Unavailable
    return row


def provision(conn, order_id, now):
    """Segregate funds before accepting a new order, including pending payments."""
    promised = conn.execute("SELECT pages FROM assisted_orders WHERE id=%s", (order_id,)).fetchone()
    amount = check_provision(conn, now, promised["pages"], order_id)
    conn.execute("INSERT INTO assisted_provisions(order_id,amount) VALUES (%s,%s)", (order_id, amount))


def check_provision(conn, now, pages, order_id=None):
    if not installed(conn):
        raise Unavailable
    policy = _policy(conn)
    if policy["stop_sales"] or policy["projected_loss"] >= policy["loss_limit"]:
        raise Unavailable
    # Require at least the all-optical, one successful single-page upload
    # per page scenario. Failures and additional calls need extra headroom.
    unit = policy["attempt_cost"] + policy["page_cost"] + policy["ocr_cost"]
    if pages * unit > policy["holder_limit"]:
        raise Unavailable
    rows = conn.execute("""SELECT o.state,o.ends_at,o.released_at,p.amount,
        coalesce(sum(coalesce(a.actual,a.predicted)),0) AS committed,
        min(a.started_at) FILTER (WHERE a.actual IS NULL) AS oldest
        FROM assisted_orders o LEFT JOIN assisted_provisions p ON p.order_id=o.id
        LEFT JOIN assisted_attempts a ON a.subscription_id=o.subscription_id
        WHERE o.id IS DISTINCT FROM %s GROUP BY o.id,p.amount""", (order_id,)).fetchall()
    allocated = policy["holder_limit"]
    total = 0
    for row in rows:
        open_order = (row["state"] in ("reserved", "paid")
                      or (row["state"] == "review" and not row["released_at"])
                      or (row["state"] == "active" and row["ends_at"] > now))
        cost = row["committed"]
        if (open_order and not row["amount"] or row["amount"] and cost * 100 >= row["amount"] * 85
                or row["oldest"] and (now - row["oldest"]).total_seconds() >= 86400):
            raise Unavailable
        allocated += max(cost, row["amount"]) if open_order else cost
        total += cost
    if allocated > policy["total_limit"] or total * 100 >= policy["total_limit"] * 85:
        raise Unavailable
    return policy["holder_limit"]


def _authorize(conn, identity, now):
    sub = getattr(identity, "prepaid_subscription_id", None)
    _require(sub and identity.identity_type == "user" and identity.plan_code == prepaid.CODE
             and not identity.team_subscription_id and not identity.batch_conversion_enabled)
    user = conn.execute("""SELECT id FROM users WHERE id=%s AND is_active
        AND email_verification_status='verified' AND NOT initial_access_pending FOR SHARE""",
        (identity.identity_id,)).fetchone()
    _require(user)
    conn.execute("SELECT id FROM assisted_orders WHERE subscription_id=%s FOR UPDATE", (sub,))
    period = prepaid._current(conn, identity.identity_id, now)
    _require(period and period["subscription_id"] == sub)
    conflict = conn.execute("""SELECT 1 FROM user_plan_subscriptions s
        LEFT JOIN converter_team_seats m ON m.subscription_id=s.id
        WHERE (s.user_id=%s OR m.user_id=%s) AND s.status='active'
        AND (s.ended_at IS NULL OR s.ended_at > %s) LIMIT 1""",
        (identity.identity_id, identity.identity_id, now.isoformat())).fetchone()
    _require(not conflict)
    return period


def _fund(conn, sub, extra, policy):
    usage = conn.execute("""SELECT
        coalesce(sum(coalesce(actual,predicted)) FILTER (WHERE subscription_id=%s),0) AS individual,
        coalesce(sum(coalesce(actual,predicted)),0) AS total FROM assisted_attempts""", (sub,)).fetchone()
    provisioned = conn.execute("""SELECT amount FROM assisted_provisions p
        JOIN assisted_orders o ON o.id=p.order_id WHERE o.subscription_id=%s""", (sub,)).fetchone()
    if (not provisioned or usage["individual"] + extra > provisioned["amount"]
            or usage["total"] + extra > policy["total_limit"]):
        raise Unavailable


def event(conn, job, now, *, action=None, actor=None):
    conn.execute("""INSERT INTO assisted_attempt_events(job_id,state,occurred_at,pages,cost,actor_id)
        SELECT job_id,coalesce(%s,state),%s,pages,coalesce(actual,predicted),%s
        FROM assisted_attempts WHERE job_id=%s""", (action, now, actor, job))


def _attempt(conn, identity, job, *states):
    row = conn.execute("""SELECT * FROM assisted_attempts WHERE job_id=%s
        AND subscription_id=%s AND user_id=%s FOR UPDATE""",
        (job, identity.prepaid_subscription_id, identity.identity_id)).fetchone()
    _require(row and row["state"] in states)
    return row


def _key(key, digest):
    if key is not None and (not key.strip() or len(key) > 128):
        raise Unavailable
    return sha256(("key:" + key if key else "pdf:" + digest).encode()).hexdigest()


def prepare(access, identity, key, digest):
    """Bind the meter before inspection. A retry can never fall through to Free."""
    if identity.identity_type != "user" or getattr(access, "_use_postgres", False) is not True:
        return None
    with access._connect() as conn:
        if not installed(conn):
            _require(identity.plan_code != prepaid.CODE)
            return None
        uid = identity.identity_id
        paid = identity.plan_code == prepaid.CODE
        if not paid and not conn.execute(
            "SELECT 1 FROM assisted_orders WHERE user_id=%s AND subscription_id IS NOT NULL LIMIT 1", (uid,)
        ).fetchone():
            return None
        lock(conn)
        request_key = _key(key, digest)
        prior = conn.execute("SELECT * FROM assisted_attempts WHERE user_id=%s AND request_key=%s",
                             (uid, request_key)).fetchone()
        if not paid:
            seen = conn.execute("SELECT 1 FROM assisted_attempts WHERE user_id=%s AND digest=%s LIMIT 1",
                                (uid, digest)).fetchone()
            if prior or seen or prepaid._current(conn, uid, access.now_provider()):
                raise Unavailable
            return None
        now = access.now_provider()
        period = _authorize(conn, identity, now)
        sub = period["subscription_id"]
        if prior:
            _require(prior["subscription_id"] == sub and prior["digest"] == digest)
            if prior["state"] == "delivered":
                return Ticket(prior["job_id"], sub, uid, True)
            if key or prior["state"] not in ("released", "compensated") or prior["actual"] is None:
                raise Unavailable
            # A reconciled failed upload without a client key may be attempted
            # again in this same period only, with a fresh budget authorization.
            conn.execute("UPDATE assisted_attempts SET request_key='closed:' || job_id WHERE job_id=%s",
                         (prior["job_id"],))
        if conn.execute("""SELECT 1 FROM assisted_attempts WHERE user_id=%s
            AND state NOT IN ('delivered','released','compensated')""", (uid,)).fetchone():
            raise Unavailable
        # A completed replay above is always free. A new PDF needs at least one page.
        _require(prepaid.remaining(conn, period) > 0)
        policy = _policy(conn)
        _fund(conn, sub, policy["attempt_cost"], policy)
        job = "job_" + uuid4().hex[:24]
        conn.execute("""INSERT INTO assisted_attempts
            (job_id,user_id,subscription_id,request_key,digest,state,pages,predicted,started_at,updated_at)
            VALUES (%s,%s,%s,%s,%s,'preparing',0,%s,%s,%s)""",
            (job, uid, sub, request_key, digest, policy["attempt_cost"], now, now))
        event(conn, job, now)
        return Ticket(job, sub, uid)


@contextmanager
def _transaction(access, identity):
    with access._connect() as conn:
        lock(conn)
        now = access.now_provider()
        period = _authorize(conn, identity, now)
        yield conn, now, period


def allocate(access, identity, ticket, pages, digest):
    with _transaction(access, identity) as (conn, now, period):
        row = _attempt(conn, identity, ticket.job_id, "preparing")
        _require(row["digest"] == digest and type(pages) is int and 0 < pages <= 250
                 and pages <= prepaid.remaining(conn, period))
        policy = _policy(conn)
        extra = pages * policy["page_cost"]
        _fund(conn, period["subscription_id"], extra, policy)
        conn.execute("""UPDATE assisted_attempts SET state='reserved',pages=%s,
            predicted=predicted+%s,updated_at=%s WHERE job_id=%s""", (pages, extra, now, ticket.job_id))
        event(conn, ticket.job_id, now)


def start(access, identity, job, pages, digest):
    with _transaction(access, identity) as (conn, now, _):
        row = _attempt(conn, identity, job, "reserved")
        _require(row["pages"] == pages and row["digest"] == digest)
        _policy(conn)
        conn.execute("UPDATE assisted_attempts SET state='running',updated_at=%s WHERE job_id=%s", (now, job))
        event(conn, job, now)


@contextmanager
def execution(access, job):
    identity = job.identity
    _require(job.product == "free" and not job.batch_id and job.ocr_mode == "standard"
             and job.document.file_type == "pdf" and job.financial_intent == "legacy")
    start(access, identity, job.job_id, job.preflight_result.estimated_pages_count, job.document.sha256_hex)
    token = _execution.set((access, identity, job.job_id, {}))
    try:
        yield _execution.get()[3]
    except Exception:
        abort(access, job.job_id)
        raise
    finally:
        _execution.reset(token)


def validate_execution(job, document):
    current = _execution.get()
    _require(current and current[1:3] == (job.identity, job.job_id)
             and document.file_type == "pdf" and job.document.sha256_hex == sha256(document.raw_bytes).hexdigest())


def replay(access, job, record, reports):
    identity = job.identity
    payload = record.result.payload or {}
    analysis_id = record.result.analysis_id
    _require(record.job.job_id == job.job_id and record.job.identity == identity
             and payload.get("processing_id") == analysis_id
             and (payload.get("analysis") or {}).get("analysis_id") == analysis_id)
    with _transaction(access, identity) as (conn, now, period):
        row = _attempt(conn, identity, job.job_id, "delivered")
        _require(row["analysis_id"] == analysis_id and row["digest"] == job.document.sha256_hex)
        available = prepaid.remaining(conn, period)
    verify_result(reports, identity, analysis_id)
    current = reports.storage.read_canonical_candidate(analysis_id)
    if not current.get("updated_at") or current["updated_at"] != payload["analysis"].get("updated_at"):
        # The review is authoritative. Never present an older snapshot as current.
        raise Unavailable
    return {**payload, "quota_remaining": available}


def verify_result(reports, identity, analysis_id):
    reports.assert_convert_owner(analysis_id, "user", identity.identity_id)
    path = reports.get_convert_report_path(analysis_id, file_format="xlsx")
    if not path.is_file() or path.stat().st_size == 0:
        raise Unavailable


def stage_history(**kwargs):
    _execution.get()[3].update(kwargs)


def active():
    return _execution.get() is not None


def check_ocr_input(identity, raw_bytes):
    from io import BytesIO

    from app.application.parsers.pdf.reader import open_pdf_reader

    return check_pdf(identity, True, len(open_pdf_reader(BytesIO(raw_bytes)).pages), len(raw_bytes))


def authorize_ocr(raw_bytes, *, first_page=False, remote=False):
    """Covers the main read and each auxiliary request, including a hybrid fallback."""
    access, identity, job, _ = _execution.get()
    pages = 1 if first_page else check_ocr_input(identity, raw_bytes)
    with _transaction(access, identity) as (conn, now, period):
        _attempt(conn, identity, job, "running")
        policy = _policy(conn)
        extra = pages * policy["ocr_cost"]
        _fund(conn, period["subscription_id"], extra, policy)
        conn.execute("""UPDATE assisted_attempts SET ocr_calls=ocr_calls+1,ocr_pages=ocr_pages+%s,
            predicted=predicted+%s,updated_at=%s WHERE job_id=%s""", (pages, extra, now, job))
        call = uuid4().hex
        conn.execute("""INSERT INTO assisted_attempt_events(job_id,state,occurred_at,pages,cost,call_id)
            VALUES (%s,%s,%s,%s,%s,%s)""", (job, "ocr_remote" if remote else "ocr_local", now, pages, extra, call))
    return (pages, call) if remote else pages


def record_processing(access, job, analysis, expected_id):
    metrics = analysis.pdf_processing_metrics or {}
    count = metrics.get("page_count") if isinstance(metrics, dict) else getattr(metrics, "page_count", None)
    _require(analysis.analysis_id == expected_id)
    processed(access, job.identity, job.job_id, count, analysis.analysis_id)


def processed(access, identity, job, pages, analysis_id):
    with _transaction(access, identity) as (conn, now, _):
        row = _attempt(conn, identity, job, "running")
        _require(type(pages) is int and pages > 0 and pages == row["pages"] and analysis_id)
        conn.execute("""UPDATE assisted_attempts SET state='processed',processed=%s,analysis_id=%s,updated_at=%s
                        WHERE job_id=%s""", (pages, analysis_id, now, job))
        event(conn, job, now)


def debit(access, identity, job, pages):
    with _transaction(access, identity) as (conn, now, period):
        row = _attempt(conn, identity, job, "processed", "debited", "delivered")
        _require(row["processed"] == pages and type(pages) is int and pages > 0)
        if row["state"] == "processed":
            # An older reader can debit while unaware of a reservation.
            _require(prepaid.remaining(conn, period) >= 0)
            conn.execute("""INSERT INTO assisted_debits(subscription_id,operation_id,pages,occurred_at)
                            VALUES (%s,%s,%s,%s)""", (period["subscription_id"], job, pages, now))
            conn.execute("""UPDATE assisted_attempts SET state='debited',debited_at=%s,updated_at=%s
                            WHERE job_id=%s""", (now, now, job))
            event(conn, job, now)
        return prepaid.remaining(conn, period)


def deliver(access, identity, job, analysis_id, expires_at=None):
    with _transaction(access, identity) as (conn, now, _):
        row = _attempt(conn, identity, job, "debited", "delivered")
        _require(row["analysis_id"] == analysis_id)
        if row["state"] == "debited":
            until = datetime.fromisoformat(expires_at) if expires_at else None
            conn.execute("""UPDATE assisted_attempts SET state='delivered',delivered_at=%s,updated_at=%s,
                            result_until=%s WHERE job_id=%s""", (now, now, until, job))
            event(conn, job, now)


def _abort(conn, job, now, actor=None):
    row = conn.execute("""UPDATE assisted_attempts SET
        state=CASE WHEN state='debited' THEN 'compensated' ELSE 'released' END,
        compensated_at=CASE WHEN state='debited' THEN %s END,updated_at=%s,interrupted_by=%s
        WHERE job_id=%s AND state NOT IN ('delivered','released','compensated') RETURNING job_id""",
        (now, now, actor, job)).fetchone()
    if row:
        event(conn, job, now, actor=actor)


def release_unstarted(access, job, uid):
    # A duplicate executor must never abort a job that another executor claimed.
    with access._connect() as conn:
        lock(conn)
        if conn.execute("""SELECT 1 FROM assisted_attempts WHERE job_id=%s AND user_id=%s
                           AND state IN ('preparing','reserved') FOR UPDATE""", (job, uid)).fetchone():
            _abort(conn, job, access.now_provider())
            return True
    return False


def abort(access, job):
    with access._connect() as conn:
        lock(conn)
        _abort(conn, job, access.now_provider())


def compensate_loss(access, actor, job, reports):
    # An expired retention period or a transient storage error is not proof of loss.
    with access._connect() as conn:
        _require(conn.execute("SELECT 1 FROM users WHERE id=%s AND is_active AND is_admin", (actor,)).fetchone())
        row = conn.execute("SELECT * FROM assisted_attempts WHERE job_id=%s", (job,)).fetchone()
        _require(row and actor != row["user_id"] and row["delivered_at"])
    if row["state"] == "delivered":
        _require(row["result_until"] and access.now_provider() < row["result_until"])
        try:
            reports.assert_convert_owner(row["analysis_id"], "user", row["user_id"])
            reports.get_convert_report_path(row["analysis_id"], file_format="xlsx")
        except AnalysisNotFoundError:
            pass
        else:
            raise QuotaExceededError
    with access._connect() as conn:
        lock(conn)
        _require(conn.execute("SELECT 1 FROM users WHERE id=%s AND is_active AND is_admin FOR SHARE",
                              (actor,)).fetchone())
        now = access.now_provider()
        changed = conn.execute("""UPDATE assisted_attempts SET state='compensated',compensated_at=%s,
            updated_at=%s,interrupted_by=%s WHERE job_id=%s AND state='delivered' AND result_until>%s
            RETURNING job_id""", (now, now, actor, job, now)).fetchone()
        if changed:
            event(conn, job, now, actor=actor)
        result = conn.execute("SELECT job_id,state,actual FROM assisted_attempts WHERE job_id=%s", (job,)).fetchone()
        _require(result["state"] == "compensated")
        return result


def reconcile(access, actor, job, action, amount):
    """Manual recovery after verified interruption or independent cost evidence."""
    with access._connect() as conn:
        lock(conn)
        _require(conn.execute("SELECT 1 FROM users WHERE id=%s AND is_active AND is_admin FOR SHARE",
                              (actor,)).fetchone())
        row = conn.execute("SELECT * FROM assisted_attempts WHERE job_id=%s FOR UPDATE", (job,)).fetchone()
        _require(row and row["user_id"] != actor)
        now = access.now_provider()
        if action == "interrupt":
            _require(amount is None and row["state"] != "delivered")
            _abort(conn, job, now, actor)
        else:
            _require(action == "settle" and type(amount) is int and 0 <= amount < 2**63
                     and row["state"] in TERMINAL and row["actual"] in (None, amount))
            if row["actual"] is None:
                conn.execute("""UPDATE assisted_attempts SET actual=%s,settled_at=%s,settled_by=%s
                                WHERE job_id=%s""", (amount, now, actor, job))
                if amount > row["predicted"]:
                    conn.execute("UPDATE assisted_budget SET stop_sales=true,stop_operations=true")
                event(conn, job, now, action="settled", actor=actor)
        return conn.execute("SELECT job_id,state,actual FROM assisted_attempts WHERE job_id=%s", (job,)).fetchone()


def require_receipt(access, identity, analysis_id):
    if not analysis_id.strip().lower().startswith("an_paid_"):
        return
    if identity.identity_type == "user" and getattr(access, "_use_postgres", False) is True:
        with access._connect() as conn:
            if conn.execute("""SELECT 1 FROM assisted_attempts a JOIN users u ON u.id=a.user_id
                WHERE a.analysis_id=%s AND u.id=%s AND u.is_active AND a.state='delivered'""",
                (analysis_id, identity.identity_id)).fetchone():
                return
    raise AnalysisAccessDeniedError


def summary(conn, sub, *, admin):
    # Never put input digests, filenames, keys or document content in the receipt.
    result = {"receipts": conn.execute("""SELECT job_id,analysis_id,pages,delivered_at,result_until
        FROM assisted_attempts WHERE subscription_id=%s AND state='delivered'
        ORDER BY delivered_at DESC""", (sub,)).fetchall()}
    if admin:
        result.update(conn.execute("""SELECT count(*) AS attempts,coalesce(sum(predicted),0) AS predicted_cost,
            coalesce(sum(actual),0) AS confirmed_cost,
            coalesce(sum(predicted) FILTER (WHERE actual IS NULL
                AND state IN ('delivered','released','compensated')),0) AS uncertain_cost,
            coalesce(sum(predicted) FILTER (WHERE actual IS NULL
                AND state NOT IN ('delivered','released','compensated')),0) AS reserved_cost
            FROM assisted_attempts WHERE subscription_id=%s""", (sub,)).fetchone())
        risk = conn.execute("""SELECT p.amount,b.total_limit,b.stop_operations,b.stop_sales,
            b.projected_loss>=b.loss_limit AS loss_stop,
            (SELECT coalesce(sum(coalesce(actual,predicted)),0) FROM assisted_attempts) AS campaign_cost
            FROM assisted_orders o JOIN assisted_provisions p ON p.order_id=o.id
            CROSS JOIN assisted_budget b WHERE o.subscription_id=%s""", (sub,)).fetchone()
        if risk:
            load = result["reserved_cost"] + result["uncertain_cost"] + result["confirmed_cost"]
            result["exposure"] = {**risk, "alert": load*100 >= risk["amount"]*70
                                  or risk["campaign_cost"]*100 >= risk["total_limit"]*70}
        result["operations"] = conn.execute("""SELECT job_id,state,pages,processed,started_at,updated_at,
            ocr_calls,ocr_pages,predicted,actual,settled_at FROM assisted_attempts
            WHERE subscription_id=%s ORDER BY started_at DESC""", (sub,)).fetchall()
    return result
