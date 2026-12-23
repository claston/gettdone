"""Adversarial controls around the native grid without printed balances."""
import json

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.storage_service import TempAnalysisStorage
from tests.test_infinitepay_no_summary import BASE, PAIR, grid_pdf, pages_for, parse, postings


def test_settled_deposit_and_separate_fee_have_one_effect_each():
    page = pages_for([(1, 9850, 101), (1, -50, 102)])[0]
    cells = []
    for text, x, y in page:
        if text == "Pix":
            text = "Depósito de vendas" if y < .35 else "Tarifa"
        elif text == "Recebido":
            text = "Depósito InfinitePay"
        elif text == "Enviado":
            text = "Debitada"
        cells.append((text, x, y))
    result = parse([cells])
    assert [row.amount for row in result.transactions] == [98.5, -.5]
    assert "101" in result.transactions[0].description
    # A fee already deducted by the issuer must not become a third posting.
    cells.append(("Taxa já descontada no depósito", .03, .14))
    assert postings(parse([cells])) == postings(result)


@pytest.mark.parametrize("extra", [
    ("+ 77,00", .43, .338), ("Saldo final", .43, .338), ("Venda futura", .43, .338),
    ("Resumo financeiro", .43, .455), ("02 Out, 2026", .03, .15),
    ("Moeda da conta GBP", .03, .11), ("Agendamentos", .03, .11),
    ("Relação de vendas", .03, .11), ("Hora", .13, .71),
])
def test_unsupported_evidence_cannot_hide_in_a_name_or_header(extra):
    page = pages_for(BASE)[0]
    with pytest.raises(PdfFinancialValidationError):
        parse([[*page, extra]])


def test_date_above_table_is_not_a_posting_date():
    page = [(t, x, .09 if t == "01 Out, 2026" else y) for t, x, y in pages_for(PAIR)[0]]
    with pytest.raises(PdfFinancialValidationError):
        parse([page])


def test_reopen_edit_restore_one_of_two_equal_entries(tmp_path):
    model = [*PAIR, PAIR[1]]
    data = build_default_conversion_pipeline().run(
        filename="grade.pdf", raw_bytes=grid_pdf(pages_for(model, size=2)), analysis_id="an_inf_grid"
    ).analysis_data
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    ids = [row.transaction_id for row in data.report_transactions]
    assert len(set(ids)) == 3
    for action in ("update", "delete", "restore"):
        history = data.report_transactions[2].description if action == "restore" else "CONFERIDO"
        storage.apply_convert_edits(data.analysis_id, [
            {"row_id": "row_3", "date": "2026-10-01", "description": history, "credit": 17.53, "action": action}
        ])
        content = json.loads((tmp_path / data.analysis_id / "analysis.json").read_bytes())
        assert content["opening_balance"] is content["closing_balance"] is None
        rows = content["report_transactions"]
        assert [row["transaction_id"] for row in rows] == ids
        assert [row["source_page"] for row in rows] == [1, 1, 2]
        assert rows[1]["description"] == "PIX LOJA 102 RECEBIDO"
        assert bool(rows[2]["is_deleted"]) == (action == "delete")
        if action == "update":
            assert rows[2]["description"] == "CONFERIDO"
        if action == "restore":
            assert rows[2]["description"] == rows[1]["description"]


@pytest.mark.parametrize("change", ["account", "currency", "footer", "start", "repeated_table"])
def test_origin_and_table_boundaries_are_unambiguous_on_every_page(change):
    pages = pages_for(BASE, size=2)
    for i, page in enumerate(pages):
        page.extend([("Agência", .03, .1), ("1234", .13, .1), ("Conta", .24, .1),
                     ("0002" if i and change == "account" else "0001", .43, .1)])
    if change == "currency":
        pages[-1].append(("CAD", .24, .13))
    if change == "footer":
        pages[-1].append(("Central de ajuda + 42,00", .03, .96))
    if change == "start":
        pages[0].append(("09:03", .13, .19))
    if change == "repeated_table":
        pages[0].extend([(t, x, .8) for t, x, y in pages[0] if y == .27])
    with pytest.raises(PdfFinancialValidationError):
        parse(pages)


def test_separate_stable_account_labels_are_not_two_accounts():
    pages = pages_for(BASE, size=2)
    for page in pages:
        page.extend([("Agência", .03, .1), ("1234", .13, .1), ("Conta", .24, .1), ("0001", .43, .1)])
    assert postings(parse(pages)) == postings(parse(pages_for(BASE)))


