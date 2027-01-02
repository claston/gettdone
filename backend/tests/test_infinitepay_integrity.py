"""Metamorphic checks on the signed grid before posting conservation."""
from itertools import permutations

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.infinitepay_ocr import parse_infinitepay
from app.application.pdf_parser import _parse_scanned_pdf_with_textract_text_pages, parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.test_oct20_followup_ocr import ocr

HEADER = [
    ("InfinitePay Relatório de movimentações", .03, .03), ("Data", .03, .25), ("Hora", .13, .25),
    ("Tipo de transação", .23, .25), ("Nome", .43, .25), ("Detalhe", .62, .25),
    ("Valor (R$)", .91, .25), ("Central de ajuda ajuda@infinitepay.io", .03, .95),
]
SUMMARY = [
    ("Saldo inicial", .48, .08), ("+ 100,00", .91, .08), ("Total de entradas", .48, .12),
    ("+ 42,00", .91, .12), ("Total de saídas", .48, .16), ("- 13,00", .91, .16),
    ("Saldo final do período", .48, .20), ("+ 129,00", .91, .20),
]
DAY1 = [("04 Ago, 2026", .03, .30)]
DAY2 = [("05 Ago, 2026", .03, .56)]
CLOSE1 = [("Saldo do dia", .23, .50), ("+ 142,00", .91, .50)]
CLOSE2 = [("Saldo do dia", .23, .73), ("+ 129,00", .91, .73)]


def posting(y, time, name, detail, value, kind="Pix"):
    return [(time, .13, y), (kind, .23, y), (name, .43, y), (detail, .62, y), (value, .91, y)]


FIRST = posting(.35, "10:12", "NORTE", "Recebido", "+ 42,00")
SECOND = posting(.62, "11:45", "SUL", "Enviado", "- 13,00")
BASE = HEADER + DAY1 + FIRST + DAY2 + SECOND
NATIVE = BASE + SUMMARY + CLOSE1 + CLOSE2
EXPECTED = [("2026-08-04", 42, "Pix NORTE Recebido"), ("2026-08-05", -13, "Pix SUL Enviado")]


def ordered(*pages):
    return [sorted(page, key=lambda c: (c[2], c[1])) for page in pages]


def read(*pages, native=False):
    cells = ordered(*pages)
    if native:
        return parse_pdf_transactions(grid_pdf(cells))
    return _parse_scanned_pdf_with_textract_text_pages(ocr(cells))


def movements(result):
    return [(t.date, t.amount, t.description) for t in result.transactions]


@pytest.mark.parametrize("label", [
    "Situação: Não efetivada", "Somente transações canceladas", "Simulação sem efeito financeiro",
    "Operações aguardando liquidação", "Status: Recusada", "Lançamentos previstos",
])
def test_scope_overrides_balanced_summary(label):
    control = read(NATIVE + [("Nota informativa", .03, .15)], native=True)
    assert movements(control) == EXPECTED
    assert control.parse_metrics["export_recommendation"] == "safe_to_export"
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        read(NATIVE + [(label, .03, .15)], native=True)


@pytest.mark.parametrize("native", [True, False])
@pytest.mark.parametrize("heading", ["Operações pendentes de repasse", "Pedidos pendentes de liquidação"])
def test_pf12_statement_advice_cannot_settle_a_pending_section(heading, native):
    page = NATIVE if native else BASE
    for note in ([], [("Confira a movimentação no extrato de conta corrente.", .03, .18)]):
        assert movements(read(page + note, native=native)) == EXPECTED
        with pytest.raises(PdfFinancialValidationError, match="efetiv"):
            read(page + note + [(heading, .03, .14)], native=native)
        with pytest.raises(PdfFinancialValidationError, match="efetiv"):
            read(page + note + [("Situação: Pendente ou efetivada", .62, .37)], native=native)


@pytest.mark.parametrize("state", ["Cancelada", "Agendada", "Não realizada", "Pendente", "Simulada"])
@pytest.mark.parametrize("native", [True, False])
def test_pf01_pf02_only_settled_rows_change_cash(state, native):
    # In the native control, both totals and daily balances exclude the extra row.
    page = (NATIVE if native else BASE) + [("Situação", .79, .25), ("Efetivada", .79, .35), ("Liquidada", .79, .62)]
    extra = posting(.42, "10:30", "OESTE", "Enviado", "- 8,90")
    before = movements(read(page, native=native))
    assert before == EXPECTED
    assert movements(read(page + extra + [(state, .79, .42)], native=native)) == before
    if not native:
        after = read(page + extra + [("Concluída", .79, .42)])
        assert movements(after) == [before[0], ("2026-08-04", -8.9, "Pix OESTE Enviado"), before[1]]


