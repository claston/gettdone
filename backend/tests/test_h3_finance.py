"""Small mandatory controls. Known failures live in the explicit diagnostic command."""

from dataclasses import asdict, replace

import pytest

from tests.h3_finance import preflight
from tests.h3_finance.__main__ import encode, restore, select
from tests.h3_finance.cases import CASES, Scenario, build
from tests.h3_finance.oracle import CATALOG, Observation, judge


def test_catalog_is_reachable():
    assert {code for case in CASES for code in build(case).properties} == set(CATALOG)
    assert len(CATALOG) == 20
    assert len({case.name for case in CASES}) == len(CASES)


def test_invalid_synthetic_input_is_not_a_product_failure():
    with pytest.raises(ValueError):
        build(Scenario("posted", cents=0))


def test_oracle_catches_association_and_compensating_losses():
    doc = build(Scenario("pair"))
    a, b = doc.expected
    swapped = (replace(a, ref=b.ref), replace(b, ref=a.ref))
    assert judge(doc, Observation(swapped, swapped)).result == "divergence"
    assert judge(doc, Observation((), doc.expected)).failed >= {"PF10", "PF13", "PF20"}
    lost_before_read = judge(doc, Observation((), ()))
    assert "PF20" in lost_before_read.failed
    assert "PF13" in lost_before_read.unknown


def test_refusal_and_ambiguity_are_distinct():
    refusal = Observation(blocked=True)
    assert judge(build(Scenario("posted")), refusal).result == "over_refusal"
    assert judge(build(Scenario("question")), refusal).result == "held"
    assert judge(build(Scenario("question")), Observation()).result == "unresolved"
    assert judge(build(Scenario("sale", "pdf")), refusal).result == "justified"


def test_selection_and_replay_keep_the_contract():
    selected = select("quick", "PF16", "backend/app/application/parsers/csv.py")
    assert selected and {s.fmt for s in selected} == {"csv"}
    assert not select("quick", "PF07")
    assert select("diagnose", "PF07")
    for case in CASES:
        record = dict(case=asdict(case), expected=asdict(build(case)))
        assert restore(encode(record)) == case
        with pytest.raises(ValueError, match="contract changed"):
            restore(encode(dict(record, expected={})))


def test_wrong_pdf_pin_stops_preflight(monkeypatch):
    monkeypatch.chdir(preflight.BACKEND)
    monkeypatch.setattr(preflight.sys, "prefix", "synthetic-venv")
    monkeypatch.setattr(preflight.sys, "version_info", (3, 12))
    original = preflight.version
    monkeypatch.setattr(preflight, "version", lambda name: "7.1.0" if name == "pypdf" else original(name))
    with pytest.raises(RuntimeError, match="pypdf.*7.1.0"):
        preflight.check_environment()


def test_false_confidence_and_unavailable_comparison_are_visible():
    doc = build(Scenario("notice", "ocr"))
    assert judge(doc, Observation(advice="safe_to_export")).failed == {"PF11"}
    changed = build(Scenario("balance", variant=1))
    neutral = Observation(changed.expected, changed.expected)
    assert judge(changed, neutral).unknown == {"PF04"}
    assert not judge(changed, neutral).ok


def test_reordering_equal_amounts_changes_owner_without_changing_totals():
    doc = build(Scenario("links"))
    a, b = doc.expected
    changed = (replace(a, memo=b.memo), replace(b, memo=a.memo))
    result = judge(doc, Observation(changed, changed))
    assert result.failed == {"PF09", "PF19", "PF20"}


@pytest.mark.parametrize("case", [case for case in CASES if not case.diagnostic], ids=lambda case: case.name)
def test_h3_regression(case):
    from tests.h3_finance.reader import check

    verdict = check(case)
    assert verdict.ok, verdict
