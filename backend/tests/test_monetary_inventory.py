"""Independent inputs. A matching final balance is deliberately a weak control."""
from dataclasses import replace

import pytest

from app.application.document_extraction_models import ExtractedLine, ExtractedPage, ExtractedWord, RawDocumentExtraction
from app.application.monetary_inventory import inventory, match_regions
from app.application.monetary_trace import Fact, compare, shadow
from app.application.source_regions import SourceRegion


def source(*lines):
    return RawDocumentExtraction("synthetic", "", [ExtractedPage(1, [
        ExtractedLine(f"l{i}", 1, i, line) for i, line in enumerate(lines)
    ])], {})


def test_inventory_preserves_occurrences_and_scope_without_inventing_geometry():
    raw = source("Conta 111", "Moeda USD", "Agendamentos", "02/04/2025 PIX 10,00 D",
                 "Lançamentos efetivados", "02/04/2025 PIX +10,00 +10,00",
                 "Conta 222", "Saldo anterior R$ 7,00", "Aplicação automática (1.234,56)",
                 "Total de créditos 80,00", "Limite 20,00", "Posição de investimentos 50,00")
    items = inventory(raw)
    assert [a.role for a in items] == [
        "scheduled", "posting", "unknown", "balance", "automatic", "total", "control", "position"]
    assert len({a.key for a in items}) == 8
    assert [a.direction for a in items[:5]] == [-1, 1, 1, None, -1]
    assert items[4].cents == 123456
    assert items[0].currency == ("USD",) and items[3].currency == ("BRL",) and not items[4].currency
    assert items[0].scope != items[3].scope
    assert not any(a.boxes for a in items)
    assert all(a.text[slice(*a.span)] == a.raw for a in items)
    assert items[0].source_ids == ("l3",)
    assert "PIX" not in repr(items)


@pytest.mark.parametrize("token,direction", [
    ("− R$ 1.500,99", -1), ("1.500,99-", -1), ("1.500,99 C", 1),
    ("-1.500,99 C", None), ("1.500,99", None), ("1.500,99 D", -1),
])
def test_explicit_direction_is_never_inferred_from_a_balance(token, direction):
    (item,) = inventory(source("03/05/2024 TED " + token))
    assert item.cents == 150099 and item.direction == direction
    assert item.conflict == (token == "-1.500,99 C")


def test_missing_direction_compensation_and_equal_repetitions_are_distinct():
    a = Fact("a", 1700, "2025-02-12", "one", "A", "r1")
    b = replace(a, key="b", signed_cents=-1700)
    twin = replace(a, key="c")
    assert compare([a, b, twin], [twin, b, a]) == ()
    assert [x.reason for x in compare([a, b, twin], [twin])] == ["lost", "lost"]
    assert [x.reason for x in compare([a, b], [b, b])] == ["lost", "duplicated"]
    assert [x.reason for x in compare([a], [replace(a, signed_cents=None)])] == ["unsigned"]
    assert [x.reason for x in compare([a], [replace(a, account="two")])] == ["association"]
    assert [x.reason for x in compare([a], [replace(a, signed_cents=-1700)])] == ["sign"]
    assert [x.reason for x in compare([a], [replace(a, signed_cents=1800)])] == ["amount"]
    assert [x.reason for x in compare([a], [b])] == ["lost", "unexpected"]
    with pytest.raises(ValueError):
        compare([a, a], [a, a])


def test_geometry_cannot_merge_twins_or_use_a_sign_as_the_amount_box():
    from app.application.movement_conservation import Candidate

    def box(x):
        return dict(left=x, top=.3, width=.05, height=.01)

    words = [ExtractedWord(f"w{i}", 1, i, text, bbox=box(x)) for i, (x, text) in enumerate(
        [(.75, "D"), (.6, "14,00"), (.85, "14,00")])]
    raw = RawDocumentExtraction("ocr", "", [ExtractedPage(1, words=words)], {})
    left, right = inventory(raw)
    assert left.source_ids == ("w1", "w0") and left.raw == "14,00 D"
    row = Candidate(1, "a", "2024-01-01", "Teste", -14, True, None, None, None, 1, 1,
                    (SourceRegion(1, **box(.6)),), None)
    match, absent = match_regions((left, right), [row])
    assert match.status == "movement" and match.links == ((1, "movement"),)
    assert absent.status == "unlinked"
    for col in [.75, .85]:
        assert match_regions([left], [row._replace(regions=(SourceRegion(1, **box(col)),))])[0].status == "unlinked"
    assert match_regions([left], [row._replace(amount=14)])[0].status == "conflict"
    assert match_regions([left], [row, row._replace(sequence=2)])[0].status == "ambiguous"
    assert match_regions([left, replace(left, line=2)], [row])[0].status == "ambiguous"


