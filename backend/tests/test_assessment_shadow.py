"""Only synthetic data. The recorder must never become part of a financial result."""
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from threading import Barrier

import pytest

from app.application import assessment_shadow as shadow
from app.application import conversion_assessment
from app.assessment_report import summarize
from tests.fixtures.accounts_payable_pdf import accounts_payable_pdf
from tests.test_conversion_assessment import positions
from tests.test_conversion_lambda_worker import FakeDocumentStore, SuccessfulPipeline, _event, _queued_repository
from tests.test_grouped_balance_controls import analyze, variant
from tests.test_review_balances import change, review


@pytest.fixture
def events(monkeypatch):
    monkeypatch.setenv("CONVERSION_ASSESSMENT_SHADOW", "1")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    lines = []
    monkeypatch.setattr(shadow, "_write", lines.append)
    return lines


def observe(data, product="free"):
    with shadow.observation(product):
        shadow.capture(data)


def event(line):
    return json.loads(line.removeprefix(shadow.PREFIX))


def test_bounded_projection_and_independent_intervals(events):
    data = positions()
    data["report_transactions"][1]["warning_types"] = ["amount_sign_from_printed_balances"]
    data["pdf_processing_metrics"].update(confidence_band="SECRET", export_recommendation_reason="SECRET")
    data["document_parts"][0]["opening_inferred_from"] = "SECRET"
    data.update(upload_filename="SECRET", bank_code="SECRET", updated_at="SECRET")
    observe(data, "SECRET")
    assert "SECRET" not in events[0] and "r1" not in events[0] and "7000" not in events[0]
    row = event(events[0])
    assert row["product"] == row["confidence"] == "unknown"
    assert row["opening"] == ["calculated"] and row["inference"] == ["opening", "sign"]
    assert row["interval"] == ["dependent", "supported"]
    assert row["review"] == "required" and "other" in row["reasons"]
    assert row["v3"] == "review" and "parser_missing" in row["v3_reasons"]
    observe(positions())
    assert event(events[-1])["review"] == "caveat"


def test_missing_partial_and_inapplicable_are_distinct(events):
    data = positions()
    data.pop("ofx_evidence")
    observe(data)
    assert event(events[-1])["outcome"] == "inconclusive"
    assert "missing_provenance" in event(events[-1])["reasons"]
    data = positions()
    data["pdf_processing_metrics"].update(partial_statement=1)
    observe(data)
    assert event(events[-1])["coverage"] == "partial"
    observe(asdict(analyze(accounts_payable_pdf())))
    row = event(events[-1])
    assert row["controls"] == ["not_applicable"] and row["ofx"] == ["blocked"]
    assert row["currency"] == ["unknown"] and row["review"] == "none"
    observe(asdict(analyze(variant(closing="1.334,99"))))
    assert event(events[-1])["controls"] == ["contradictory"]
    assert {"balance_difference", "printed_summary_balance_mismatch"} <= set(event(events[-1])["reasons"])
    observe(asdict(analyze(variant(None))))
    assert "opening_inferred_from_closing" in event(events[-1])["reasons"]
    assert event(events[-1])["basis"] == ["closing"]


def test_partial_controls_and_currency_conflict_stay_visible_together(events):
    from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
    from tests.test_multi_period_statements import bb_month

    pages = bb_month(1) + bb_month(3, opening=1030)
    data = asdict(analyze(generate_native_text_pdf(tuple(p.splitlines() for p in pages))))
    for facts, unit in zip(data["ofx_evidence"]["blocks"].values(), ("USD", "BRL"), strict=True):
        facts["currencies"] = [unit]
    observe(data)
    result = event(events[0])
    assert {"coverage_gap", "currency_conflict"} <= set(result["reasons"])
    assert result["coverage"] == "discontinuous" and result["ofx"] == ["blocked"]
    assert result["review"] == "required" and result["controls"] == ["supported"]
    assert "USD" not in events[0] and "BRL" not in events[0]


def test_isolation_failures_and_rollback(events, monkeypatch):
    def fail(data):
        data.clear()
        raise RuntimeError("SECRET")

    original = positions()
    before = deepcopy(original)
    monkeypatch.setattr(conversion_assessment, "assess_snapshot", fail)
    observe(original)
    assert before == original and event(events[0])["outcome"] == "failed" and "SECRET" not in events[0]
    with pytest.raises(ValueError, match="financial"):
        with shadow.observation("free"):
            shadow.capture(original)
            raise ValueError("financial")
    with shadow.observation("pro"):
        pass
    assert len(events) == 2 and event(events[-1])["outcome"] == "missing"
    observe(dict(original, report_transactions=[{}] * (shadow.MAX_ROWS + 1)))
    assert event(events[-1])["outcome"] == "oversize"
    monkeypatch.setenv("CONVERSION_ASSESSMENT_SHADOW", "true")
    observe(original)
    assert len(events) == 3