def test_pf03_pf10_reversal_preserves_both_signed_occurrences():
    debit = posting(.40, "10:23", "LOJA", "Compra", "- 7,51")
    refund = posting(.45, "10:48", "LOJA", "Devolução", "+ 7,51", "Estorno")
    before = movements(read(BASE))
    result = read(BASE + debit + refund + [("Status: Efetivada", .67, .415), ("Situação: Liquidada", .67, .465)])
    pair = [("2026-08-04", -7.51, "Pix LOJA Compra"), ("2026-08-04", 7.51, "Estorno LOJA Devolução")]
    assert movements(result) == [before[0], *pair, before[1]]
    assert len({r.source_line for r in result.canonical_transactions}) == 4


@pytest.mark.parametrize("detail", ["Tarifa de cancelamento", "Estorno efetivado", "Simulação de frete", "Pedido cancelado"])
def test_pf04_pf11_free_text_is_not_a_status_column(detail):
    original = movements(read(NATIVE, native=True))
    changed = [(detail if t == "Enviado" else t, x, y) for t, x, y in NATIVE]
    assert movements(read(changed, native=True)) == [original[0], (*original[1][:2], "Pix SUL " + detail)]


def sheets(a, b):
    def owner(number):
        return [("Conta de pagamento", .03, .10), ("Nº " + number, .29, .10)] if number else []

    return [HEADER + owner(a) + SUMMARY + DAY1 + FIRST + CLOSE1, HEADER + owner(b) + DAY2 + SECOND + CLOSE2]


def test_pf05_pf06_account_permutations_cannot_change_owner_despite_matching_controls():
    for a, b in permutations(["0213-1", "0213-2", "0214-1"], 2):
        assert movements(read(*sheets(a, a), native=True)) == EXPECTED
        with pytest.raises(PdfFinancialValidationError, match="conta"):
            read(*sheets(a, b), native=True)
        with pytest.raises(PdfFinancialValidationError, match="conta"):
            read(NATIVE + [("Conta: " + a, .03, .12), ("Conta: " + b, .03, .53)], native=True)


@pytest.mark.parametrize("second", ["12.345-6", "123456", "12 345-6", ""])
def test_pf07_equivalent_or_absent_account_on_continuation(second):
    pages = sheets("12345-6", second)
    assert movements(read(*pages, native=True)) == movements(read(NATIVE, native=True))
    result = build_default_conversion_pipeline().run(
        filename="grid.pdf", raw_bytes=grid_pdf(ordered(*pages)), analysis_id="an_grid",
    ).analysis_data
    assert result.account_number == "12345-6"
    assert [r.source_page for r in result.preview_transactions] == [1, 2]


@pytest.mark.parametrize("a,b", [
    ("Agência: 0011 Conta: 7001", "Agência: 0012 Conta: 7001"),
    ("Banco: 123", "Banco: 124"), ("Conta: ***134", "Conta: ***234"),
    ("Conta: 000134", "Conta: ***134"), ("Conta: 00134", "Conta: 134"),
])
def test_conflicting_or_unverifiable_identity_in_ocr(a, b):
    first = HEADER + [(a, .03, .1)] + DAY1 + FIRST
    second = HEADER + DAY2 + SECOND
    assert movements(read(first, second)) == EXPECTED
    with pytest.raises(PdfFinancialValidationError, match="conta"):
        read(first, second + [(b, .03, .1)])


@pytest.mark.parametrize("native", [True, False])
@pytest.mark.parametrize("offset", [.01, .025, .04])
def test_pf08_name_after_new_day_belongs_to_its_first_posting(native, offset):
    page = NATIVE if native else BASE
    moved = [(t, x, .56 + offset if t == "SUL" else y) for t, x, y in page]
    result = read(moved, native=native)
    assert movements(result) == movements(read(page, native=native)) == EXPECTED
    source = result.source_extraction.pages[0]
    name = next(line for line in source.lines if line.text == "SUL")
    assert [(1, name.line_index) in r.source_line_refs for r in result.canonical_transactions] == [False, True]


def test_pf09_wrapped_reference_and_explicit_page_continuation_keep_their_owner():
    detail = "Continuação: DOC 817"
    ref = (detail, .62, .375)
    inline = read([(t + " " + detail if t == "Recebido" else t, x, y) for t, x, y in BASE])
    assert movements(read(BASE + [ref])) == movements(inline)
    pages = ordered(HEADER + DAY1 + FIRST, HEADER + [(detail, .62, .28)] + DAY2 + SECOND)
    result = parse_infinitepay(ocr(pages))
    assert [r.transaction.description for r in result.rows] == [t.description for t in inline.transactions]
    assert (2, 1 + pages[1].index((detail, .62, .28))) in result.rows[0].source_line_refs
    assert result.rows[0].source_page == 1