def test_second_veto_is_retained_even_if_retry_returns_none():
    from app.application.errors import PdfFinancialValidationError
    from app.application.parsers.pdf.bb_cash_ocr import parse_bb_cash_ocr
    from app.application.parsers.pdf.bb_printed_marks import recover_printed_marks
    from tests.test_bb_printed_marks import sample

    raw, original = sample()
    page = original.pages[0]

    def change(items):
        return [replace(i, text="333 Transferência agendada") if i.text == "333 Operação" else i for i in items]

    changed = replace(original, pages=[replace(page, lines=change(page.lines), words=change(page.words))])
    with shadow(changed) as trace:
        with pytest.raises(PdfFinancialValidationError):
            parse_bb_cash_ocr(changed)
        assert recover_printed_marks(raw, changed) is None
    assert [e.code for e in trace.events] == ["direction_missing", "printed_retry", "execution_unconfirmed"]
    assert trace.events[0].page == 1
    assert len(trace.events[-1].rows) == 4
    assert trace.events[0].keys and trace.events[0].keys[0] in trace.events[-1].keys
    assert trace.first_veto == trace.events[0]
    assert not trace.errors
    with shadow(original) as control:
        assert len(recover_printed_marks(raw, original).rows) == 4
    assert control.first_veto is None and len(trace.events) == 3


def test_malformed_occurrences_are_kept_without_a_fragmentary_amount():
    items = inventory(source("3,10 %", "0,70%", "R$ (17,28)", "1 234,56", "R$ -2.09,84", "R$ 8?,00", "R$ 4,001"))
    assert [i.cents for i in items] == [1728, None, None, None, None]
    assert items[0].currency == ("BRL",) and items[0].direction == -1
    assert all(i.conflict for i in items[1:])


def test_an_isolated_sign_does_not_migrate_between_columns():
    words = [ExtractedWord(str(i), 1, i, s, bbox=dict(left=x, top=.3, width=w, height=.02))
             for i, (s, x, w) in enumerate([("12,00", .4, .08), ("-", .795, .02), ("20,00", .82, .05)])]
    page = ExtractedPage(1, words=words)
    a, b = inventory(replace(source(), pages=[page]))
    assert a.direction is None and b.direction == -1
    assert a.raw == "12,00" and b.raw == "- 20,00"
    partial = replace(page, words=[*words, ExtractedWord("more", 1, 4, "12,34")],
                      lines=[ExtractedLine("l", 1, 1, "12,00", word_ids=("0",))])
    assert [x.cents for x in inventory(replace(source(), pages=[partial]))] == [1200, 2000, 1234]


def test_printed_columns_reverse_without_reviving_a_schedule():
    raw = source("Conta 678", "Período de março Moeda: USD", "Lançamentos efetivados",
                 "Data Histórico Valor Saldo", "03/04/2025 TED +9,20 25,00",
                 "Data Histórico Saldo Valor", "04/04/2025 Pix 20,00 -5,00",
                 "Lançamentos futuros", "Data Histórico Valor Saldo", "04/04/2025 Pix -7,00")
    items = inventory(raw)
    assert [i.role for i in items] == ["posting", "balance", "balance", "posting", "scheduled"]
    assert all(i.currency == ("USD",) for i in items)


def test_scope_is_local_and_a_missing_page_or_observer_failure_is_visible():
    from app.application.monetary_trace import observe

    with shadow(source("Saldo anterior 1,23")) as outer:
        with shadow() as inner:
            observe("source", source=object())
            assert inner.errors and not inner.items
        observe("incomplete_coverage", veto=True, page=1)
    observe("outside", veto=True)
    assert outer.gaps(2) == {2}
    assert len(outer.events) == 1 and outer.events[0].page == 1
    assert not inner.events and not outer.errors