@pytest.mark.parametrize("printed", [True, False])
def test_only_an_explicit_report_window_reaches_the_ofx(tmp_path, printed):
    pages = pages_for(BASE, size=2)
    if not printed:
        pages = [[cell for cell in page if " - " not in cell[0]] for page in pages]
    data = build_default_conversion_pipeline().run(
        filename="grade.pdf", raw_bytes=grid_pdf(pages), analysis_id="an_inf_window"
    ).analysis_data
    storage = TempAnalysisStorage(tmp_path)
    storage.save_analysis(data)
    text = (tmp_path / data.analysis_id / "converted.ofx").read_text(encoding="cp1252")
    if printed:
        assert "<DTSTART>20261001000000" in text
        assert "<DTEND>20261101000000" in text
    else:
        assert "<DTSTART>" not in text and "<DTEND>" not in text
    assert "<LEDGERBAL>" not in text and "<CURDEF>" not in text


def grouped_report():
    # Each date starts a new table under the same printed statement scope.
    page = pages_for([*PAIR, (2, 517, 103), (3, 243, 104)])[0]
    header = [(text, x) for text, x, y in page if y == .27]
    cells = []
    for text, x, y in page:
        if text == "Central de ajuda ajuda@infinitepay.io":
            text = "Acesse a Central de ajuda pelo site infinitepay.io"
        elif text.startswith("01 Out, 2026 -"):
            text = "Período selecionado: " + text
        elif text in ("02 Out, 2026", "03 Out, 2026"):
            cells.extend((label, left, y - .026) for label, left in header)
        elif text == "Recebido" and y > .4:
            text = "Devolvido"
        cells.append((text, x, y))
    return cells


def test_repeated_headings_and_signed_pix_return_keep_all_cash_effects():
    result = parse([grouped_report()])
    assert postings(result) == [
        ("2026-10-01", -1753, "PIX LOJA 101 ENVIADO"),
        ("2026-10-01", 1753, "PIX LOJA 102 RECEBIDO"),
        ("2026-10-02", 517, "PIX LOJA 103 DEVOLVIDO"),
        ("2026-10-03", 243, "PIX LOJA 104 DEVOLVIDO"),
    ]
    assert result.parse_metrics["document_end"] == "2026-10-31"
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("damage", ["last_row", "currency", "partial_header", "future", "orphan", "header_shift",
                                    "missing_group_date"])
def test_repeated_headers_cannot_hide_damage_or_change_the_schema(damage):
    cells = []
    for text, x, y in grouped_report():
        if damage == "missing_group_date" and text == "02 Out, 2026":
            continue
        if damage == "last_row" and y > .48 and y < .9:
            continue
        if damage == "currency" and text == "Valor (R$)" and y > .4:
            text = "Valor (USD)"
        if damage == "partial_header" and text == "Nome" and y > .4:
            continue
        if damage == "future" and text == "Devolvido":
            text = "Devolução pendente"
        if damage == "header_shift" and text == "Detalhe" and y > .4:
            x = .43
        cells.append((text, x, y))
    if damage == "orphan":
        cells.append(("+ 47,00", .91, .96))
    with pytest.raises(PdfFinancialValidationError):
        parse([cells])


def test_different_holders_between_pages_cannot_supply_one_cash_ledger():
    pages = pages_for(BASE, size=2)
    for i, page in enumerate(pages):
        page.append((f"TITULAR FICTÍCIO - CNPJ: 00.000.00{i}/0000-00", .42, .07))
    with pytest.raises(PdfFinancialValidationError):
        parse(pages)


@pytest.mark.parametrize("domain", ["infinitepay.io.example.org", "notinfinitepay.io", "other.infinitepay.io"])
def test_unrelated_help_domain_cannot_hide_residue_after_the_last_posting(domain):
    # The first page already identifies the issuer. Each later footer still
    # needs its own complete domain before it can be ignored as boilerplate.
    pages = pages_for(BASE, size=2)
    pages[-1] = [(f"Central de ajuda {domain}" if "Central de ajuda" in t else t, x, y)
                 for t, x, y in pages[-1]]
    with pytest.raises(PdfFinancialValidationError):
        parse(pages)


@pytest.mark.parametrize("domain", ["infinitepay.io", "ajuda@infinitepay.io", "https://www.infinitepay.io/ajuda"])
def test_complete_help_domain_does_not_change_the_postings(domain):
    page = [(f"Central de ajuda {domain}" if "Central de ajuda" in t else t, x, y)
            for t, x, y in pages_for(BASE)[0]]
    assert postings(parse([page])) == postings(parse(pages_for(BASE)))