@pytest.mark.parametrize("extra", [
    [("Situação: Cancelada", .68, .37), ("Status: Efetivada", .68, .39)],
    [("OUTRO NOME", .43, .59)], [("Status", .79, .25), ("Liquidada", .79, .35)],
    [("Subtotal", .23, .48), ("SEM DONO", .43, .51)], [("Status: Pendente", .65, .59)],
])
def test_pf12_ambiguous_evidence_cannot_be_exported(extra):
    assert movements(read(BASE)) == EXPECTED
    with pytest.raises(PdfFinancialValidationError):
        read(BASE + extra)


def test_exclusion_conflicting_with_printed_totals_is_not_an_arithmetic_warning():
    assert movements(read(NATIVE, native=True)) == EXPECTED
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        read(NATIVE + [("Situação: Cancelada", .68, .37)], native=True)


def test_account_guard_survives_independent_period_parsing():
    def block(month, account):
        return HEADER + [
            ("Extrato bancário", .04, .02), (f"Período: 01/{month}/2026 a 28/{month}/2026", .04, .05),
            ("Conta de pagamento", .03, .1), ("Nº " + account, .25, .1), ("Saldo inicial", .31, .12),
        ] + (DAY1 + FIRST if month == "08" else [("04 Set, 2026", .03, .3)] + SECOND)

    first = block("08", "7213-6")
    same = read(first, block("09", "72136"))
    assert [(t.date, t.amount) for t in same.transactions] == [("2026-08-04", 42), ("2026-09-04", -13)]
    with pytest.raises(PdfFinancialValidationError, match="conta"):
        read(first, block("09", "7213-7"))


def test_pf11_excluded_section_ends_at_next_confirmed_section():
    extra = posting(.43, "10:37", "LESTE", "Compra", "- 4,08")
    for label in ("Transações canceladas", "Operações agendadas"):
        mixed = NATIVE + [(label, .03, .39), ("Movimentações efetivadas", .03, .46)] + extra
        assert movements(read(mixed, native=True)) == movements(read(NATIVE, native=True))


def test_unsettled_day_with_unchanged_checkpoint_preserves_adjacent_days():
    extra = posting(.82, "13:00", "LOJA", "Compra", "- 4,08")
    page = NATIVE + extra + [("06 Ago, 2026", .03, .77), ("Situação: Cancelada", .63, .84),
                             ("Saldo do dia", .23, .88), ("+ 129,00", .91, .88)]
    assert movements(read(page, native=True)) == movements(read(NATIVE, native=True))
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        read(page[:-1] + [("+ 124,92", .91, .88)], native=True)


def test_repeated_columns_cannot_hide_another_account_or_change_the_status_column():
    second_header = [(t, x, .53) for t, x, y in HEADER if y == .25]
    first = NATIVE + [("Conta: 4000", .40, .06)]
    assert movements(read(first, native=True)) == EXPECTED
    with pytest.raises(PdfFinancialValidationError, match="conta"):
        read(first + second_header + [("Conta: 4999", .40, .516)], native=True)
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        read(first + second_header + [("Situação", .79, .53), ("Cancelada", .79, .62)], native=True)


def test_same_day_ambiguous_name_or_status_does_not_attach_to_previous_posting():
    page = HEADER + DAY1 + FIRST + [c for c in SECOND if c[0] != "SUL"]
    assert [t.description for t in read(page).transactions] == [EXPECTED[0][2], "Pix Enviado"]
    with pytest.raises(PdfFinancialValidationError):
        read(page + [("SUL", .43, .59)])
    with pytest.raises(PdfFinancialValidationError):
        read(page + [("Situação", .79, .25), ("Liquidada", .79, .35), ("Cancelada", .79, .59)])


@pytest.mark.parametrize("text", ["Pix cancelado", "Pagamento não realizado", "Transferência agendada"])
def test_explicit_operation_type_qualifier_is_not_a_counterparty(text):
    # Keep the current column order (type, wrapped name, detail) for FITID V2.
    assert movements(read(BASE + [(text, .43, .37)])) == [
        ("2026-08-04", 42, f"Pix NORTE {text} Recebido"), EXPECTED[1],
    ]
    modified = [(text if t == "Pix" and y == .35 else t, x, y) for t, x, y in BASE]
    assert movements(read(modified)) == EXPECTED[1:]


def test_explicit_status_without_position_is_not_discarded():
    from dataclasses import replace

    source = ocr(ordered(BASE + [("Status: Não efetivada", .03, .15)]))
    page = source.pages[0]
    page = replace(page, lines=[replace(c, bbox=None) if c.text.startswith("Status") else c for c in page.lines])
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        parse_infinitepay(replace(source, pages=[page]))


