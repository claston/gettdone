"""Check the delivered files independently of the parser's choice of controls."""
import pytest

from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.h3_finance.balance_scope import UNKNOWN, cash_book, table
from tests.h3_finance.oracle import Bounds, matches_bounds
from tests.h3_finance.reader import publication_cycle
from tests.test_passive_conversion import cents
from tests.test_review_balances import change, review

pytestmark = pytest.mark.real_http
CASH = Bounds(15000, 19000, "2026-01-09")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for setting in ("TEXTRACT_ENABLED", "PDF_OCR_ENABLED", "AI_RECOVERY_BEDROCK_ENABLED"):
        monkeypatch.setenv(setting, "false")
    monkeypatch.setenv("AI_RECOVERY_MODE", "off")


def delivered(state, export, expected, bounds):
    assert [cents(state[k]) for k in ("opening_balance", "closing_balance")] == [bounds.opening, bounds.closing]
    amounts = [m.cents for m in expected]
    facts = [(m.day, m.cents, m.memo) for m in expected]
    for rows in (state["preview_transactions"], state.get("report_transactions") or state["preview_transactions"], export("csv")):
        assert [(r["date"], cents(r["amount"]), r["description"]) for r in rows] == facts
    book = export("xlsx")
    assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1])
            for r in book["Conversao"][1:]] == facts
    assert [cents(r[1]) for r in book["Resumo"][1:3]] == [bounds.opening, bounds.closing]
    ofx = export("ofx")
    assert [cents(v) for v in ofx["TRNAMT"]] == amounts
    assert ofx["MEMO"] == [m.memo for m in expected]
    assert [v[:8] for v in ofx["DTPOSTED"]] == [m.day.replace("-", "") for m in expected]
    assert [cents(v) for v in ofx["BALAMT"]] == ([] if bounds.closing is None else [bounds.closing])
    assert [v[:8] for v in ofx["DTASOF"]] == ([] if not bounds.day else [bounds.day.replace("-", "")])
    assert len(set(ofx["FITID"])) == len(expected)
    return ofx


@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
@pytest.mark.parametrize("options,bounds", [
    ({"opening": 15000}, CASH), ({}, CASH), ({"summary": False}, CASH),
    ({"fund_error": 1}, UNKNOWN), ({"investment": False, "aggregate": False}, UNKNOWN),
])
def test_scope_through_regeneration(tmp_path, pro, options, bounds):
    with review(tmp_path, grid_pdf([table(**options)]), pro) as (initial, save, export, reopen):
        original = delivered(initial, export, cash_book(), bounds)
        first = initial["preview_transactions"][0]
        if bounds == UNKNOWN:
            assert initial["pdf_processing_metrics"]["balance_bounds_unavailable"]
            assert initial["review_guidance"]["category"] == "financial_discrepancy"
        elif "opening" not in options:
            assert initial["review_guidance"]["category"] == "validation_incomplete"
            assert not initial["pdf_processing_metrics"]["financial_controls_validated"]
            state = reopen()
            assert state["original_opening_inferred_from"] == "closing"
            facts = state["ofx_evidence"]["blocks"]["statement-1"]
            assert not facts.get("opening_observed") and facts["closing_observed"]
            assert state["document_parts"][0]["opening_scope"] == "aggregate"
            assert bool(state["pdf_processing_metrics"].get("partial_statement")) == (options.get("summary") is False)
        save([change(first, 80.01)])
        edited = delivered(reopen(), export, cash_book(8001), bounds)
        assert edited["FITID"][1:] == original["FITID"][1:]
        assert edited["FITID"][0] != original["FITID"][0]
        save([change(first, 80, action="restore")])
        assert delivered(reopen(), export, cash_book(), bounds) == original


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("prior", [True, False])
def test_independent_controls_in_both_orders_across_pages(reverse, prior):
    cells = table(reverse=reverse, prior=prior, credit=8117)
    pages = [[cell for cell in cells if cell[2] < .52],
             [(t, x, y - .30) for t, x, y in cells if y >= .52]]
    result = parse_pdf_transactions(grid_pdf(pages))
    expected = cash_book(8117)[::-1 if reverse else 1]
    assert [(r.date, cents(r.amount), r.description) for r in result.transactions] == [
        (m.day, m.cents, m.memo) for m in expected]
    assert {r.source_page for r in result.canonical_transactions} == {1, 2}
    assert all(r.source_regions for r in result.canonical_transactions)
    assert result.parse_metrics["derived_opening_balance"] == 150
    assert result.parse_metrics["printed_closing_balance"] == 191.17
    assert "verified_opening_balance" not in result.parse_metrics
    assert not result.parse_metrics.get("statement_validation_failed")


