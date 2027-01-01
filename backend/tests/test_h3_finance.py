"""Small mandatory controls. Known failures live in the explicit diagnostic command."""

from dataclasses import asdict, replace

import pytest

from tests.h3_finance import preflight
from tests.h3_finance.__main__ import encode, restore, select
from tests.h3_finance.cases import CASES, Scenario, build
from tests.h3_finance.oracle import CATALOG, Observation, Published, judge


def test_catalog_is_reachable():
    assert {code for case in CASES for code in build(case).properties} == set(CATALOG)
    assert len(CATALOG) == 35
    assert len({case.name for case in CASES}) == len(CASES)


def test_mechanism_routes_use_real_cases_properties_and_tests():
    import ast
    from pathlib import Path

    from tests.h3_finance.mechanisms import MECHANISMS

    for route in MECHANISMS.values():
        cases = [c for c in CASES if c.name in route.cases]
        assert cases and len(cases) == len(route.cases)
        assert route.property in CATALOG
        assert all(route.property in build(c).properties for c in cases)
        if route.test:
            module, function = route.test.split("::")
            tree = ast.parse((Path(__file__).parents[2] / module).read_text(encoding="utf8"))
            assert function in {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def test_mechanism_selects_without_promoting_diagnostics(capsys):
    from tests.h3_finance.__main__ import main

    assert main(["list", "--mechanism", "coluna-opcional"]) == 0
    output = capsys.readouterr().out
    assert "quick optional_memo-pdf-1" in output
    assert "test_statement_optional_columns.py::test_optional_heading_preserves_type_and_excludes_detached_snapshot" in output
    assert "carry-pdf-1" not in output
    assert main(["list", "--mechanism", "contas"]) == 0
    assert "quick owners-ocr-0" in capsys.readouterr().out
    for argv in (["diagnose", "--mechanism", "contas"], ["list", "--mechanism", "sinal", "--pf", "PF07"],
                 ["replay", "--mechanism", "sinal", "--input", "unused"]):
        with pytest.raises(SystemExit) as error:
            main(argv)
        assert error.value.code == 2


@pytest.mark.parametrize("kind,pf", [("narrative", "PF30"), ("footer", "PF31"), ("memo", "PF32")])
def test_narrative_mutations(kind, pf):
    doc = build(Scenario(kind, "pdf", variant=1))
    out = Observation(doc.expected, doc.physical, doc.account or "", "safe_to_export" if doc.validated else "review_recommended",
                      opening=doc.bounds.opening, closing=doc.bounds.closing, validated=doc.validated, pages=doc.pages)
    peer = replace(out, pages=(1,) * len(out.pages))
    assert judge(doc, out, peer).ok
    assert pf in judge(doc, out).unknown
    for field, value in (("day", "2025-04-04"), ("memo", "PIX PAGINA 1 2"), ("ref", "999")):
        altered = (replace(out.entries[0], **{field: value}), *out.entries[1:])
        assert pf in judge(doc, replace(out, entries=altered), peer).failed
    for mutation in (dict(entries=out.entries[:-2]), dict(parsed=out.parsed[::-1]), dict(opening=10881),
                     dict(pages=()), dict(account="other"), dict(validated=not out.validated)):
        assert pf in judge(doc, replace(out, **mutation), peer).failed
        assert pf in judge(doc, out, replace(peer, **mutation)).failed


@pytest.mark.parametrize("kind", ["timed_return", "group_return"])
def test_resumption_oracle_detects_joint_compensating_omission(kind):
    doc = build(Scenario(kind, "pdf"))
    out = Observation(doc.expected, doc.physical_order(doc.expected), cells=doc.cells,
                      pages=tuple(page for page, _ in doc.cells))
    assert judge(doc, out).ok
    prefix = (next(item for item in doc.expected if item.cents == 7320),)
    missing = replace(out, entries=prefix, parsed=prefix)
    assert sum(item.cents for item in doc.expected) == prefix[0].cents
    assert "PF20" in judge(doc, missing).failed
    assert "PF20" in judge(doc, replace(out, cells=out.cells[::-1])).failed
    assert "PF13" in judge(doc, replace(out, parsed=out.parsed[::-1])).failed


def test_position_alerts_are_occurrence_specific_even_if_the_net_is_unchanged():
    doc = build(Scenario("displaced", "pdf", variant=2))
    out = Observation(doc.expected, doc.expected, advice="review_recommended", positions=doc.positions,
                      balance_alerts=(1, 2), pages=(1, 1, 1))
    assert judge(doc, out, out).ok
    assert "PF34" in judge(doc, out).unknown
    a, b, c = doc.expected
    wrong = (replace(a, cents=-3000), replace(b, cents=4050), c)
    for mutation in (dict(entries=wrong, parsed=wrong), dict(positions=doc.positions[::-1]),
                     dict(balance_alerts=(0, 1)), dict(balance_alerts=()), dict(validated=True)):
        altered = replace(out, **mutation)
        assert "PF34" in judge(doc, altered, out).failed
        assert "PF34" in judge(doc, out, altered).failed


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


def test_exact_movements_do_not_prove_independent_controls():
    doc = build(Scenario("offsetting", "grid"))
    out = Observation(doc.expected, doc.expected, advice="review_recommended", opening=1000, closing=1500,
                      checks=2, differences=2)
    assert judge(doc, out).ok
    for changed in (replace(out, differences=0), replace(out, validated=True), replace(out, advice="safe_to_export")):
        assert judge(doc, changed).failed == {"PF23"}
    uncertain = replace(doc, differences=None)
    assert judge(uncertain, out).failed == {"PF23"}


def test_pagination_requires_correct_control_ownership_and_both_stages():
    doc = build(Scenario("pagination", "pdf", variant=5))
    book = doc.expected
    out = Observation(book, book, doc.account, opening=10000, closing=13137, pages=doc.pages)
    peer = replace(out, pages=(1,) * len(book))
    assert judge(doc, out, peer).ok
    assert judge(doc, out).unknown == {"PF24"}
    missing = book[:3] + book[5:]
    for mutant in (peer, replace(out, account="other"), replace(out, closing=13138), replace(out, mismatch=True),
                   replace(out, parsed=missing, entries=missing), replace(out, parsed=book[::-1])):
        assert "PF24" in judge(doc, mutant, peer).failed
    assert "PF24" in judge(doc, out, replace(peer, parsed=missing)).failed
    omission = judge(doc, replace(out, parsed=missing, entries=missing), peer)
    assert {"PF20", "PF24"} <= omission.failed
    assert not ({"PF13", "PF21"} & (omission.failed | omission.unknown))
    conflict = build(Scenario("offsetting", "pdf", variant=5))
    flagged = replace(out, opening=None, closing=None, mismatch=True, advice="review_recommended")
    control = replace(flagged, pages=peer.pages)
    assert judge(conflict, flagged, control).ok
    for unsafe in (replace(flagged, validated=True), replace(flagged, advice="safe_to_export")):
        assert judge(conflict, unsafe, control).failed == {"PF24"}


def test_mixed_period_requires_both_inventories_and_distinguishes_control_conflict():
    doc = build(Scenario("crossing", "pdf"))
    output = Observation(doc.expected, doc.expected, doc.account, "review_recommended",
                         pages=doc.pages, excluded=doc.excluded)
    assert judge(doc, output).ok
    for changed in (replace(output, excluded=()), replace(output, excluded=doc.excluded * 2),
                    replace(output, mismatch=True), replace(output, validated=True),
                    replace(output, entries=doc.expected[:-1], parsed=doc.expected[:-1]),
                    replace(output, entries=doc.expected * 2), Observation(blocked=True)):
        assert "PF25" in judge(doc, changed).failed
    assert judge(build(Scenario("gross_difference", "pdf")), output).failed == {"PF25"}
    assert judge(build(Scenario("overlap", "pdf")), output).failed == {"PF12", "PF25"}


def test_route_scope_checks_the_control_as_well_as_the_variant():
    doc = build(Scenario("route_period", "pdf", variant=1))
    out = Observation(doc.expected, doc.expected, doc.account, "safe_to_export", opening=1500, closing=2000,
                      bank=("237", "4321", "BRL"), validated=True, requested=doc.requested, positions=doc.positions,
                      pages=doc.pages, excluded=doc.excluded)
    held = Observation(blocked=True)
    assert judge(doc, out, out).ok
    assert judge(doc, out).unknown == {"PF26"}
    wrong = replace(doc.expected[0], memo="VENDA AZUL 0010")
    for mutation in (held, replace(out, excluded=()), replace(out, closing=9700), replace(out, requested=()),
                     replace(out, positions=out.positions[::-1]), replace(out, bank=("237", "4321", "USD")),
                     replace(out, entries=(wrong, doc.expected[1])), replace(out, parsed=doc.expected * 2),
                     replace(out, entries=doc.expected[:1], parsed=doc.expected[:1])):
        assert "PF26" in judge(doc, mutation, out).failed
        assert "PF26" in judge(doc, out, mutation).failed
    uncertain = build(Scenario("route_overlap", "pdf", variant=1))
    assert judge(uncertain, held, held).ok
    assert "PF26" in judge(uncertain, out, held).failed
    assert "PF26" in judge(uncertain, held, out).failed


def test_refusal_and_ambiguity_are_distinct():
    refusal = Observation(blocked=True)
    assert judge(build(Scenario("posted")), refusal).result == "over_refusal"
    assert judge(build(Scenario("question")), refusal).result == "held"
    assert judge(build(Scenario("question")), Observation()).result == "unresolved"
    assert judge(build(Scenario("sale", "pdf")), refusal).result == "justified"


def test_selection_and_replay_keep_the_contract():
    selected = select("quick", "PF16", "backend/app/application/parsers/csv.py")
    assert selected and {s.fmt for s in selected} == {"csv"}
    assert select("quick", "PF07")
    assert not select("diagnose", "PF07")
    for case in CASES:
        record = dict(case=asdict(case), expected=asdict(build(case)))
        assert restore(encode(record)) == case
        with pytest.raises(ValueError, match="contract changed"):
            restore(encode(dict(record, expected={})))


def test_occurrence_oracle_rejects_compensated_errors_and_unproved_ownership():
    doc = build(Scenario("binding", "ocr"))
    book = doc.expected
    baseline = Observation(book, book, doc.account, "review_recommended", pages=(1, 1, 1),
                           cells=doc.cells, checks=doc.checks, bank=("336", "0001", "BRL"))
    assert judge(doc, baseline).ok
    a, b, c = book
    swapped = (a, replace(b, cents=c.cents), replace(c, cents=b.cents))
    compensated = (a, replace(b, cents=b.cents + 1), replace(c, cents=c.cents - 1))
    for mutation in (swapped, compensated, (a, replace(b, memo=c.memo), replace(c, memo=b.memo))):
        # Same date, gross totals, daily reconciliation, closing and count.
        assert sum(r.cents for r in mutation[1:]) == b.cents + c.cents
        assert all(r.cents < 0 for r in mutation[1:])
        for changed in (replace(baseline, entries=mutation), replace(baseline, parsed=mutation),
                        replace(baseline, entries=mutation, parsed=mutation)):
            assert "PF27" in judge(doc, changed).failed
    for changed in (replace(baseline, pages=(1, 2, 1)), replace(baseline, cells=doc.cells[::-1]),
                    replace(baseline, cells=doc.cells[:2] + doc.cells[1:2]), replace(baseline, checks=0),
                    replace(baseline, validated=True), replace(baseline, mismatch=True), replace(baseline, bank=())):
        assert judge(doc, changed).failed == {"PF27"}
    assert "PF27" in judge(build(Scenario("wrong_row", "ocr")), baseline).failed


def test_day_oracle_detects_unanimously_wrong_dates_and_false_safety():
    doc = build(Scenario("day", "ocr", variant=1))
    control = build(Scenario("day", "ocr"))
    exact = Observation(doc.expected, doc.expected, "000000-0", "safe_to_export", opening=100000, closing=104695,
                        checks=2, validated=True, positions=(104695, None, 104695), pages=(1, 1, 1),
                        cells=doc.cells, bank=("237", "0000"), day_boxes=doc.day_boxes)
    peer = replace(exact, day_boxes=control.day_boxes)
    assert judge(doc, exact, peer).ok
    assert "PF29" in judge(doc, exact).unknown
    a, b, c = doc.expected
    shifted = (a, replace(b, day=a.day), c)
    for bad in (replace(exact, entries=shifted, parsed=shifted), replace(exact, parsed=shifted),
                replace(exact, day_boxes=doc.day_boxes[::-1]), replace(exact, cells=exact.cells[::-1]),
                replace(exact, checks=1), replace(exact, mismatch=True),
                replace(exact, positions=(None, 104695, 104695)), replace(exact, account="other"), Observation(blocked=True)):
        assert "PF29" in judge(doc, bad, peer).failed
        assert "PF29" in judge(doc, exact, replace(bad, day_boxes=control.day_boxes) if bad.day_boxes == doc.day_boxes else bad).failed
    assert "PF29" in judge(build(Scenario("day_mismatch", "ocr", variant=1)), exact, peer).failed
    tie = build(Scenario("day_tie", "ocr"))
    for bad in (exact, Observation(blocked=True, parsed=shifted)):
        assert "PF29" in judge(tie, bad).failed


def test_monetary_evidence_requires_a_complete_control_and_no_partial_selection():
    doc = build(Scenario("money", variant=2))
    a, b, c = doc.expected
    exact = Observation(doc.expected, doc.expected)
    assert judge(doc, exact, exact).ok
    assert "PF28" in judge(doc, exact).unknown
    for changed in ((replace(a, cents=c.cents), b, replace(c, cents=a.cents)),
                    (replace(a, cents=a.cents + 1), replace(b, cents=b.cents - 1), c), (b, c)):
        for bad in (Observation(changed, changed), replace(exact, parsed=changed), replace(exact, entries=changed)):
            assert "PF28" in judge(doc, bad, exact).failed
            assert "PF28" in judge(doc, exact, bad).failed
    held = Observation(blocked=True)
    assert "PF28" in judge(doc, held, exact).failed
    damaged = build(Scenario("damaged"))
    assert judge(damaged, held).ok
    for bad in (exact, replace(held, parsed=(a,)), Observation()):
        assert "PF28" in judge(damaged, bad).failed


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


def test_posting_mutations_detect_wrong_endpoints_and_displaced_balances():
    doc = build(Scenario("reverse", "pdf"))
    valid = Published((10000, 12000), (12000,), ("2031-05-02",), 1, (12000, 13000), True, ("calculated", "document"))
    out = Observation(doc.expected, doc.expected, doc.account, "review_recommended",
                      opening=10000, closing=12000, published=(valid,) * 3,
                      positions=valid.positions, pages=(1, 1), opening_source="posting", inactive=(doc.witness.expected,) * 2)
    assert judge(doc, out).ok
    proof = doc.witness.expected
    for wrong in (replace(proof, summary=(15000, 15001)), replace(proof, summary=(None, 15000)),
                  replace(proof, origins=("analysis", "document")), replace(proof, origins=("manual", "calculated")),
                  replace(proof, amounts=(), dates=(), ledgers=0)):
        for pair in ((wrong, proof), (proof, wrong)):
            assert "PF33" in judge(doc, replace(out, inactive=pair)).failed
    for changed in (replace(out, opening_source=None), replace(out, validated=True),
                    replace(out, positions=valid.positions[::-1]), replace(out, parsed=doc.expected[::-1])):
        assert "PF33" in judge(doc, changed).failed
    for wrong in (replace(valid, summary=(13000, 12000)), replace(valid, summary=(10001, 12001)),
                  replace(valid, origins=("manual", "document")), replace(valid, origins=("calculated", "calculated")),
                  replace(valid, inferred=False), replace(valid, positions=(12001, 12999)),
                  replace(valid, amounts=(13000,)), replace(valid, dates=("2031-05-01",))):
        for i in range(3):
            slots = list(out.published)
            slots[i] = wrong
            assert "PF33" in judge(doc, replace(out, published=tuple(slots))).failed


def test_scope_oracle_separates_preview_from_each_delivery():
    doc = build(Scenario("combined", "grid", cents=8000))
    valid = Published((15000, 19000), (19000,), ("2026-01-09",), 1)
    out = Observation(doc.expected, doc.expected, opening=15000, closing=19000, published=(valid,) * 3)
    assert judge(doc, out).ok
    assert judge(doc, replace(out, opening=90000, closing=94000)).failed == {"PF21"}
    assert "PF18" in judge(doc, replace(out, entries=out.entries + out.entries[:1])).failed
    for wrong in (replace(valid, summary=(90000, 94000)), replace(valid, amounts=(97000,)),
                  replace(valid, dates=("2026-01-08",)), replace(valid, ledgers=0)):
        for i in range(3):
            changed = list(out.published)
            changed[i] = wrong
            assert judge(doc, replace(out, published=tuple(changed))).failed == {"PF22"}
    missing = build(Scenario("conflicting", "grid", cents=8000))
    zero = Published((None, 0), (0,), ("2026-01-09",), 1)
    assert judge(missing, replace(out, opening=None, closing=None, published=(zero,) * 3)).failed == {"PF22"}


@pytest.mark.parametrize("case", [case for case in CASES if not case.diagnostic], ids=lambda case: case.name)
def test_h3_regression(case):
    from tests.h3_finance.reader import check

    verdict = check(case)
    assert verdict.ok, verdict


def test_clock_oracle_rejects_shared_and_one_sided_drift():
    from datetime import timezone

    from tests.h3_finance.clocks import clock
    from tests.h3_finance.reader import check

    case = Scenario("clock", "pdf", variant=1)
    doc = build(case)
    with clock(1) as simulated:
        assert simulated.now().year == 2026 and simulated.now(timezone.utc).year == 2027
    out = check(case).observed
    assert judge(doc, out, out).ok
    assert "PF35" in judge(doc, out).unknown
    for mutation in (replace(out, entries=(replace(out.entries[0], day="2027-09-01"), *out.entries[1:])),
                     replace(out, parsed=out.parsed[::-1]), replace(out, advice="safe_to_export"),
                     replace(out, posting_keys=out.posting_keys[::-1]), replace(out, cells=out.cells[::-1]),
                     replace(out, warnings=((), ()))):
        for left, right in ((mutation, out), (out, mutation), (mutation, mutation)):
            assert "PF35" in judge(doc, left, right).failed
