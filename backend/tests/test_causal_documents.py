"""Discriminating controls for the synthetic statement recipes. No OCR service."""
from dataclasses import replace

import pytest

from app.application.textract_extraction_mapper import map_textract_blocks_to_extraction
from tests.h3_finance.__main__ import select
from tests.h3_finance.cases import Scenario, build
from tests.h3_finance.oracle import Observation, judge
from tests.h3_finance.sicoob import ledger


def pair(kind):
    return tuple(build(Scenario(kind, "ocr", variant=i)) for i in (0, 1))


def mapped(doc):
    return map_textract_blocks_to_extraction(document_hash="synthetic", blocks=doc.rows[1]).pages


def test_only_period_line_order_changes():
    control, trigger = pair("period_order")
    assert control.expected == trigger.expected
    left, right = control.rows[1], trigger.rows[1]
    assert sorted(left, key=lambda b: b["Id"]) == sorted(right, key=lambda b: b["Id"])
    changes = [(a, b) for a, b in zip(left, right, strict=True) if a != b]
    assert len(changes) == 2
    (label, interval), reverse = changes
    assert reverse == (interval, label)
    assert label["BlockType"] == interval["BlockType"] == "LINE"
    assert label["Text"] == "Período:" and interval["Text"].count("/") == 4
    first, other = mapped(control)[0], mapped(trigger)[0]
    assert first.words == other.words
    assert {line.id: replace(line, line_index=0) for line in first.lines} == {
        line.id: replace(line, line_index=0) for line in other.lines}
    assert select("diagnose", mechanism="ordem-periodo") == (Scenario("period_order", "ocr", variant=1, diagnostic=True),)


def test_fragment_keeps_the_two_printed_words():
    control, trigger = pair("fragment")
    full, split = mapped(control)[0], mapped(trigger)[0]
    assert full.words == split.words
    ref = control.expected[0].ref
    intact, = [line for line in full.lines if line.text == ref]
    parts = [line for line in split.lines if set(line.word_ids) & set(intact.word_ids)]
    assert len(parts) == 2 and " ".join(p.text for p in parts) == ref
    assert tuple(w for p in parts for w in p.word_ids) == intact.word_ids


def test_agenda_contrast_removes_only_the_terminal_page():
    control, trigger = pair("agenda")
    assert control.expected == trigger.expected
    assert control.expected[1] == control.expected[2]
    assert mapped(control) == mapped(trigger)[:1]
    assert len(mapped(trigger)) == 2
    no_heading = build(Scenario("no_heading", "ocr"))
    assert no_heading.expected is None
    assert [b for b in trigger.rows[1] if b["BlockType"] == "LINE" and b["Id"] != "future"] == [
        b for b in no_heading.rows[1] if b["BlockType"] == "LINE"]


def test_full_dates_do_not_need_header_order_even_across_years():
    from tests.h3_finance.reader import observe

    control, trigger = (ledger("period_order", i, 3737, crossing=True, full_dates=True) for i in (0, 1))
    assert tuple(f.day for f in trigger.expected) == ("2032-12-31", "2033-01-02", "2033-01-02")
    assert judge(trigger, observe("ocr", trigger.rows), observe("ocr", control.rows)).ok


@pytest.mark.parametrize("kind", ["fragment", "agenda", "period_order", "linked_day"])
def test_graph_has_one_parent_per_line_and_word(kind):
    for doc in pair(kind):
        blocks = doc.rows[1]
        nodes = {b["Id"]: b for b in blocks}
        assert len(nodes) == len(blocks)
        children = []
        for parent in blocks:
            if parent["BlockType"] == "WORD":
                continue
            relation, = parent["Relationships"]
            assert relation["Type"] == "CHILD" and relation["Ids"]
            for key in relation["Ids"]:
                node = nodes[key]
                assert node["Page"] == parent["Page"]
                assert node["BlockType"] == ("LINE" if parent["BlockType"] == "PAGE" else "WORD")
                children.append(key)
        assert sorted(children) == sorted(key for key, b in nodes.items() if b["BlockType"] != "PAGE")


@pytest.mark.parametrize("kind", ["fragment", "agenda", "period_order"])
def test_equal_totals_and_agreeing_stages_do_not_prove_the_source(kind):
    control, trigger = pair(kind)
    a, b, c = trigger.expected
    peer = Observation(trigger.expected, trigger.expected, trigger.account, opening=trigger.bounds.opening,
                       closing=trigger.bounds.closing, pages=(1, 1, 1), validated=True)
    out = replace(peer, warnings=((trigger.warning,), (), ()), scheduled=trigger.scheduled, advice="review_recommended")
    assert judge(trigger, out, peer).ok
    assert "PF20" in judge(trigger, replace(out, pages=(1, 2, 1)), peer).failed
    assert "PF04" in judge(trigger, out, replace(peer, parsed=(a, c))).failed
    if trigger.warning:
        assert "PF11" in judge(trigger, replace(out, warnings=()), peer).failed
    if trigger.scheduled:
        assert "PF06" in judge(trigger, replace(out, scheduled=1), peer).failed
    for wrong in ((replace(a, ref="0"), b, c), (replace(a, day=b.day), b, c),
                  (a, replace(b, cents=b.cents + c.cents)), (replace(a, cents=a.cents - 1), replace(b, cents=b.cents + 1), c)):
        assert sum(f.cents for f in wrong) == sum(f.cents for f in control.expected)
        changed = replace(out, entries=wrong, parsed=wrong)
        verdict = judge(trigger, changed, changed)
        assert "PF20" in verdict.failed and "PF13" not in verdict.failed