def test_split_owner_fields_and_qualified_status_on_later_page():
    first = HEADER + DAY1 + FIRST + [("Agência", .03, .10), ("0012", .15, .10),
                                    ("Conta", .32, .10), ("0056-8", .45, .10)]
    second = HEADER + DAY2 + SECOND
    assert movements(read(first, second + [("Ag. 0012 C/C 00568", .04, .10)])) == EXPECTED
    with pytest.raises(PdfFinancialValidationError, match="conta"):
        read(first, second + [("Ag. 0012 C/C 00569", .04, .10)])
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        read(first, second + [("Relatório de movimentações - Simulação", .04, .10)])


def test_contradictory_global_status_and_transaction_or_unresolved_reversal():
    for fields in (
        [("Situação: Efetivada", .03, .1), ("Status: Cancelada", .62, .37)],
        [("Situação da operação", .79, .25), ("Efetivada", .79, .35), ("Estornada", .79, .62)],
    ):
        with pytest.raises(PdfFinancialValidationError, match="efetiv"):
            read(BASE + fields)


def test_cross_page_continuation_cannot_cross_a_new_section():
    first = HEADER + DAY1 + FIRST
    second = HEADER + [("Subtotal", .23, .27), ("Continuação: REF 913", .62, .31)] + DAY2 + SECOND
    with pytest.raises(PdfFinancialValidationError):
        read(first, second)


def test_name_of_counterparty_does_not_act_as_status_or_footer():
    for name in ("Status Serviços", "Página Azul", "Total", "Conta Certa"):
        changed = [(name if t == "SUL" else t, x, y) for t, x, y in NATIVE]
        assert movements(read(changed, native=True)) == [EXPECTED[0], (*EXPECTED[1][:2], f"Pix {name} Enviado")]


def test_status_column_before_description_and_vertical_identifiers():
    columns = [("Agência", .03, .08), ("Conta", .25, .08), ("0012", .03, .11), ("0010-9", .25, .11)]
    table = [("Status", .17, .25), ("Cancelada", .17, .35), ("Concluída", .17, .62)]
    assert movements(read(BASE + columns + table)) == EXPECTED[1:]
    with pytest.raises(PdfFinancialValidationError, match="conta"):
        read(HEADER + columns + DAY1 + FIRST, HEADER + [("Conta: 0010-8", .03, .08)] + DAY2 + SECOND)


def test_duplicate_status_or_unresolved_section_transition_is_ambiguous():
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        read(BASE + [("Status", .79, .25), ("Efetivada", .79, .35), ("Efetivada", .79, .352),
                     ("Liquidada", .79, .62)])
    with pytest.raises(PdfFinancialValidationError, match="efetiv"):
        read(HEADER + DAY1 + FIRST + [("Transações canceladas", .03, .38)]
             + posting(.43, "10:37", "LESTE", "Compra", "- 4,08"), HEADER + DAY2 + SECOND)


@pytest.mark.parametrize("heading", [
    "Transações canceladas (1)", "Agendamentos", "Próximos lançamentos", "Pagamentos programados",
    "Operações não processadas", "Movimentações a liquidar",
])
def test_common_unposted_section_still_excludes_signed_rows(heading):
    assert movements(read(BASE + [(heading, .03, .53)])) == EXPECTED[:1]


def test_account_between_groups_is_not_a_wrapped_description():
    with pytest.raises(PdfFinancialValidationError, match="conta"):
        read(BASE + [("Conta: 321-1", .03, .1), ("Conta: 453-9", .23, .535)])


def test_detached_status_cannot_cancel_the_preceding_row():
    page = HEADER + DAY1 + FIRST + SECOND
    with pytest.raises(PdfFinancialValidationError):
        read(page + [("Status: Cancelada", .62, .605)])
    shifted = [(text, x, .605 if text == "Enviado" else y) for text, x, y in page]
    assert movements(read(shifted)) == movements(read(page))


@pytest.mark.parametrize("native", [True, False])
@pytest.mark.parametrize("label", ["Titular: Empresa", "CPF: 000.000.000-0", "CNPJ: 00.000.000/0000-0"])
def test_conflicting_holder_despite_equal_account_and_balanced_movements(native, label):
    first, second = sheets("1001-2", "1001-2") if native else (HEADER + DAY1 + FIRST, HEADER + DAY2 + SECOND)
    with pytest.raises(PdfFinancialValidationError, match="conta"):
        read(first + [(label + "1", .03, .06)], second + [(label + "2", .03, .06)], native=native)
