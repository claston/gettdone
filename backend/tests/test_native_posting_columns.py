"""The value and the position are independently printed cells, even on a crowded line."""
from decimal import Decimal

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.fixtures.positioned_cash_statements import positioned_pdf


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")


def grid(*, overlap=True, reverse=True):
    # The amount always has a separate PDF text object. The long detail
    # intentionally extends into that cell, just as a clipped spreadsheet can.
    memo = "FERRAMENTAS DO ATELIE DA COLINA AZUL" if overlap else "COLINA"
    rows = [
        ("02/05/2033", "COMPRA", memo, "-9", "91,00"),
        ("03/05/2033", "COMPRA", "ARGILA", "-2,5", "88,50"),
        ("03/05/2033", "VENDA", memo, "3,25", "91,75"),
        ("04/05/2033", "COMPRA", "TECIDO", "-3,25", "88,50"),
    ]
    if reverse:
        rows.reverse()
    header = [(30, 774, "Extrato Conta Corrente"), (30, 759, "Conta"), (110, 759, "8172753"),
              (30, 744, "Período"), (110, 744, "01/05/2033 a 31/05/2033"),
              (30, 729, "Saldo"), (110, 729, "12,71")]
    columns = [30, 140, 270, 393, 500]
    titles = ["Data Lançamento", "Histórico", "Descrição", "Valor", "Saldo"]
    header.extend((x, 707, t) for x, t in zip(columns, titles))
    pages = [header, []]
    for i, row in enumerate(rows):
        pages[i // 2].extend((x, 688 - 16 * (i % 2), value) for x, value in zip(columns, row))
    return pages, rows


def amount(value):
    return Decimal(value.replace(",", "."))


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("overlap", [True, False])
@pytest.mark.parametrize("shuffled", [True, False])
def test_short_decimals_and_long_details_preserve_both_columns(reverse, overlap, shuffled):
    pages, expected = grid(overlap=overlap, reverse=reverse)
    result = build_default_conversion_pipeline().run(
        filename="postings.pdf", raw_bytes=positioned_pdf(pages, shuffled=shuffled), analysis_id="grid")
    a = result.analysis_data
    result.publication.check(a)
    for rows in (a.preview_transactions, a.report_transactions):
        assert [(r.date, r.description, Decimal(str(r.amount)), Decimal(str(r.running_balance)),
                 r.document_number, r.source_page) for r in rows] == [
            ("2033-05-" + day[:2], f"{label} {detail}", amount(value), amount(position), None, i // 2 + 1)
            for i, (day, label, detail, value, position) in enumerate(expected)]
        assert all(r.source_regions for r in rows)
        assert ["native_amount_overlap" in r.warning_types for r in rows] == [
            overlap and "COLINA" in e[2] for e in expected]
    assert (a.bank_code, a.account_number, a.bank_branch) == (None, "8172753", None)
    assert a.opening_balance is None and a.closing_balance is None
    metrics = a.pdf_processing_metrics
    assert metrics["printed_balance_checks"] == 3
    assert not metrics.get("balance_consistency_failed")
    assert not metrics["financial_controls_validated"]
    assert metrics["export_recommendation"] == "review_recommended"
    guidance = build_pdf_review_guidance(a)
    assert ("texto sobre o valor" in guidance["message"]) is overlap
    assert "saldos inicial e final" in guidance["message"]


@pytest.mark.parametrize("before,after", [
    ("-9", ""), ("-2,5", "-2,505"), ("-2,5", "- 2,x"),
    ("VENDA", "SALDO DO DIA"), ("COMPRA", "PIX AGENDADO"),
    ("04/05/2033", "04/06/2033"), ("02/05/2033", "31/02/2033"),
])
def test_column_ambiguity_does_not_fall_back_to_the_running_balance(before, after):
    pages, _ = grid()
    data = positioned_pdf([[(x, y, after if t == before else t) for x, y, t in page] for page in pages])
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(data)


def test_duplicate_amount_and_second_account_are_not_continuations():
    for extra in [(400, 688, "-2,5"), (25, 720, "Conta 1884343")]:
        pages, _ = grid()
        pages[1].append(extra)
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(positioned_pdf(pages))


def test_compensating_changes_cannot_rewrite_printed_amounts_or_hide_bad_intervals():
    pages, _ = grid()
    mutations = {"-3,25": "-3,26", "3,25": "3,26"}
    data = positioned_pdf([[(x, y, mutations.get(t, t)) for x, y, t in page] for page in pages])
    parsed = parse_pdf_transactions(data)
    assert [Decimal(str(r.amount)) for r in parsed.transactions] == list(map(amount, ["-3,26", "3,26", "-2,5", "-9"]))
    assert parsed.parse_metrics["printed_interval_discrepancies"] == 2
    assert parsed.parse_metrics["statement_validation_failed"]
    assert parsed.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("field", ["COMPRA", "ARGILA"])
def test_unsettled_primary_or_detail_cell_cannot_confirm_a_payment(field):
    pages, _ = grid()
    pages = [[(x, y, "PAGAMENTO AGENDADO" if t == field else t) for x, y, t in p] for p in pages]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


def test_missing_coverage_and_embedded_payment_note_keep_readable_movements_under_review():
    pages, _ = grid(overlap=False)
    pages[0] = [cell for cell in pages[0] if cell[1] != 744]
    pages = [[(x, y, "NOTA PAGAMENTO AGENDADO" if t == "ARGILA" else t) for x, y, t in p] for p in pages]
    a = build_default_conversion_pipeline().run(
        filename="note.pdf", raw_bytes=positioned_pdf(pages), analysis_id="note").analysis_data
    assert len(a.report_transactions) == 4
    assert a.report_transactions[2].description == "COMPRA NOTA PAGAMENTO AGENDADO"
    assert a.pdf_processing_metrics["document_period_unavailable"]
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    assert "período completo" in build_pdf_review_guidance(a)["message"]


@pytest.mark.parametrize("branch", ["0112-X", "0112-0", "0112"])
def test_full_agency_survives_the_single_native_header_and_overlapping_detail(branch):
    pages, _ = grid()
    pages[0].append((255, 759, "Agência " + branch))
    flow = build_default_conversion_pipeline().run(
        filename="grade.pdf", raw_bytes=positioned_pdf(pages), analysis_id="agency")
    a = flow.analysis_data
    flow.publication.check(a)
    assert (a.bank_branch, a.account_number) == (branch, "8172753")
    assert "sobre o valor" in build_pdf_review_guidance(a)["message"]


@pytest.mark.parametrize("header", [None, "0112-X", "0112-4"])
@pytest.mark.parametrize("third_party", ["AGÊNCIA 0765-X", "AGÊNCIA 0765"])
def test_payee_branch_in_detail_column_is_never_the_ofx_owner(header, third_party):
    pages, _ = grid(overlap=False)
    if header:
        pages[0].append((255, 759, "Agência " + header))
    pages[1] = [(x, y, third_party if text == "ARGILA" else text) for x, y, text in pages[1]]
    a = build_default_conversion_pipeline().run(
        filename="conta.pdf", raw_bytes=positioned_pdf(pages), analysis_id="detail").analysis_data
    assert (a.bank_branch, a.account_number) == (header, "8172753")
    expected = "COMPRA AGENCIA 0765 X" if third_party.endswith("-X") else "COMPRA AGENCIA 0765"
    assert a.report_transactions[2].description == expected


def test_same_day_reverse_chain_does_not_supply_global_balances():
    pages, _ = grid()
    pages = [[(x, y, "03/05/2033" if t.endswith("/05/2033") and len(t) == 10 else t)
              for x, y, t in page] for page in pages]
    a = build_default_conversion_pipeline().run(
        filename="intraday.pdf", raw_bytes=positioned_pdf(pages), analysis_id="day").analysis_data
    assert a.opening_balance is None and a.closing_balance is None
    assert a.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    assert not a.pdf_processing_metrics.get("balance_consistency_failed")
    assert [r.source_page for r in a.report_transactions] == [1, 1, 2, 2]


@pytest.mark.parametrize("status", ["CANCELADO", "REJEITADO", "NÃO REALIZADO", "NÃO EFETIVADO",
                                    "EM ANÁLISE", "PENDENTE", "ESTORNO CANCELADO", "RECUSADO", "PROGRAMADO",
                                    "NÃO PROCESSADO", "A LIQUIDAR"])
def test_description_can_invalidate_the_operation_status(status):
    pages, _ = grid()
    pages = [[(x, y, {"COMPRA": "PIX", "ARGILA": status}.get(t, t)) for x, y, t in p] for p in pages]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("shuffled", [False, True])
@pytest.mark.parametrize("title", ["Extrato Conta Corrente", "Extrato de Conta Corrente", "Extrato Conta-Corrente"])
def test_two_objects_can_label_one_date_column(shuffled, title):
    pages, _ = grid()
    pages[0] = [(x, y, {"Data Lançamento": "Data", "Extrato Conta Corrente": title}.get(t, t))
                for x, y, t in pages[0]]
    pages[0].append((49, 707, "Lançamento"))
    result = parse_pdf_transactions(positioned_pdf(pages, shuffled=shuffled))
    assert [t.amount for t in result.transactions] == [-3.25, 3.25, -2.5, -9.0]


def test_flat_title_without_physical_column_alignment_cannot_delegate_to_the_last_amount():
    pages, _ = grid()
    pages[0] = [(x, y, text) for x, y, text in pages[0] if y != 707]
    pages[0].append((30, 707, "Data Lançamento Histórico Descrição Valor Saldo"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("change", [
    {"ARGILA": ""}, {"COMPRA": ""}, {"-9": "-R$ 9,00"}, {"-9": "R$ -9,00"}, {"-9": "-9,000"},
    {"01/05/2033 a 31/05/2033": "de 01/05/2033 até 31/05/2033"}, {"8172753": "8172753-03"},
    {"8172753": "8172753-3 Agência 2244"},
])
def test_optional_cells_and_explicit_header_variants_preserve_both_amounts(change):
    pages, _ = grid(overlap=False)
    pages = [[(x, y, change.get(t, t)) for x, y, t in page] for page in pages]
    a = build_default_conversion_pipeline().run(
        filename="variant.pdf", raw_bytes=positioned_pdf(pages), analysis_id="cells").analysis_data
    assert [r.amount for r in a.report_transactions] == [-3.25, 3.25, -2.5, -9.0]
    assert [r.running_balance for r in a.report_transactions] == [88.5, 91.75, 88.5, 91.0]
    assert a.report_transactions[2].description == " ".join(filter(None, (
        change.get("COMPRA", "COMPRA"), change.get("ARGILA", "ARGILA"))))
    assert a.account_number == change.get("8172753", "8172753").split()[0]


@pytest.mark.parametrize("extra", [
    (270, 30, "Página 1 de 2"), (100, 30, "Consulte a Central de Atendimento"),
    (30, 787, "BANCO DO BRASIL S.A."), (255, 759, "Agência 2999"), (281, 774, "Emissão 01/06/2033 21:15"),
])
def test_metadata_and_page_footers_do_not_change_the_ledger(extra):
    pages, _ = grid()
    pages[0].append(extra)
    if "Página" in extra[-1]:
        pages[1].append((270, 30, "Página 2 de 2"))
    a = build_default_conversion_pipeline().run(
        filename="scope.pdf", raw_bytes=positioned_pdf(pages), analysis_id="meta").analysis_data
    assert [r.amount for r in a.preview_transactions] == [-3.25, 3.25, -2.5, -9.0]
    assert a.bank_branch == ("2999" if "Agência" in extra[-1] else None)
    assert a.bank_code == ("001" if "BANCO DO BRASIL" in extra[-1] else None)
    assert a.account_number == "8172753"


@pytest.mark.parametrize("shift", [-28, 27])
def test_either_edge_can_anchor_the_monetary_fields(shift):
    pages, _ = grid()
    data = positioned_pdf([[(x + shift if y < 700 and x >= 393 else x, y, t) for x, y, t in p] for p in pages])
    assert [r.amount for r in parse_pdf_transactions(data).transactions] == [-3.25, 3.25, -2.5, -9.0]


@pytest.mark.parametrize("reverse", [True, False])
def test_missing_position_does_not_erase_printed_cash_or_authorize_balances(reverse):
    pages, expected = grid(reverse=reverse)
    pages = [[cell for cell in p if cell[2] != "91,75"] for p in pages]
    a = build_default_conversion_pipeline().run(
        filename="position.pdf", raw_bytes=positioned_pdf(pages), analysis_id="pos").analysis_data
    assert [Decimal(str(r.amount)) for r in a.preview_transactions] == [amount(t[3]) for t in expected]
    assert [r.running_balance for r in a.report_transactions] == [
        float(amount(t[4])) if t[4] != "91,75" else None for t in expected]
    assert a.pdf_processing_metrics["printed_balance_checks"] == 2
    assert not a.pdf_processing_metrics.get("balance_consistency_failed")
    assert a.opening_balance is None and a.closing_balance is None


def test_wrapped_detail_belongs_to_the_posting_between_the_same_column_edges():
    pages, _ = grid(overlap=False)
    pages[0].append((140, 657, "LOJA VIRTUAL"))
    parsed = parse_pdf_transactions(positioned_pdf(pages))
    assert parsed.transactions[1].description == "VENDA COLINA LOJA VIRTUAL"
    assert len(parsed.transactions) == 4


@pytest.mark.parametrize("start,prefix,tail,expected", [
    (356, "-", "9,00", -9), (353, "-1.", "234,56", -1234.56), (352, "-1", "234,56", -1234.56),
    (349, "-10", "00,00", -1000), (350, "-R$ ", "9,00", -9), (393, "-", "9,00", -9),
])
def test_adjacent_monetary_objects_cannot_become_a_numeric_detail(start, prefix, tail, expected):
    pages, _ = grid()
    widths = {"-": .333, ".": .278, " ": .278, "R": .722}
    width = sum(8 * widths.get(char, .556) for char in prefix)
    pages[1] = [(x, y, t) for x, y, t in pages[1] if y != 672 or x not in (270, 393)]
    pages[1].extend([(start, 672, prefix), (start + width, 672, tail)])
    result = parse_pdf_transactions(positioned_pdf(pages))
    assert result.transactions[-1].description == "COMPRA"
    assert result.transactions[-1].amount == expected


@pytest.mark.parametrize("primary,detail", [("PIX NÃO", "EFETIVADO"), ("PIX EM", "ANÁLISE"), ("PIX A", "CONFIRMAR")])
def test_status_across_a_column_boundary_is_not_a_completed_payment(primary, detail):
    pages, _ = grid()
    pages = [[(x, y, {"VENDA": primary, "FERRAMENTAS DO ATELIE DA COLINA AZUL": detail}.get(t, t))
              for x, y, t in page] for page in pages]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("x", [468, 482, 490])
@pytest.mark.parametrize("shuffled", [False, True])
def test_split_position_cannot_create_a_posting_when_value_column_is_empty(x, shuffled):
    pages, _ = grid(overlap=False)
    pages[1] = [(left, y, t) for left, y, t in pages[1] if y != 672 or left < 393]
    pages[1].extend([(x, 672, "1"), (x + 10, 672, "234,56")])
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages, shuffled=shuffled))
    # Identical objects with the first figure inside Valor have distinct roles.
    pages[1][-2] = (393, 672, "1")
    parsed = parse_pdf_transactions(positioned_pdf(pages, shuffled=shuffled))
    assert parsed.transactions[-1].amount == 1
    assert parsed.canonical_transactions[-1].running_balance == 234.56


def right_aligned_grid():
    pages, _ = grid(overlap=False)

    def align(x, y, text):
        if y < 700 and x in (393, 500):
            width = sum(8 * {"-": .333, ",": .278}.get(char, .556) for char in text)
            x = (460 if x == 393 else 555) - width
        return x, y, text

    return [[align(*cell) for cell in page] for page in pages]


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("shuffled", [True, False])
def test_short_right_aligned_posting_uses_both_printed_edges_across_pages(reverse, shuffled):
    pages = right_aligned_grid()
    if not reverse:
        pages = [[cell for cell in pages[0] if cell[1] >= 700] + pages[1],
                 [cell for cell in pages[0] if cell[1] < 700]]
        pages = [[(x, 1360 - y if y < 700 else y, t) for x, y, t in page] for page in pages]
    pages[1].extend(cell for cell in pages[0] if cell[1] == 707)
    parsed = parse_pdf_transactions(positioned_pdf(pages, shuffled=shuffled))
    expected = [(-9, 91), (-2.5, 88.5), (3.25, 91.75), (-3.25, 88.5)]
    assert [(r.amount, r.running_balance) for r in parsed.canonical_transactions] == (
        expected[::-1] if reverse else expected)


@pytest.mark.parametrize("offset,position", [(7, 0), (0, -11), (0, -48)])
def test_short_figure_without_matching_edges_cannot_supply_missing_cash(offset, position):
    pages = right_aligned_grid()
    pages[1] = [(x + {"-9": offset, "91,00": position}.get(t, 0), y, t) for x, y, t in pages[1]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("x", [455, 459, 465])
def test_wide_position_cannot_occupy_a_missing_value(x):
    pages, _ = grid()
    pages[1] = [(x, y, "1.234.567,89") if text == "91,00" else (left, y, text)
                for left, y, text in pages[1] if text != "-9"]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("title", ["Extrato", "Extrato da Conta Corrente"])
@pytest.mark.parametrize("currency", [True, False])
def test_header_word_groups_and_currency_labels_keep_the_original_five_roles(title, currency):
    pages, _ = grid()
    labels = {"Extrato Conta Corrente": title, "Data Lançamento": "Data do Lançamento",
              "Descrição": "Descrição / Detalhe"}
    if currency:
        labels.update({"Valor": "Valor (R$)", "Saldo": "Saldo R$"})
    pages[0] = [(x, y, labels.get(t, t) if y != 729 else t) for x, y, t in pages[0]]
    if title == "Extrato":
        pages[0].append((60, 774, "Conta Corrente"))
    result = parse_pdf_transactions(positioned_pdf(pages, shuffled=True))
    assert [t.amount for t in result.transactions] == [-3.25, 3.25, -2.5, -9.0]


@pytest.mark.parametrize("x,prefix,advance,tail", [
    (438, "-12", 11.56, "34,56"), (483, "5", 4.448, "00,00"),
])
def test_a_single_number_spanning_the_divider_cannot_supply_both_value_and_position(x, prefix, advance, tail):
    pages, _ = grid(overlap=False)
    pages[1] = [c for c in pages[1] if c[2] not in ("91,00", "-9")]
    pages[1].extend([(x, 672, prefix), (x + advance, 672, tail)])
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


def test_a_split_position_retains_its_own_sign_and_whole_part():
    pages, _ = grid(overlap=False)
    pages[1] = [c for c in pages[1] if c[2] != "91,00"]
    pages[1].extend([(490, 672, "-9"), (497.112, 672, "1,00")])
    result = parse_pdf_transactions(positioned_pdf(pages))
    assert result.transactions[-1].amount == -9
    assert result.canonical_transactions[-1].running_balance == -91


@pytest.mark.parametrize("value,position", [("Valor (R$)", "Saldo R$"), ("Valor BRL", "Saldo"), ("Valor R$", "Saldo")])
def test_currency_declared_in_the_value_heading_survives_ofx_evidence_capture(value, position):
    pages, _ = grid()
    pages[0] = [(x, y, {"Valor": value, "Saldo": position}.get(t, t) if y == 707 else t) for x, y, t in pages[0]]
    a = build_default_conversion_pipeline().run(
        filename="unit.pdf", raw_bytes=positioned_pdf(pages), analysis_id="unit").analysis_data
    block, = a.ofx_evidence["blocks"].values()
    assert block["currencies"] == ["BRL"]
    assert block["currency_source"] == "reader.posting_column"


@pytest.mark.parametrize("value,position", [
    ("Valor (USD)", "Saldo (BRL)"), ("Valor (EUR)", "Saldo (EUR)"), ("Valor (?)", "Saldo"),
])
def test_unsupported_or_conflicting_currency_does_not_delegate_to_the_generic_reader(value, position):
    pages, _ = grid()
    pages[0] = [(x, y, {"Valor": value, "Saldo": position}.get(t, t) if y == 707 else t) for x, y, t in pages[0]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


def test_incompatible_title_does_not_turn_similar_columns_into_posted_cash():
    pages, _ = grid()
    pages[0][0] = (30, 774, "Extrato de lançamentos agendados")
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))
