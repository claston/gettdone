"""The gate rejects dropped successes, lost duplicates and wrong document identity."""
import runpy
from copy import deepcopy
from pathlib import Path

import pytest

gate = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/check_pdf_compatibility.py"))
compare = gate["compare_reports"]
pytestmark = pytest.mark.pdf_acceptance


@pytest.mark.parametrize("mutation", ["refused", "lost_duplicate", "changed_amount", "changed_date", "wrong_identity", "lost_review"])
def test_gate_rejects_regressions_even_when_the_conversion_completes(mutation):
    rows = [["2026-08-01", -20], ["2026-08-01", -20]]
    cases = [{"id": "fixture", "expected": {"movements": rows, "document_type": "bank_statement", "review": True}}]
    good = {"fixture": {"success": True, "movements": rows, "document_type": "bank_statement", "review": True}}
    bad = deepcopy(good)
    item = bad["fixture"]
    if mutation == "refused":
        item["success"] = False
    if mutation == "lost_duplicate":
        item["movements"].pop()
    if mutation == "changed_amount":
        item["movements"][0][1] = 20
    if mutation == "changed_date":
        item["movements"][0][0] = "2026-08-02"
    if mutation == "wrong_identity":
        item["document_type"] = "investment_statement"
    if mutation == "lost_review":
        item["review"] = False
    assert compare(cases, good, bad)["errors"]


def test_source_correction_requires_documented_baseline_change():
    case = {"id": "fixture", "expected": {"movements": [["2026-08-01", 20]]}}
    baseline = {"fixture": {"success": True, "movements": [["2026-08-01", 200]], "review": False}}
    current = {"fixture": {"success": True, "movements": [["2026-08-01", 20]], "review": False}}
    assert compare([case], baseline, current)["errors"]
    case["correction_reason"] = "The independently transcribed source amount is 20.00, not 200.00."
    assert not compare([case], baseline, current)["errors"]
    current["fixture"]["movements"] = [["2026-08-01", 2]]
    assert compare([case], baseline, current)["errors"]


def test_separate_opening_preserves_four_printed_postings_but_exports_only_september(monkeypatch):
    import sys

    from app.application.parsers.pdf.monthly_text_scope import scoped_text_ledger
    from tests.test_pdf_parser_bradesco_opening_sign import statement_pages

    monkeypatch.setattr(sys, "path", sys.path.copy())
    key = "bradesco_separate_section_opening"
    case = next(c for c in gate["make_corpus"]() if c["id"] == key)
    september = [["2026-09-30", 100], ["2026-09-30", -20]]
    october = [["2026-10-01", -12.5], ["2026-10-01", 20]]
    ledger, _ = scoped_text_ledger(statement_pages())
    assert [[r.transaction.date, r.transaction.amount] for r in ledger.rows] == september
    assert [[r.transaction.date, r.transaction.amount] for r in ledger.excluded_rows] == october
    assert [r.source_page for r in ledger.excluded_rows] == [1, 2]
    assert case["expected"]["movements"] == september
    assert case["expected"]["balances"] == [100000, 108000]
    assert case["expected"]["export_oracle"] is True
    current = {key: {"success": True, "movements": september, "bank_code": "237"}}
    combined = {key: {**current[key], "movements": september + october}}
    result = compare([case], combined, current)
    assert not result["errors"] and result["documented_corrections"]
    assert compare([case], combined, combined)["errors"]
    assert compare([case], combined, {key: {**current[key], "movements": september[:1]}})["errors"]