def test_simultaneous_conversions_never_share_data(events):
    barrier = Barrier(2)

    def run(product):
        with shadow.observation(product):
            shadow.capture(positions() if product == "pro" else dict(positions(), ofx_evidence=None))
            barrier.wait(timeout=5)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run, ["free", "pro"]))
    assert {event(line)["product"]: event(line)["outcome"] for line in events} == {"free": "inconclusive", "pro": "assessed"}


def test_worker_emits_only_after_commit_even_on_retry_and_redelivery(events, monkeypatch):
    from app.workers.conversion_lambda import ConversionLambdaProcessor, handle_sqs_event

    class Pipeline(SuccessfulPipeline):
        def run_job(self, **kwargs):
            shadow.capture(positions())
            return super().run_job(**kwargs)

    repo, job = _queued_repository(product="pro")
    commit = repo.mark_completed

    def unavailable(*args, **kwargs):
        raise TimeoutError("SECRET")

    processor = ConversionLambdaProcessor(repository=repo, document_store=FakeDocumentStore(), pipeline=Pipeline())
    monkeypatch.setattr(repo, "mark_completed", unavailable)
    assert handle_sqs_event(_event(job.job_id), processor=processor, request_id="first")["batchItemFailures"]
    assert not events
    monkeypatch.setattr(repo, "mark_completed", commit)
    for attempt in (2, 3):
        assert not handle_sqs_event(_event(job.job_id, receive_count=attempt), processor=processor, request_id="next")["batchItemFailures"]
    assert len(events) == 1 and event(events[0])["product"] == "pro"


def test_missing_report_never_scores_a_preview_and_large_input_is_released(events):
    observe(dict(positions(), report_transactions=[], preview_transactions=positions()["report_transactions"]))
    assert event(events[-1])["outcome"] == "missing"
    with shadow.observation("free"):
        shadow.capture(dict(positions(), document_parts=[{}] * (shadow.MAX_ROWS + 1)))
        assert shadow._pending.get().snapshot is None
    assert event(events[-1])["outcome"] == "oversize"


def test_report_does_not_echo_untrusted_labels_or_merge_versions(events):
    data = positions()
    data.update(layout_inference_name="synthetic", layout_inference_confidence=.95)
    data["pdf_processing_metrics"].update(selected_parser="synthetic", partial_statement=1)
    observe(data)
    data["layout_inference_confidence"] = .949
    observe(data)
    with shadow.observation("free", revision=True):
        shadow.capture(data, edits=[{"action": "restore"}])
    for patch in (dict(schema=2), dict(schema=True), dict(schema=1.0), dict(reasons=["SECRET"]), dict(product=["SECRET"]),
                  dict(private="SECRET")):
        events.append(shadow.PREFIX + json.dumps(dict(event(events[0]), **patch)))
    report = summarize([*events, "unrelated", shadow.PREFIX + "{"], eligible=3)
    assert report["rejected"] == 7 and "SECRET" not in json.dumps(report)
    assert report["initial_gap"] == 1 and report["initial_evaluated"] == 2
    group = report["groups"]["free/initial"]
    assert group["transition/assessed/clean/required/reasons/partial_statement"] == 1
    assert group["transition/assessed/review/required/v3_reasons/layout_confidence_below_95"] == 1
    assert report["groups"]["free/restore"]["observed"] == 1
    assert summarize([])["initial_gap"] is None


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_real_http_versions_replay_and_sink_failure(events, tmp_path, pro, monkeypatch):
    with review(tmp_path, variant(), pro, pro_endpoint=True) as (initial, save, export, reopen):
        assert event(events[0])["product"] == ("pro" if pro else "free")
        first = initial["preview_transactions"][0]
        original = reopen()
        ofx = export("ofx")
        options = dict(operation_id="once", expected_updated_at=original["updated_at"])
        edited = save([change(first)], **options)
        assert edited == save([change(first)], **options)
        assert edited["statement_balance_check"]["difference"] == -1
        save([change(first, 350.50, action="restore")])
        assert export("ofx") == ofx
        assert [event(line)["phase"] for line in events] == ["initial", "edit", "restore"]
        assert event(events[1])["product"] == ("pro" if pro else "unknown")
        assert "balance_difference" in event(events[1])["reasons"]
        assert "balance_difference" not in event(events[2])["reasons"]
        assert "shadow" not in json.dumps([initial, edited, reopen()])

        def broken_sink(line):
            raise OSError("SECRET")

        monkeypatch.setattr(shadow, "_write", broken_sink)
        assert save([change(first)])["statement_balance_check"]["difference"] == -1
        assert reopen()["report_transactions"][0]["amount"] == 351.50