def test_real_gateway_preserves_causal_chain_with_and_without_repair(monkeypatch):
    from app.application.errors import PdfFinancialValidationError
    from tests.test_bb_printed_marks import edit_source, sample, through_gateway

    data, original = sample()
    changed = edit_source(original, {13: "333 Transferência agendada"})
    with shadow() as trace, pytest.raises(PdfFinancialValidationError) as raised:
        through_gateway(monkeypatch, data, changed)
    assert raised.value.bb_missing_printed_direction
    assert [v.code for v in trace.events] == [
        "direction_missing", "printed_retry", "execution_unconfirmed", "original_error_propagated"]
    assert not trace.errors and trace.items
    with shadow() as control:
        assert len(through_gateway(monkeypatch, data, original).transactions) == 4
    assert control.events[-1].code == "printed_recovered"
    assert not control.errors


def test_failed_attempts_cannot_supply_duplicate_provenance_for_a_later_reader():
    from app.application.monetary_trace import observe, observe_outline

    original = source("12,50")
    with shadow() as trace:
        observe_outline(SourceRegion(1, .4, .3, .2, .02), 1, "02/11/2025 PIX 12,50", False)
        assert not trace.gaps(1) and trace.evidence[0].provider == "outline"
        observe("source", source=original)
        assert trace.evidence == trace.items and len(trace.evidence) == 1
        observe("source", source=replace(original, provider="other"))
    assert len(trace.representations) == 2 and not trace.evidence
    with shadow(original) as pinned:
        observe("source", source=replace(original, provider="other"))
    assert pinned.evidence == pinned.items and len(pinned.representations) == 2


@pytest.mark.parametrize("printed,cents,direction", [
    ("123,45", 12345, None), ("-123,45", 12345, -1), ("1.234,56", 123456, None),
])
def test_decoded_column_keeps_its_boundary_after_a_numeric_identifier(printed, cents, direction):
    from app.application.monetary_trace import observe_outline

    text = "03/12/2027 TESTE 000.000.000-00 " + printed
    with shadow() as trace:
        observe_outline(SourceRegion(1, .1, .2, .8, .02), 3, text, False)
    (item,) = trace.evidence
    assert item.text == text and item.raw == printed and item.cents == cents
    assert item.direction == direction and not item.conflict
    assert item.dates == ("03/12/2027",) and item.line == 3 and item.role == "posting"


def test_overlap_veto_identifies_both_cells_and_no_other():
    from app.application.errors import PdfFinancialValidationError
    from app.application.parsers.pdf.layout_specific.bradesco_net_empresa import validate_cash_visibility

    lines = [ExtractedLine(str(i), 1, i, v, bbox=dict(left=x, top=.2, width=.06, height=.02))
             for i, (v, x) in enumerate([("12,00", .6), ("10,00", .8), ("12,00", .82)])]
    raw = replace(source(), pages=[ExtractedPage(1, lines)])
    with shadow(raw) as trace, pytest.raises(PdfFinancialValidationError):
        validate_cash_visibility(raw)
    assert trace.first_veto.code == "overlapping_cells"
    assert trace.first_veto.keys == tuple(i.key for i in trace.items[1:])


def test_shadow_never_changes_csv_publication_or_invents_pdf_links():
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline

    data = b"data,valor,descricao\n2024-10-12,19.10,Pix\n2024-10-12,19.10,Pix\n2024-10-12,-19.10,TED"

    def run():
        return build_default_conversion_pipeline().run(filename="controle.csv", raw_bytes=data, analysis_id="control")

    before = run()
    with shadow() as trace:
        after = run()
    assert before.publication == after.publication
    assert before.analysis_data.preview_transactions == after.analysis_data.preview_transactions
    assert [e.code for e in trace.events] == ["captured", "selected", "publication_checked"]
    assert all(len(e.rows) == 3 and not e.matches for e in trace.events)
    assert not trace.errors
