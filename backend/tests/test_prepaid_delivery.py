"""Single-file conversions. No network provider, original documents or real payments."""
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256

import pytest
from test_assisted_offer import account, act, credit, prior_usage, race, reserve
from test_assisted_offer import setup as offer_setup
from test_canonical_movements_postgres import DSN

from app.application import assisted_offer as sale
from app.application import prepaid_delivery as delivery
from app.application.conversion.document_preflight_service import DocumentPreflightService
from app.application.conversion.identity import IdentityContext
from app.application.errors import FileTooLargeError, MaxPagesPerFileExceededError, QuotaExceededError
from app.application.prepaid import CODE, html_identity

pg = pytest.mark.skipif(not DSN, reason="Requires disposable local PostgreSQL")


def test_individual_result_retention_cannot_exceed_either_deadline(tmp_path):
    from datetime import datetime, timezone

    from app.adapters.conversion.filesystem_jobs import FilesystemConversionJobRepository
    from app.application.conversion.contracts.documents import ConversionDocumentReference
    from app.application.conversion.contracts.jobs import ConversionJobResultReference
    from app.application.conversion.conversion_job import ConversionJob

    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    repo = FilesystemConversionJobRepository(root_dir=tmp_path, clock=lambda: now, terminal_ttl_seconds=600)
    for ttl in (300, 1200):
        who = IdentityContext("user", "test", 1200, "pages", plan_code=CODE, prepaid_subscription_id="sub")
        ref = ConversionDocumentReference("doc_" + "b" * 24, "test.pdf", "pdf", 1, "a" * 64)
        job = ConversionJob.create(identity=who, document=ref, idempotency_key=str(ttl))
        repo.submit(job)
        repo.mark_running(job.job_id)
        expires = (now + timedelta(seconds=ttl)).isoformat()
        result = ConversionJobResultReference("an_paid_test", {"analysis": {"expires_at": expires}})
        repo.mark_completed(job.job_id, result=result)
        record = repo.get(job.job_id)
        assert record.result == result
        assert record.expires_at == now + timedelta(seconds=min(600, ttl))


def test_preflight_edges_and_unknown_counts():
    service = DocumentPreflightService()
    user = IdentityContext("user", "test", 1200, "pages", max_upload_size_bytes=10 << 20,
                           max_pages_per_file=100, max_pages_per_file_ocr=6, plan_code=CODE)
    for scanned, limit, size in [(True, 6, 5 << 20), (False, 250, 10 << 20)]:
        for pages in (6, 7, 10, 11, 250, 251):
            if pages <= limit:
                assert delivery.check_pdf(user, scanned, pages, size) == pages
                with pytest.raises(FileTooLargeError):
                    delivery.check_pdf(user, scanned, pages, size + 1)
            else:
                with pytest.raises(MaxPagesPerFileExceededError):
                    delivery.check_pdf(user, scanned, pages, size)
    for pages in (False, True, -1, 0, None, "1", 1.2):
        with pytest.raises(QuotaExceededError):
            delivery.check_pdf(user, None, pages, 500)
    assert service.resolve_ocr_max_pages_per_file(IdentityContext("user", "other", 10)) == 10


