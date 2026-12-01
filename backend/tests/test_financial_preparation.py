"""Acceptance is separate from SQL persistence, including retries and stale review."""
import pytest

from app.application.financial_preparation import acceptance_blockers, acceptance_fingerprint


def candidate(**changes):
    return dict(analysis_id="a", version=2, state="prepared", reviewed=True,
                client_id="c", currency="BRL", movements=[dict(id="m", version=1,
                account_id="account", date="2026-11-01", amount="10.00")], **changes)


def test_preparation_requires_current_review_and_unambiguous_destination():
    row = candidate()
    assert acceptance_blockers(row) == []
    row["reviewed"] = False
    assert "review_required" in acceptance_blockers(row)
    row["movements"][0]["account_id"] = None
    assert "destination_required" in acceptance_blockers(row)


@pytest.mark.parametrize("state", ["accepted", "legacy_accepted"])
def test_financial_aggregate_is_not_a_preparation(state):
    row = candidate()
    row["state"] = state
    assert "already_accepted" in acceptance_blockers(row)


def test_fingerprint_includes_financial_destination_revision_and_review_version():
    row = candidate()
    before = acceptance_fingerprint([row], [{"id": "other", "version": 1}])
    assert before != acceptance_fingerprint([row], [{"id": "other", "version": 2}])
    row["version"] += 1
    assert before != acceptance_fingerprint([row], [{"id": "other", "version": 1}])


def test_ambiguous_overlap_blocks_only_acceptance():
    row = candidate(overlap=True)
    assert acceptance_blockers(row) == ["ambiguous_overlap"]
    assert row["movements"][0]["amount"] == "10.00"
