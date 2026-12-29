"""The same sequence of words can occupy different cells in a bank statement."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.h3_finance.statements import BUSINESS, BUSINESS_HEADER, positioned

HEADER = " ".join(BUSINESS_HEADER)
CONTROL = ("08/03/2025", "PIX RECEBIDO", "888002", "Crédito", "8,00", "78,00")
BEFORE = (" ".join(CONTROL), "08/03/2025 SALDO DO DIA 78,00")


def physical(first, *, shuffled=False):
    return positioned_pdf(positioned(((*BUSINESS, BUSINESS_HEADER, first, CONTROL),)), shuffled=shuffled)


def read(raw):
    result = parse_pdf_transactions(raw)
    assert result.parse_metrics["selected_parser"] == "layout_specific_modern_accounts"
    return [(t.amount, t.description, t.external_reference_id, t.source_page, t.source_line)
            for t in result.canonical_transactions]


@pytest.mark.parametrize("shuffled", [False, True])
@pytest.mark.parametrize("signed", [False, True])
def test_identical_words_different_cells(shuffled, signed):
    value, balance = ("-27,13", "50,87") if signed else ("27,13", "105,13")
    a = ("09/03/2025", "TARIFA CARTÃO", "1234", "CRÉDITO", value, balance)
    b = (a[0], "TARIFA CARTÃO 1234 CRÉDITO", "", "", value, balance)
    assert " ".join(a).split() == " ".join(b).split()
    with pytest.raises(PdfFinancialValidationError):
        read(physical(a if signed else b, shuffled=shuffled))
    expected = (-27.13, b[1], None) if signed else (27.13, a[1], "1234")
    assert read(physical(b if signed else a, shuffled=shuffled)) == [
        (*expected, 1, 8), (8, "PIX RECEBIDO", "888002", 1, 9)]


@pytest.mark.parametrize("kind,value", [("Crédito", "-27,13"), ("Débito", "+27,13"), ("Crédito", "27,13 D"),
                                        ("", "27,13"), ("Débito", "27,13 C")])
def test_conflicts_block_entire_statement(kind, value):
    line = f"09/03/2025 AJUSTE LOCAL 444 {kind} {value} 105,13"
    with pytest.raises(PdfFinancialValidationError):
        read(generate_native_text_pdf([(*BUSINESS, HEADER, *BEFORE, line)]))


@pytest.mark.parametrize("ref", ["12", "00881", ""])
@pytest.mark.parametrize("split", [False, True])
def test_compact_declared_fields(ref, split):
    start, end = "09/03/2025 AJUSTE DE DÉBITO", f"{ref} Crédito 27,13 105,13"
    lines = (start, end) if split else (start + " " + end,)
    assert read(generate_native_text_pdf([(*BUSINESS, HEADER, *lines, *BEFORE)]))[0] == (
        27.13, "AJUSTE DE DÉBITO", ref or None, 1, 8)


@pytest.mark.parametrize("heading", ["Data Descrição Valor Saldo", "Dia Descrição Valor Saldo"])
def test_replaced_grid_does_not_consume_memo(heading):
    line = "09/03/2025 PAGAMENTO CARTÃO 4321 CRÉDITO 27,13 50,87"
    rows = read(generate_native_text_pdf([(*BUSINESS, HEADER, *BEFORE, heading, line)]))
    assert rows[-1] == (-27.13, "PAGAMENTO CARTÃO 4321 CRÉDITO", None, 1, 11)


@pytest.mark.parametrize("value", ["(10,87 D)", "R$ (10,87)"])
def test_accounting_debit_after_repeated_header(value):
    line = f"09/03/2025 ESTORNO AJUSTE 117 Débito {value} 67,13"
    rows = read(generate_native_text_pdf([(*BUSINESS, HEADER, *BEFORE), (HEADER, line)]))
    assert rows[-1][:4] == (-10.87, "ESTORNO AJUSTE", "117", 2)


@pytest.mark.parametrize("repeat", [False, True])
def test_adjacent_continuation_with_matching_fields(repeat):
    tail = ("09/03/2025 ESTORNO PAGAMENTO 555123 Crédito 27,13 105,13",)
    pages = [(*BUSINESS, HEADER, *BEFORE), (HEADER, *tail) if repeat else tail]
    assert read(generate_native_text_pdf(pages))[-1] == (27.13, "ESTORNO PAGAMENTO", "555123", 2, 1 + repeat)


def test_pending_section_does_not_reopen_on_header():
    future = "09/03/2025 PAGAMENTO CARTÃO 4321 CRÉDITO 27,13 50,87"
    pages = [(*BUSINESS, HEADER, *BEFORE, "Movimentações futuras", HEADER, future)]
    assert read(generate_native_text_pdf(pages)) == [(8, "PIX RECEBIDO", "888002", 1, 8)]


@pytest.mark.parametrize("tail", ["SAQUE LOJA 886622 Débito  150,00",
                                  "PAGAMENTO CARTÃO 1234 CRÉDITO   30,00 150,00"])
def test_empty_compact_cells_do_not_shift_adjacent_fields(tail):
    with pytest.raises(PdfFinancialValidationError):
        read(generate_native_text_pdf([(*BUSINESS, HEADER, *BEFORE, "09/03/2025 " + tail)]))


def test_explicit_sign_with_blank_compact_fields():
    line = "09/03/2025 PAGAMENTO CARTÃO 1234 CRÉDITO   -30,00 48,00"
    assert read(generate_native_text_pdf([(*BUSINESS, HEADER, *BEFORE, line)]))[-1] == (
        -30, "PAGAMENTO CARTÃO 1234 CRÉDITO", None, 1, 10)


@pytest.mark.parametrize("tail", ["", "Página 2 de 2"])
def test_continuation_is_independent_of_reference_width(tail):
    first = (*BUSINESS, HEADER, "07/03/2025 SALDO INICIAL 70,00", *BEFORE)
    second = ("09/03/2025 ESTORNO DE PAGAMENTO 321 Crédito 30,00 108,00",)
    if tail:
        second = (tail, *second)
    assert read(generate_native_text_pdf((first, second))) == [
        (8, "PIX RECEBIDO", "888002", 1, 9), (30, "ESTORNO DE PAGAMENTO", "321", 2, len(second))]
    with pytest.raises(PdfFinancialValidationError):
        read(generate_native_text_pdf((first, (*second[:-1], second[-1].replace(" 30,00", " -30,00")))))


def test_explicit_type_makes_optional_balance_and_merchant_unambiguous():
    first = "09/03/2025 TOTAL EXPRESS 888003 Débito 27,13"
    pages = [(*BUSINESS, HEADER, first, "09/03/2025 SALDO DO DIA 50,87", *BEFORE)]
    assert read(generate_native_text_pdf(pages))[0] == (-27.13, "TOTAL EXPRESS", "888003", 1, 8)


@pytest.mark.parametrize("repeat", [False, True])
def test_positioned_continuation_across_pages(repeat):
    first = (*BUSINESS, BUSINESS_HEADER, CONTROL, ("09/03/2025", "ESTORNO TARIFA", "", "", "", ""))
    tail = ("", "", "003", "Crédito", "27,13", "105,13")
    second = (BUSINESS_HEADER, tail) if repeat else (tail,)
    assert read(positioned_pdf(positioned((first, second)), shuffled=True))[-1] == (
        27.13, "ESTORNO TARIFA", "003", 1, 9)


def test_positioned_empty_value_and_ambiguous_column_boundary():
    row = ("09/03/2025", "ESTORNO", "003", "Crédito", "", "105,13")
    with pytest.raises(PdfFinancialValidationError):
        read(physical(row))
    cells = positioned(((*BUSINESS, BUSINESS_HEADER, (*row[:4], "27,13", row[-1]), CONTROL),))[0]
    with pytest.raises(PdfFinancialValidationError):
        read(positioned_pdf([[(345 if t == "003" else x, y, t) for x, y, t in cells]]))


def test_right_aligned_values_and_wrapped_fields():
    start = ("09/03/2025", "PAGAMENTO", "226688", "Débito", "", "")
    tail = ("", "", "", "", "30,00", "48,00")
    cells = positioned(((*BUSINESS, BUSINESS_HEADER, CONTROL, start, tail),))[0]
    raw = positioned_pdf([[(x - 10 if t in tail[4:] else x, y, t) for x, y, t in cells]])
    assert read(raw)[-1] == (-30, "PAGAMENTO", "226688", 1, 9)


def test_controls_and_posted_return():
    pages = [(*BUSINESS, HEADER, *BEFORE, "09/03/2025 TOTAL DO DIA +15,00 93,00",
              "09/03/2025 SALDO BLOQUEADO +15,00 93,00", "Disponível em 09/03/2025 +15,00 93,00",
              "Lançamentos futuros (1)", HEADER, "11/03/2025 COMPRA 22 Débito 12,00 66,00",
              "Lançamentos do dia", HEADER, "09/03/2025 TARIFA 123  Crédito 12,00 90,00")]
    assert read(generate_native_text_pdf(pages)) == [
        (8, "PIX RECEBIDO", "888002", 1, 8), (12, "TARIFA 123", None, 1, 18)]


def test_new_compact_grid_reverses_amount_order():
    pages = [(*BUSINESS, HEADER, *BEFORE, "Dia Descrição Saldo Valor", "09/03/2025 COMPRA 48,00 -30,00")]
    assert read(generate_native_text_pdf(pages))[-1] == (-30, "COMPRA", None, 1, 11)


@pytest.mark.parametrize("boundary", ["Conta 3210-3", "Informações complementares", "Extrato de outra seção"])
def test_no_page_carry_over_unknown_scope(boundary):
    pages = [(*BUSINESS, HEADER, *BEFORE), (boundary, "09/03/2025 TARIFA 812 Crédito 30,00 108,00")]
    with pytest.raises(PdfFinancialValidationError):
        read(generate_native_text_pdf(pages))


@pytest.mark.parametrize("shuffled", [False, True])
@pytest.mark.parametrize("order", [(0, 1, 2, 3, 4, 5), (0, 1, 3, 2, 5, 4), (0, 1, 3, 4)])
def test_opposite_memos_missing_positions_and_repetitions(order, shuffled):
    # Inverting all four signs would still produce exactly zero.
    rows = [("09/03/2025", "ESTORNO TARIFA", "0001", "C", "27,13", ""),
            ("09/03/2025", "PIX RECEBIDO", "0002", "D", "27,13", "")] * 2
    header = ("Dia", "Histórico", "Doc.", "Tipo", "Valor (R$)", "Saldo")
    table = [tuple(r[i] for i in order) for r in (header, *rows)]
    raw = positioned_pdf(positioned([(*BUSINESS, *table)]), shuffled=shuffled)
    assert read(raw) == [
        (27.13 if i % 2 == 0 else -27.13, r[1], r[2] if 2 in order else None, 1, 8+i)
        for i, r in enumerate(rows)]


@pytest.mark.parametrize("date", ["31/02/2025", "", "??/03/2025"])
def test_unowned_posting_cannot_vanish_before_conservation(date):
    with pytest.raises(PdfFinancialValidationError):
        read(physical((date, "VENDA", "003", "Crédito", "27,13", "")))


@pytest.mark.parametrize("boundary", ["Saldo do dia 78,00", "Saldo anterior 78,00", "TOTAL DO DIA 8,00", "Página 1/2",
                                      "Subtotal 8,00", "Total de créditos 8,00", "SALDO TOTAL 78,00"])
def test_controls_leave_the_grid_active(boundary):
    pages = [(*BUSINESS, HEADER, *BEFORE, boundary, "09/03/2025 PAGAMENTO 123456 Débito 30,00 48,00")]
    assert read(generate_native_text_pdf(pages))[-1] == (-30, "PAGAMENTO", "123456", 1, 11)


@pytest.mark.parametrize("heading", ["Lançamentos efetuados", "Lançamentos confirmados", "Lançamentos contabilizados"])
def test_return_after_future_section(heading):
    pages = [(*BUSINESS, HEADER, *BEFORE, "Lançamentos futuros", HEADER,
              "11/03/2025 PAGAMENTO 888777 Débito 10,00 68,00", heading, HEADER,
              "09/03/2025 PIX RECEBIDO 987654 Crédito 25,00 103,00")]
    assert [r[0] for r in read(generate_native_text_pdf(pages))] == [8, 25]


@pytest.mark.parametrize("heading", ["Lançamentos diversos", "Lançamentos", "Movimentação da conta"])
def test_ambiguous_return_after_future_section(heading):
    pages = [(*BUSINESS, HEADER, *BEFORE, "Lançamentos futuros", HEADER,
              "11/03/2025 PAGAMENTO 888777 Débito 10,00 68,00", heading, HEADER,
              "09/03/2025 PIX RECEBIDO 987654 Crédito 25,00 103,00")]
    with pytest.raises(PdfFinancialValidationError):
        read(generate_native_text_pdf(pages))


def test_merchant_is_not_a_summary_even_when_both_optional_cells_are_blank():
    line = "09/03/2025 TOTAL EXPRESS   -27,13 50,87"
    assert read(generate_native_text_pdf([(*BUSINESS, HEADER, *BEFORE, line)]))[-1] == (
        -27.13, "TOTAL EXPRESS", None, 1, 10)


@pytest.mark.parametrize("mode", ["text", "analysis"])
@pytest.mark.parametrize("children", [False, True])
def test_competing_readers_must_agree(mode, children):
    from tests.h3_finance.ownership import gateway_parser
    from tests.h3_finance.reader import render

    first = ("09/03/2025", "ESTORNO TARIFA", "012", "Crédito", "27,13", "")
    raw = physical(first)
    native = read(raw)

    def source(row):
        blocks = []
        for i, (x, y, text) in enumerate(positioned([(*BUSINESS, BUSINESS_HEADER, row, CONTROL)])[0]):
            box = dict(Left=x/600, Top=1-y/800, Width=len(text)*.007, Height=.012)
            line = dict(Id=f"l{i}", Page=1, BlockType="LINE", Text=text, Confidence=99, Geometry=dict(BoundingBox=box))
            if children:
                blocks.append(dict(line, Id=f"w{i}", BlockType="WORD"))
                line["Relationships"] = [dict(Type="CHILD", Ids=[f"w{i}"])]
            blocks.append(line)
        return mode, blocks

    evidence = source(first)
    for data in (render("ocr", evidence), raw):
        result = gateway_parser(evidence)(data)
        assert [(t.amount, t.description, t.external_reference_id, t.source_page, t.source_line)
                for t in result.canonical_transactions] == native
        assert "ESTORNO TARIFA" in result.source_page_texts[0].splitlines()[7]
    for changed in ((*first[:3], "Débito", *first[4:]), (*first[:2], "013", *first[3:])):
        with pytest.raises(PdfFinancialValidationError):
            gateway_parser(source(changed))(raw)
    for changed in ((*first[:4], "-27,13", ""), (first[0], "ESTORNO TARIFA 012 Crédito", "", "", "27,13", "")):
        with pytest.raises(PdfFinancialValidationError):
            gateway_parser(source(changed))(render("ocr", evidence))


def test_complement_and_narrative_position_do_not_become_reference_or_amount():
    header = ("Data", "Histórico", "Complemento", "Tipo", "Valor", "Saldo")
    row = ("09/03/2025", "SALDO ANTERIOR AJUSTE", "008 D", "Crédito", "27,13", "")
    extra = ("", "DA TARIFA", "", "", "", "")
    raw = positioned_pdf(positioned([(*BUSINESS, header, row, extra, BUSINESS_HEADER, CONTROL)]))
    assert read(raw) == [(27.13, "SALDO ANTERIOR AJUSTE 008 D DA TARIFA", None, 1, 8),
                         (8, "PIX RECEBIDO", "888002", 1, 11)]


@pytest.mark.parametrize("value", ["-27,13-", "27,13 C D", "(27,13", "27,13)", "-27,13 C"])
def test_damaged_marks_cannot_be_repaired_by_the_type(value):
    with pytest.raises(PdfFinancialValidationError):
        read(physical(("09/03/2025", "PIX RECEBIDO", "88", "Débito", value, "50,87")))


@pytest.mark.parametrize("changed,x", [("5,00", 508), ("C", 345)])
def test_misplaced_position_or_type_cannot_fill_a_neighbor(changed, x):
    row = ("09/03/2025", "AJUSTE", "", "C", "" if changed == "5,00" else "-27,13", "5,00")
    cells = positioned([(*BUSINESS, BUSINESS_HEADER, CONTROL, row)])[0]
    with pytest.raises(PdfFinancialValidationError):
        read(positioned_pdf([[(x if text == changed else left, y, text) for left, y, text in cells]]))


@pytest.mark.parametrize("different", [False, True])
def test_repeated_heading_does_not_authorize_a_second_owner(different):
    owner = "Agência 1000 Conta 1111-1"
    pages = [(*BUSINESS, owner, HEADER, *BEFORE),
             ("Agência 1000 Conta 2222-2" if different else owner, HEADER, "09/03/2025 ESTORNO TARIFA 888003 Crédito 27,13")]
    if different:
        with pytest.raises(PdfFinancialValidationError):
            read(generate_native_text_pdf(pages))
    else:
        assert [r[0] for r in read(generate_native_text_pdf(pages))] == [8, 27.13]


def test_uniform_text_delimiters_preserve_optional_fields():
    row = ("09/03/2025", "ESTORNO TARIFA", "", "Crédito", "27,13", "105,13")
    lines = ["  ".join(r) for r in (BUSINESS_HEADER, CONTROL, row)]
    assert read(generate_native_text_pdf([(*BUSINESS, *lines)]))[-1] == (27.13, row[1], None, 1, 9)


def test_type_and_cent_fragments_stay_in_their_physical_cell():
    row = ("09/03/2025", "ESTORNO TARIFA", "012", "Cré", "27,", "")
    cells = positioned([(*BUSINESS, BUSINESS_HEADER, row, CONTROL)])[0]
    cells.extend([(376, 658, "dito"), (456, 658, "13")])
    assert read(positioned_pdf([cells], shuffled=True))[0] == (27.13, row[1], "012", 1, 8)


@pytest.mark.parametrize("label", ["SALDO ANTERIOR", "SALDO DO DIA", "TOTAL DE CRÉDITOS"])
def test_control_is_not_a_posting_even_when_it_has_type_and_document(label):
    row = ("07/03/2025", label, "000000", "Crédito", "70,00", "70,00")
    for raw in (physical(row), generate_native_text_pdf([(*BUSINESS, HEADER, " ".join(row), *BEFORE)])):
        assert [r[0] for r in read(raw)] == [8]


@pytest.mark.parametrize("row", [
    ("09/03/2025", "AJUSTE", "888003", "Crédito", "", "105,13"),
    ("09/03/2025", "PAGAMENTO CARTÃO 1234 CRÉDITO", "", "", "27,13", "105,13"),
])
def test_compact_header_does_not_prove_physical_column_anchors(row):
    with pytest.raises(PdfFinancialValidationError):
        read(positioned_pdf(positioned([(*BUSINESS, HEADER, CONTROL, row)])))


@pytest.mark.parametrize("title", ["Lançamentos futuros (1):", "Lançamentos futuros a partir de 11/03/2025",
                                   "Lançamentos agendados", "Operações agendadas"])
def test_currency_sign_survives_grid_change_and_scheduled_items(title):
    pages = [(*BUSINESS, HEADER, *BEFORE, "Data Descrição Valor Saldo", "09/03/2025 PAGAMENTO R$ +27,13",
              title, HEADER, "12/03/2025 PAGAMENTO 888004 Débito 15,00 63,00")]
    assert [r[0] for r in read(generate_native_text_pdf(pages))] == [8, 27.13]


def test_second_compact_posting_cannot_replace_the_first_amount():
    second = "09/03/2025 COMPRA 002 Débito 27,13 50,87"
    with pytest.raises(PdfFinancialValidationError):
        read(generate_native_text_pdf([(*BUSINESS, HEADER, BEFORE[0] + " " + second)]))