@pytest.fixture
def enabled_offer(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSISTED_OFFER_ENABLED", "true")
    yield from offer_setup.__wrapped__(tmp_path, monkeypatch)


def purchase(a, admin, holder, number=1):
    order = reserve(a, holder)
    credit(a, admin, order, bank_id=f"E{number:031d}")
    act(a, admin, order, "activate")
    return html_identity(a, a.resolve_identity(None, holder.token)), order


def book(a, who, key="one", pages=1):
    digest = sha256(key.encode()).hexdigest()
    ticket = delivery.prepare(a, who, key, digest)
    try:
        delivery.allocate(a, who, ticket, pages, digest)
    except Exception:
        delivery.abort(a, ticket.job_id)
        raise
    return ticket.job_id


def start(a, who, job, pages):
    with a._connect() as conn:
        digest = conn.execute("SELECT digest FROM assisted_attempts WHERE job_id=%s", (job,)).fetchone()["digest"]
    delivery.start(a, who, job, pages, digest)


@pg
def test_last_page_and_compensation_are_serialized(enabled_offer):
    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    prior_usage(a, who, 1199, "seed")
    jobs = race(lambda: book(a, who), lambda: book(a, who, "two"))
    assert jobs.count(None) == 1
    job = next(j for j in jobs if j)
    assert a.get_remaining_quota(who) == 0
    assert sale.status(a, holder.user_id, order)["reserved_pages"] == 1
    with pytest.raises(QuotaExceededError):
        start(a, replace(who, identity_id=admin), job, 1)
    start(a, who, job, 1)
    with pytest.raises(QuotaExceededError):
        start(a, who, job, 1)
    delivery.processed(a, who, job, 1, "an_paid_example")
    assert a.consume_quota(who, consumed_units=1, idempotency_key=job) == 0
    race(lambda: delivery.abort(a, job), lambda: delivery.abort(a, job))
    status = sale.status(a, holder.user_id, order)
    assert status["available_pages"] == status["compensated_pages"] == status["processed_pages"] == 1
    assert status["reserved_pages"] == 0 and status["debited_pages"] == 1200
    with pytest.raises(QuotaExceededError):
        a.consume_quota(who, consumed_units=1, idempotency_key=job)
    assert sale.status(a, admin, order, admin=True)["uncertain_cost"] > 0


@pg
def test_last_budget_and_cost_evidence(enabled_offer, monkeypatch):
    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    other = account(a, "second")
    monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", other.user_id)
    second, second_order = purchase(a, admin, other, 2)
    with a.db.connect() as conn:
        conn.execute("UPDATE assisted_budget SET total_limit=attempt_cost+page_cost")
    jobs = race(lambda: book(a, who), lambda: book(a, second))
    assert jobs.count(None) == 1
    job = next(j for j in jobs if j)
    order = order if jobs[0] else second_order
    delivery.abort(a, job)
    with pytest.raises(QuotaExceededError):
        book(a, who, "other")
    before = sale.status(a, admin, order, admin=True)
    assert before["uncertain_cost"] > 0
    for _ in range(2):
        delivery.reconcile(a, admin, job, "settle", 1)
    assert sale.status(a, admin, order, admin=True)["confirmed_cost"] == 1
    with pytest.raises(QuotaExceededError):
        delivery.reconcile(a, admin, job, "settle", 0)


@pg
def test_expiry_and_revocation_fence_attempts(enabled_offer):
    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    job = book(a, who)
    act(a, admin, order, "cancel", reason="withdrawal")
    start(a, who, job, 1)
    clock[0] += timedelta(days=30)
    with pytest.raises(QuotaExceededError):
        delivery.processed(a, who, job, 1, "an_paid_stale")
    delivery.reconcile(a, admin, job, "interrupt", None)
    assert sale.status(a, holder.user_id, order)["available_pages"] == 0
    with pytest.raises(QuotaExceededError):
        book(a, who, "stale")


@pg
def test_transactions_fail_closed_and_events_are_atomic(enabled_offer, monkeypatch):
    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    original = delivery.event

    def interrupt(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("synthetic transaction rollback")

    def fail(op):
        with monkeypatch.context() as m, pytest.raises(RuntimeError):
            m.setattr(delivery, "event", interrupt)
            op()

    def snapshot():
        data = sale.status(a, holder.user_id, order)
        assert data["available_pages"] + data["reserved_pages"] + data["debited_pages"] - data["compensated_pages"] == 1200
        return data

    def description():
        return sale.status(a, admin, order, admin=True)["operations"][0]["state"]

    fail(lambda: book(a, who, "never"))
    assert snapshot()["available_pages"] == 1200
    ticket = delivery.prepare(a, who, "key", "a" * 64)
    job = ticket.job_id
    steps = [
        ("preparing", lambda: delivery.allocate(a, who, ticket, 2, "a" * 64)),
        ("reserved", lambda: delivery.start(a, who, job, 2, "a" * 64)),
        ("running", lambda: delivery.processed(a, who, job, 2, "an_paid_test")),
        ("processed", lambda: a.consume_quota(who, consumed_units=2, idempotency_key=job)),
        ("debited", lambda: delivery.deliver(a, who, job, "an_paid_test")),
    ]
    for expected, operation in steps:
        fail(operation)
        assert description() == expected
        snapshot()
        operation()
        snapshot()
    assert snapshot()["available_pages"] == 1198
    assert a.consume_quota(who, consumed_units=2, idempotency_key=job) == 1198
    assert delivery.prepare(a, who, "key", "a" * 64).replay
    with pytest.raises(QuotaExceededError):
        delivery.prepare(a, who, "key", "b" * 64)
    delivery.abort(a, job)
    assert description() == "delivered"
    assert len(snapshot()["receipts"]) == 1
    with pytest.raises(QuotaExceededError):
        delivery.reconcile(a, admin, job, "interrupt", None)
    fail(lambda: delivery.reconcile(a, admin, job, "settle", 6))
    assert sale.status(a, admin, order, admin=True)["confirmed_cost"] == 0
    delivery.reconcile(a, admin, job, "settle", 6)
    assert sale.status(a, admin, order, admin=True)["confirmed_cost"] == 6


@pg
def test_mixed_writer_and_uncertain_execution(enabled_offer):
    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    job = book(a, who)
    start(a, who, job, 1)
    with pytest.raises(QuotaExceededError):
        delivery.processed(a, who, job, 2, "an_paid_too_many")
    delivery.processed(a, who, job, 1, "an_paid_one")
    prior_usage(a, who, 1200, "older-reader")
    with pytest.raises(QuotaExceededError):
        a.consume_quota(who, idempotency_key=job)
    for _ in range(2):
        delivery.reconcile(a, admin, job, "interrupt", None)
    assert a.get_remaining_quota(who) == 0
    assert sale.status(a, holder.user_id, order)["compensated_pages"] == 0


@pg
def test_recovery_uses_the_correct_period_even_after_expiry(enabled_offer):
    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    job = book(a, who)
    start(a, who, job, 1)
    delivery.processed(a, who, job, 1, "an_paid_x")
    a.consume_quota(who, idempotency_key=job)
    clock[0] += timedelta(days=30)
    free = a.resolve_identity(None, a.create_user_session(user_id=holder.user_id).access_token)
    with pytest.raises(QuotaExceededError):
        delivery.prepare(a, free, "one", sha256(b"one").hexdigest())
    with pytest.raises(QuotaExceededError):
        delivery.deliver(a, who, job, "an_paid_x")
    delivery.reconcile(a, admin, job, "interrupt", None)
    assert sale.status(a, holder.user_id, order)["compensated_pages"] == 1
    assert a.get_remaining_quota(free) == free.quota_limit


@pg
def test_ocr_and_auxiliary_call_cannot_escape_budget(enabled_offer, monkeypatch):
    from app.application import textract_gateway as gateway
    from app.application.conversion.contracts.documents import ConversionDocumentReference
    from app.application.conversion.conversion_job import ConversionJob
    from app.application.conversion.uploaded_document import ingest_uploaded_document
    from app.application.errors import InvalidFileContentError
    from tests.test_followup_conversion_recovery import btg_native

    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    document = ingest_uploaded_document("test.pdf", btg_native())
    ref = ConversionDocumentReference.from_document(document, storage_key="local")
    ticket = delivery.prepare(a, who, "ocr", ref.sha256_hex)
    delivery.allocate(a, who, ticket, 1, ref.sha256_hex)
    job = ConversionJob.create(job_id=ticket.job_id, document=ref, identity=who, estimated_pages_count=1)
    monkeypatch.setenv("TEXTRACT_MODE", "analysis")
    with pytest.raises(QuotaExceededError), delivery.execution(a, replace(job, ocr_mode="pro")):
        pytest.fail("advanced processing was admitted")
    with a._connect() as conn:
        conn.execute("UPDATE assisted_budget SET total_limit=attempt_cost+page_cost+ocr_cost")
    calls = []

    def fake():
        calls.append(1)
        raise TimeoutError

    monkeypatch.setattr(gateway, "_load_boto3", fake)
    with pytest.raises(QuotaExceededError), delivery.execution(a, job):
        reader = gateway.TextractGateway(bucket="unused")
        assert reader.mode == "text"
        with pytest.raises(TimeoutError):
            reader.analyze_pdf(raw_bytes=document.raw_bytes)
        with pytest.raises(InvalidFileContentError):
            monkeypatch.setattr(gateway, "_get_textract_result_page", lambda **kw: {"JobStatus": "PARTIAL_SUCCESS"})
            gateway._fetch_textract_result(textract_client=None, job_id="fake", mode="text")
        reader.analyze_pdf(raw_bytes=document.raw_bytes)
    assert calls == [1] and gateway.TextractGateway(bucket="unused").mode == "analysis"
    result = sale.status(a, admin, order, admin=True)
    assert result["uncertain_cost"] == 10 and result["operations"][0]["ocr_calls"] == 1
    assert result["reserved_pages"] == result["debited_pages"] == 0


def test_queue_never_loads_or_resumes_individual_source():
    from types import SimpleNamespace

    from app.application.conversion.contracts.jobs import ConversionJobStatus
    from app.workers.conversion_lambda import ConversionLambdaProcessor

    job = SimpleNamespace(batch_id="test", identity=IdentityContext("user", "u", 10, plan_code=CODE))
    record = SimpleNamespace(job=job, status=ConversionJobStatus.QUEUED)
    worker = ConversionLambdaProcessor(repository=SimpleNamespace(get=lambda _: record),
                                       document_store=None, pipeline=None)
    for delivery_count in (1, 2, 5):
        with pytest.raises(ValueError, match="not eligible"):
            worker.process(job_id="id", expected_batch_id="test", receive_count=delivery_count,
                           trace_id="test", lease_owner="synthetic")


@pg
@pytest.mark.real_http
def test_http_faults_delivery_replay_and_isolation(enabled_offer, tmp_path, monkeypatch):
    from app.adapters.conversion.document_store import FilesystemConversionDocumentStore
    from app.adapters.conversion.filesystem_jobs import FilesystemConversionJobRepository
    from app.application.conversion import document_conversion_pipeline as pipeline
    from app.application.errors import AnalysisNotFoundError
    from app.dependencies import (
        get_access_control_service,
        get_conversion_document_store,
        get_conversion_job_repository,
        get_report_service,
    )
    from app.main import app
    from app.routers import upload
    from app.routers.access_control_common import SESSION_ACCESS_COOKIE_NAME
    from tests.http_runtime import LoopbackClient, serve_http
    from tests.test_followup_conversion_recovery import btg_native

    a, admin, holder, clock = enabled_offer
    guest = account(a, "other")
    who, order = purchase(a, admin, holder)
    repo = FilesystemConversionJobRepository(root_dir=tmp_path / "jobs")
    sources = FilesystemConversionDocumentStore(root_dir=tmp_path / "sources")
    monkeypatch.setitem(app.dependency_overrides, get_conversion_document_store, lambda: sources)
    reports = get_report_service()
    monkeypatch.setattr(reports.storage, "now_provider", a.now_provider)
    monkeypatch.setitem(app.dependency_overrides, get_access_control_service, lambda: a)
    monkeypatch.setitem(app.dependency_overrides, get_conversion_job_repository, lambda: repo)
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    headers = {"Authorization": "Bearer " + holder.token}
    cookie = {"Cookie": f"{SESSION_ACCESS_COOKIE_NAME}={a.create_user_session(user_id=holder.user_id).access_token}"}
    operator = {"Authorization": "Bearer " + a.create_user_session(user_id=admin).access_token, "X-OFX-Order": "web"}
    files = {"file": ("test.pdf", btg_native(), "application/pdf")}

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic unavailable")

    def status():
        return sale.status(a, admin, order, admin=True)

    with serve_http(app) as url, LoopbackClient(base_url=url, timeout=30) as c:
        def post(key):
            return c.post("/convert", headers={**headers, "Idempotency-Key": key}, files=files)

        # Inject errors on both sides of external writes. In particular a successful
        # write followed by a lost response is not evidence of a successful delivery.
        def interrupted(call, after):
            def wrapper(*args, **kwargs):
                if after:
                    call(*args, **kwargs)
                fail()
            return wrapper

        for target, method in ((sources, "store"), (repo, "submit"), (sources, "load"),
                               (pipeline, "persist_conversion_result")):
            for after in (False, True):
                with monkeypatch.context() as m:
                    m.setattr(target, method, interrupted(getattr(target, method), after))
                    assert post(f"{method}-{after}").status_code == 500
                state = status()
                assert state["available_pages"] == 1200
                assert state["debited_pages"] == state["reserved_pages"] == 0
                assert state["uncertain_cost"] > 0 and not state["receipts"]
                assert all(op["state"] == "released" for op in state["operations"])
        assert status()["processed_pages"] == 2
        captured = []
        original = reports.set_convert_owner

        def after_owner(**kwargs):
            original(**kwargs)
            captured.append(kwargs["analysis_id"])
            fail()

        for i, (target, method, fault) in enumerate((
            (reports, "set_convert_owner", after_owner),
            (repo, "mark_completed", fail),
            (delivery, "deliver", fail),
        )):
            with monkeypatch.context() as m:
                m.setattr(target, method, fault)
                assert post(f"failure-{i}").status_code == 500
            assert status()["compensated_pages"] == status()["debited_pages"] == i + 1
            assert status()["available_pages"] == 1200
        assert c.get("/report/" + captured[0], headers=headers).status_code == 403
        assert c.head("/convert-report/" + captured[0], headers=cookie).status_code == 404
        assert c.get("/convert-report/" + captured[0], headers=headers).status_code in (403, 404)
        with monkeypatch.context() as m:
            m.setattr(a, "record_user_conversion", fail)
            result = post("ok")
            assert result.status_code == 200, result.text[:200]
            analysis = result.json()["processing_id"]
            m.setattr(upload, "_inspect_pdf_scan_likely_from_path", fail)
            assert post("ok").json() == result.json()
        assert status()["available_pages"] == 1199 and len(status()["receipts"]) == 1
        assert c.head("/convert-report/" + analysis, headers=cookie).status_code == 204
        for fmt in ("ofx", "csv", "xlsx"):
            path = f"/convert-report/{analysis}?format={fmt}"
            assert c.get(path, headers=headers).status_code == 200
            assert c.get(path, headers={"Authorization": "Bearer " + guest.token}).status_code in (403, 404)
        with monkeypatch.context() as m:
            read = reports.storage.read_canonical_candidate
            m.setattr(reports.storage, "read_canonical_candidate",
                      lambda item: {**read(item), "updated_at": "later-revision"})
            assert post("ok").status_code == 409
        assert status()["available_pages"] == 1199
        job = status()["receipts"][0]["job_id"]
        uri = "/admin/assisted-attempts/" + job
        data = {"action": "lost", "verified": True}
        assert clock[0] < status()["receipts"][0]["result_until"]
        assert c.post(uri, headers=operator, json=data).status_code == 409

        def missing(*args, **kwargs):
            raise AnalysisNotFoundError

        with monkeypatch.context() as m:
            m.setattr(reports, "assert_convert_owner", missing)
            for _ in range(2):
                assert c.post(uri, headers=operator, json=data).json()["state"] == "compensated"
        assert status()["compensated_pages"] == 4
        # Lose the commit acknowledgement, then repeat from a new HTTP request.
        with monkeypatch.context() as m:
            m.setattr(delivery, "deliver", interrupted(delivery.deliver, True))
            assert post("uncertain").status_code == 500
        prior = status()
        assert prior["available_pages"] == 1199 and len(prior["receipts"]) == 1
        actual = post("uncertain")
        assert actual.status_code == 200
        assert actual.json()["processing_id"] == prior["receipts"][0]["analysis_id"]
        assert status()["operations"] == prior["operations"]
        assert c.head("/convert-report/" + analysis, headers=cookie).status_code == 404


@pg
def test_ten_holders_for_thirty_days_and_projected_loss(enabled_offer, monkeypatch):
    a, admin, holder, clock = enabled_offer
    users = [holder, *(account(a, f"daily{i}") for i in range(9))]
    monkeypatch.setenv("ASSISTED_OFFER_HOLDERS", ",".join(u.user_id for u in users))
    with a._connect() as conn:
        conn.execute("UPDATE assisted_budget SET projected_loss=loss_limit")
    with pytest.raises(sale.Conflict):
        reserve(a, holder)
    with a._connect() as conn:
        conn.execute("UPDATE assisted_budget SET projected_loss=0,total_limit=holder_limit*10")
    periods = [purchase(a, admin, u, i + 1) for i, u in enumerate(users)]
    for day in range(30):
        for index, (who, order) in enumerate(periods):
            key = f"day-{day}"
            job = book(a, who, key, pages=40)
            start(a, who, job, 40)
            name = f"an_paid_{index}_{day}"
            delivery.processed(a, who, job, 40, name)
            expected = 1200 - (day + 1) * 40
            assert a.consume_quota(who, consumed_units=40, idempotency_key=job) == expected
            delivery.deliver(a, who, job, name)
            delivery.reconcile(a, admin, job, "settle", 80)
            assert a.get_remaining_quota(who) == expected
        clock[0] += timedelta(days=1)
    for who, order in periods:
        with pytest.raises(QuotaExceededError):
            book(a, who, "expired")
        data = sale.status(a, admin, order, admin=True)
        assert data["state"] == "expired" and len(data["receipts"]) == 30
        assert data["debited_pages"] == data["processed_pages"] == 1200
        assert data["reserved_pages"] == data["available_pages"] == data["compensated_pages"] == 0
        assert data["confirmed_cost"] == 2400 and data["uncertain_cost"] == 0


@pg
def test_interruption_budget_stop_and_reconciliation(enabled_offer):
    a, admin, holder, clock = enabled_offer
    who, order = purchase(a, admin, holder)
    job = book(a, who)
    with a._connect() as conn:
        conn.execute("UPDATE assisted_budget SET stop_operations=true")
    with pytest.raises(delivery.Unavailable):
        start(a, who, job, 1)
    assert delivery.release_unstarted(a, job, who.identity_id)
    assert not delivery.release_unstarted(a, job, who.identity_id)
    assert a.get_remaining_quota(who) == 1200
    with pytest.raises(QuotaExceededError):
        delivery.reconcile(a, holder.user_id, job, "settle", 5)
    with a._connect() as conn:
        conn.execute("UPDATE assisted_budget SET stop_operations=false")
    delivery.reconcile(a, admin, job, "settle", 1000)
    with pytest.raises(delivery.Unavailable):
        book(a, who, "another")
    assert sale.status(a, admin, order, admin=True)["confirmed_cost"] == 1000


def test_pdfium_cannot_render_an_extra_page_after_preflight(monkeypatch):
    import sys
    from types import SimpleNamespace

    from app.application import pdf_ocr
    from app.application.errors import InvalidFileContentError

    class Renderer:
        def __len__(self):
            return 7

        def __getitem__(self, index):
            pytest.fail("render started before checking the authorization")

    monkeypatch.setitem(sys.modules, "pypdfium2", SimpleNamespace(PdfDocument=lambda _: Renderer()))
    monkeypatch.setitem(sys.modules, "pytesseract", SimpleNamespace())
    monkeypatch.setattr(pdf_ocr, "_configure_tesseract_command", lambda _: None)
    monkeypatch.setattr(delivery, "active", lambda: True)
    monkeypatch.setattr(delivery, "authorize_ocr", lambda *args, **kw: 6)
    monkeypatch.setenv("PDF_OCR_MAX_PAGES", "12")
    monkeypatch.setenv("PDF_OCR_ENGINE", "tesseract")
    monkeypatch.setenv("PDF_OCR_ENABLED", "true")
    with pytest.raises(InvalidFileContentError, match="quantidade"):
        pdf_ocr.extract_pdf_page_texts_with_ocr(b"simulated reader disagreement")


@pg
def test_closed_admissions_unfunded_policy_and_assisted_retry(enabled_offer):
    a, admin, holder, clock = enabled_offer
    with a._connect() as conn:
        conn.execute("UPDATE assisted_budget SET holder_limit=1")
    with pytest.raises(sale.Conflict):
        reserve(a, holder)
    with a._connect() as conn:
        conn.execute("UPDATE assisted_budget SET holder_limit=12000")
    who, order = purchase(a, admin, holder)
    one = delivery.prepare(a, who, None, "a"*64)
    delivery.abort(a, one.job_id)
    with pytest.raises(delivery.Unavailable):
        delivery.prepare(a, who, None, "a"*64)
    delivery.reconcile(a, admin, one.job_id, "settle", 2)
    second = delivery.prepare(a, who, None, "a"*64)
    assert second.job_id != one.job_id
    delivery.allocate(a, who, second, 1, "a"*64)
    act(a, admin, order, "refund", reason="withdrawal", refund_id="R"*18, reconciled=True)
    with pytest.raises(QuotaExceededError):
        delivery.start(a, who, second.job_id, 1, "a"*64)
    assert delivery.release_unstarted(a, second.job_id, who.identity_id)
    data = sale.status(a, admin, order, admin=True)
    assert data["confirmed_cost"] == 2 and data["uncertain_cost"] == 5
    assert data["reserved_pages"] == data["available_pages"] == 0


def test_real_mixed_pdf_rechecks_ocr_after_text_triage():
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from test_image_statement_print_wrapper import printed_image_pdf

    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf

    user = IdentityContext("user", "test", 1200, "pages", max_upload_size_bytes=10 << 20,
                           max_pages_per_file=100, max_pages_per_file_ocr=6, plan_code=CODE)
    text = generate_native_text_pdf((("Extrato fictício com texto suficiente para leitura da primeira página.",),))
    image = PdfReader(BytesIO(printed_image_pdf())).pages[0]
    writer = PdfWriter()
    writer.add_page(PdfReader(BytesIO(text)).pages[0])
    for _ in range(5):
        writer.add_page(image)
    six = BytesIO()
    writer.write(six)
    assert delivery.check_ocr_input(user, six.getvalue()) == 6
    writer.add_page(image)
    seven = BytesIO()
    writer.write(seven)
    raw = seven.getvalue()
    info = DocumentPreflightService().inspect_raw_bytes(filename="mixed.pdf", raw_bytes=raw)
    assert info.estimated_pages_count == 7
    with pytest.raises(MaxPagesPerFileExceededError):
        delivery.check_ocr_input(user, raw)
    # Include exact byte limits in a syntactically valid PDF with a padded comment.
    for size in (5 << 20, (5 << 20) + 1):
        original = six.getvalue()
        start = original.rindex(b"startxref")
        payload = original[:start] + b"%" + b" " * (size - len(original) - 2) + b"\n" + original[start:]
        assert len(payload) == size
        if size == 5 << 20:
            assert delivery.check_ocr_input(user, payload) == 6
        else:
            with pytest.raises(FileTooLargeError):
                delivery.check_ocr_input(user, payload)