@pytest.mark.parametrize("options", [
    {"cash_error": 1}, {"total_error": -1}, {"opening": 90001}, {"opening": 15000, "fund_error": 1},
    {"cash_error": 1, "fund_error": -1}, {"prior": False, "fund_error": 1, "total_error": 1},
])
def test_one_cent_conflict_even_with_matching_daily_sum(options):
    result = parse_pdf_transactions(grid_pdf([table(**options)]))
    assert [cents(r.amount) for r in result.transactions] == [m.cents for m in cash_book()]
    assert result.parse_metrics["statement_validation_failed"]
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert "printed_closing_balance" not in result.parse_metrics
    assert "derived_opening_balance" not in result.parse_metrics


def test_negative_investment_cannot_support_a_derived_cash_opening():
    # Both printed positions are positive but the first application of 50
    # would require a negative starting investment of -10.
    changes = {"900,00": "140,00", "980,00": "220,00", "970,00": "210,00",
               "800,00": "40,00", "780,00": "20,00"}
    cells = [(changes.get(t, t), x, y) for t, x, y in table(prior=False)]
    result = parse_pdf_transactions(grid_pdf([cells]))
    assert [cents(r.amount) for r in result.transactions] == [m.cents for m in cash_book()]
    assert result.parse_metrics["balance_bounds_unavailable"]


@pytest.mark.parametrize("opening", [15000, 90000])
@pytest.mark.parametrize("label,early", [
    ("SALDO TOTAL DISPONIVEL DIA", "900,00"), ("SALDO APLIC. AUT.", "750,00"),
])
def test_daily_controls_cannot_close_before_the_days_transfers(opening, label, early):
    cells = table(opening=opening, prior=False)
    y = next(y for t, _, y in cells if t == label)
    shifted = [(early if x == .92 else t, x, .22) if top == y else (t, x, top) for t, x, top in cells]
    result = parse_pdf_transactions(grid_pdf([shifted]))
    assert [cents(r.amount) for r in result.transactions] == [m.cents for m in cash_book()]
    assert result.parse_metrics["statement_validation_failed"]
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert not result.parse_metrics["financial_controls_validated"]


def test_isolated_combined_day_needs_review_without_fabricating_a_mismatch():
    cells = [cell for cell in table(prior=False) if cell[2] < .48 or cell[2] > .91]
    result = parse_pdf_transactions(grid_pdf([cells]))
    assert [cents(r.amount) for r in result.transactions] == [8000, -5000]
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert not result.parse_metrics.get("statement_validation_failed")
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_total_can_disprove_but_not_establish_an_unprinted_fund():
    changes = {"980,00": "180,00", "970,00": "170,00"}
    cells = table(opening=15000, investment=False)
    assert parse_pdf_transactions(grid_pdf([cells])).parse_metrics["financial_controls_validated"]
    invalid = [(changes.get(t, t), x, y) for t, x, y in cells]
    assert parse_pdf_transactions(grid_pdf([invalid])).parse_metrics["balance_bounds_unavailable"]
    assert parse_pdf_transactions(grid_pdf([table(investment=False)])).parse_metrics["balance_bounds_unavailable"]


@pytest.mark.parametrize("opening", [15000, 90000])
def test_revised_positions_keep_same_day_order_and_period(tmp_path, opening):
    cells = table(opening=opening, reverse=True)
    # Remove the five lines of the later day. The remaining dates alone
    # cannot distinguish the order of the two postings.
    cells = [cell for cell in cells if cell[2] < .20 or cell[2] >= .44]
    with review(tmp_path, grid_pdf([cells]), False) as (initial, save, export, reopen):
        credit = initial["preview_transactions"][1]
        save([change(credit, 80.01)])
        assert [cents(r[4]) for r in export("xlsx")["Conversao"][1:]] == [18001, 23001]
        assert [cents(v) for v in export("ofx")["BALAMT"]] == [18000]
        save([change(credit, 80.01, date="2026-01-01")])
        assert all(r[4] is None for r in export("xlsx")["Conversao"][1:])
        assert reopen()["statement_balance_check"] is None


@pytest.mark.parametrize("monthly", [False, True])
def test_publication_property_on_two_ledgers(monthly):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline
    from tests.test_itau_monthly_aggregate import statement

    if monthly:
        raw = statement()
        expected = Bounds(1000, 1000, "2026-09-30")
    else:
        changes = {"900,00": "710,00", "980,00": "790,00", "970,00": "780,00",
                   "180,00": "-10,00", "190,00": "0,00"}
        raw = grid_pdf([[(changes.get(t, t), x, y) for t, x, y in table()]])
        expected = Bounds(-4000, 0, "2026-01-09")
    data = build_default_conversion_pipeline().run(filename="example.pdf", raw_bytes=raw, analysis_id="h3").analysis_data
    for actual in publication_cycle(data):
        assert matches_bounds(expected, actual)
