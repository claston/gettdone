"""Boundary checks for native ledgers and their signed OCR counterpart."""
from dataclasses import replace

import pytest

from app.application import pdf_parser
from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.verified_statements import parse_verified_statement
from tests.fixtures.structured_statements import santander_pages, sumup_pages
from tests.test_bb_optional_balances_and_joined_money import signed_without_opening
from tests.test_multi_period_statements import bb_month, pdf


@pytest.mark.parametrize("phrase", ["SALDO DO DIA", "SALDO ANTERIOR", "TOTAL", "LIMITE", "TRANSPORTE"])
@pytest.mark.parametrize("period", [True, False])
def test_signed_posting_owns_the_memo(phrase, period):
    page = bb_month(4, header=period)[0].replace("PIX ENVIADO", "PIX ENVIADO REF. " + phrase)
    statement = parse_verified_statement([page])
    assert [(r.transaction.description, r.transaction.amount) for r in statement.rows] == [
        ("PIX RECEBIDO", 50), ("PIX ENVIADO REF. " + phrase, -20)]
    assert statement.rows[-1].running_balance == 1030
    assert [r.external_reference_id for r in statement.rows] == ["000001", "000101"]


@pytest.mark.parametrize("phrase", ["SALDO DO DIA", "SALDO ANTERIOR"])
def test_signed_ocr_preserves_documented_operations_without_opening(phrase):
    extraction = signed_without_opening()
    page = extraction.pages[0]
    lines = [replace(line, text="Pagamento REF. " + phrase) if line.text == "Pagamento" else line for line in page.lines]
    result = pdf_parser._parse_textract_text_pages(replace(extraction, pages=[replace(page, lines=lines)]))
    assert [row.amount for row in result.transactions] == [50, -20]
    assert result.transactions[-1].description == "Pagamento REF. " + phrase
    assert result.canonical_transactions[-1].external_reference_id == "10002"
    assert result.parse_metrics["balance_bounds_unavailable"] == 1


def test_repeated_openings_and_headers_keep_accounts_and_periods(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    pages = bb_month(4) + bb_month(5, opening=1030)
    pages = [p.replace("PIX ENVIADO", "PIX ENVIADO REF. SALDO DO DIA") for p in pages]
    result = pdf_parser.parse_pdf_transactions(pdf(pages))
    assert [(t.date, t.amount) for t in result.transactions] == [
        (f"2025-{month}-01", amount) for month in ("04", "05") for amount in (50, -20)]
    assert [t.source_page for t in result.canonical_transactions] == [1, 1, 2, 2]
    assert len(result.document_parts) == 2


@pytest.mark.parametrize("heading", ["Quinta, 10/09/2026", "Quinta-feira, 10 de setembro de 2026",
                                    "Quinta, 10 de setembro de 2026:", "Quinta-feira - 10 de setembro de 2026",
                                    "10 de setembro de 2026 (quinta-feira)", "10 de setembro de 2026, quinta-feira",
                                    "10 de setembro de 2026 - quinta-feira", "Quinta-feira | 10 de setembro de 2026",
                                    "Quinta, 10 de setembro de 2026 (2 lançamentos)"])
def test_group_suffix_precedes_reference_and_scheduled_section(heading):
    first, second = santander_pages()
    first = first.replace("CONTAMAX", "CONTAMAX REF. SALDO DO DIA 2 DE MAIO DE 2024")
    second = second.replace("Sexta, 25 de setembro de 2026", "Emitido em 2 de outubro de 2026\n" + heading)
    second += "\nAgendamentos futuros - ainda não debitados\nSegunda, 5 de outubro de 2026\nPIX TESTE DEBITO R$ 3,00"
    statement = parse_verified_statement([first, second])
    assert statement.scheduled_entries_excluded == 1
    assert [row.transaction.date for row in statement.rows] == ["2026-09-30"] * 2 + ["2026-09-10"] * 2
    assert "SALDO DO DIA 2 DE MAIO DE 2024" in statement.rows[0].transaction.description


@pytest.mark.parametrize("invalid", ["## de setembro de 2026", "Sexta, 31 de setembro de 2026",
                                    "PIX REF. 8 DE MAIO DE 2024 DEBITO R$ ?,00",
                                    "Sexta, 2?/09/2026", "Agência: 1234\nConta: 999999\nSexta, 25 de setembro de 2026",
                                    "Agência: 1234 Conta: 999999"])
def test_ambiguous_group_does_not_publish_a_partial_statement(invalid):
    first, second = santander_pages()
    with pytest.raises(InvalidFileContentError):
        parse_verified_statement([first, second.replace("Sexta, 25 de setembro de 2026", invalid)])


@pytest.mark.parametrize("header", ["", "Data e Hora Valor(R$) Tipo Descrição\n"])
def test_contact_does_not_swallow_next_page_or_lookalike_text(header):
    first, second = sumup_pages()
    first = first.replace("TESTE\nExtrato", "TESTE\nAinda com dúvidas? Entre em contato\nExtrato")
    first += "\nAinda com dúvidas?\n4003-6338 0800 023 6510"
    second = header + second.replace("CONTA PROPRIA", "CONTA PROPRIA\nAinda com dúvidas? PEDIDO 22")
    statement = parse_verified_statement([first, second])
    assert statement.opening == 100
    assert [r.transaction.amount for r in statement.rows] == [-100, 40, -20, 30]
    assert [r.source_page for r in statement.rows] == [2, 2, 1, 1]
    assert statement.rows[0].transaction.description == "Pix enviado CONTA PROPRIA Ainda com dúvidas? PEDIDO 22"
    assert statement.rows[2].transaction.description == "Pix enviado DESTINATARIO TESTE"


@pytest.mark.parametrize("control", ["Saldo do dia:", "Saldo do dia em 01/04/2025", "13105 Saldo do dia"])
@pytest.mark.parametrize("period", [True, False])
def test_position_with_lot_punctuation_or_qualifier_is_not_cash(control, period):
    page = bb_month(4, header=period)[0].replace("Saldo do dia", control)
    statement = parse_verified_statement([page])
    assert [r.transaction.amount for r in statement.rows] == [50, -20]
    assert statement.rows[-1].running_balance == 1030


def test_uninterrupted_cell_and_wrapped_controls():
    first, second = sumup_pages()
    first = first.replace("R$ 50,00", "R$\n50,00").replace("DESTINATARIO\nTESTE", "DESTINATARIO")
    first, scope = first.split("\nExtrato bancário de ")
    second = "TESTE\nExtrato bancário de " + scope.replace(" a ", " a\n") + "\n" + second
    statement = parse_verified_statement([first, second])
    assert statement.rows[2].transaction.description == "Pix enviado DESTINATARIO TESTE"
    assert statement.rows[2].source_line_refs[-1] == (2, 1)
    assert statement.opening == 100
    with pytest.raises(InvalidFileContentError):
        parse_verified_statement([first, second.replace("29/09/2026 10:00", "29/08/2026 10:00")])


@pytest.mark.parametrize("broken", ["2?/09/2026 11:00", "29/09/2026 11?00", "29/09/2026 ??",
                                    "29/09/2026\n11:00", "29/09/202611:00"])
def test_broken_timed_row_after_contact_never_disappears(broken):
    first, second = sumup_pages()
    first += "\nAinda com dúvidas?"
    with pytest.raises(InvalidFileContentError):
        parse_verified_statement([first, second.replace("29/09/2026 11:00", broken)])


@pytest.mark.parametrize("label", ["Saldo do dia:", "Saldo do dia.", "Saldo do dia (01/07/2026)",
                                   "Saldo do dia 01/07/2026", "Saldo do dia em 01/07", "Saldo do dia *"])
@pytest.mark.parametrize("noise", [".", "000000"])
def test_ocr_punctuation_or_padding_cannot_turn_a_position_into_cash(label, noise):
    extraction = signed_without_opening()
    page = extraction.pages[0]
    lines = [replace(line, text=label) if line.text == "Saldo do dia" else line for line in page.lines]
    doc = next(line for line in lines if line.text == "10001")
    lines.append(replace(doc, text=noise, id="noise", bbox={**doc.bbox, "top": .3}))
    result = pdf_parser._parse_textract_text_pages(replace(extraction, pages=[replace(page, lines=lines)]))
    assert [r.amount for r in result.transactions] == [50, -20]


@pytest.mark.parametrize("title", ["Lançamentos futuros (não efetivados)", "Agendamentos", "Transações pendentes (a confirmar)",
                                  "Pagamentos agendados", "Lançamentos\nfuturos", "Lançamentos futuros: 2",
                                  "Lançamentos futuros (não efetivados):", "Agendamentos futuros (2):",
                                  "Lançamentos futuros - 2", "Agendamentos futuros - 3 pagamentos"])
def test_future_section_outlives_footer_until_posted_section(title):
    first, second = sumup_pages()
    first += "\nAinda com dúvidas?\n" + title
    second = "28/09/2026 12:00 - 8,00 Pix agendado\nLançamentos efetivados\n" + second
    statement = parse_verified_statement([first, second])
    assert statement.scheduled_entries_excluded == 1
    assert statement.opening == 100
    assert [r.transaction.amount for r in statement.rows] == [-100, 40, -20, 30]


def test_memo_split_before_the_amount_keeps_both_lines_and_their_sources():
    first, second = santander_pages()
    first = first.replace("APLICACAO CONTAMAX", "Aplicação CONTAMAX\nREF. 12 DE MAIO DE 2024")
    row = parse_verified_statement([first, second]).rows[0]
    assert row.transaction.description == "Aplicação CONTAMAX REF. 12 DE MAIO DE 2024"
    assert row.source_line_refs == ((1, 4), (1, 5))
    assert row.transaction.date == "2026-09-30"


def test_wrapped_day_and_memo_do_not_switch_the_reader_or_lose_a_pair():
    first, second = santander_pages()
    second = second.replace("setembro de 2026", "setembro\nde 2026").replace("ENVIADO DEBITO", "ENVIADO REF. SALDO DO DIA\nDEBITO")
    rows = parse_verified_statement([first, second]).rows
    assert [(r.transaction.date, r.transaction.amount) for r in rows[-2:]] == [("2026-09-25", 50), ("2026-09-25", -50)]
    assert rows[-1].transaction.description == "PIX ENVIADO REF. SALDO DO DIA"


@pytest.mark.parametrize("notice", ["Página 1/2\nCentral de Atendimento Santander", "Emitido em 02/10/2026 às\n08:15"])
def test_contact_between_memo_and_amount_does_not_belong_to_the_memo(notice):
    first, second = santander_pages()
    second = second.replace("PIX ENVIADO DEBITO", "PIX ENVIADO\n" + notice + "\nDEBITO")
    rows = parse_verified_statement([first, second]).rows
    assert rows[-1].transaction.description == "PIX ENVIADO"
    assert [line for _, line in rows[-1].source_line_refs] == [5, 8]


@pytest.mark.parametrize("memo", ["FAVORECIDO Agência: 0123 Conta: 765432",
                                  "FAVORECIDO\nBanco Teste Agência: 0123 Conta: 765432"])
def test_account_inside_a_transfer_is_not_a_new_owner(memo):
    first, second = sumup_pages()
    statement = parse_verified_statement([first, second.replace("CONTA PROPRIA", memo)])
    assert statement.rows[0].transaction.description == "Pix enviado " + memo.replace("\n", " ")
    assert statement.opening == 100


def test_paginated_scope_and_position_still_apply():
    first, second = sumup_pages()
    first = first.replace("a 30/09/2026", "a 30/09/2026 Página 1/2").replace("R$ 50,00", "R$ 50,00 Página 1/2")
    assert parse_verified_statement([first, second]).opening == 100
    with pytest.raises(InvalidFileContentError):
        parse_verified_statement([first, second.replace("29/09/2026 10:00", "28/08/2026 10:00")])


@pytest.mark.parametrize("separator", [" | ", " - ", " ", "\n"])
def test_contact_does_not_authorize_another_account(separator):
    first, second = sumup_pages()
    second += f"\nAgência: 0001{separator}Conta: 654321\n29/09/2026 09:00 - 8,00 Pix enviado"
    with pytest.raises(InvalidFileContentError):
        parse_verified_statement([first, second])


@pytest.mark.parametrize("fragment", ["Emitido em\n02/10/2026\nPIX ENVIADO", "PIX ENVIADO REF.\n02/10/2026\n"])
def test_wrapped_issue_or_reference_does_not_open_a_day(fragment):
    first, second = santander_pages()
    row = parse_verified_statement([first, second.replace("PIX ENVIADO", fragment)]).rows[-1]
    assert row.transaction.date == "2026-09-25"
    assert row.transaction.description == ("PIX ENVIADO" if fragment.startswith("Emitido") else "PIX ENVIADO REF. 02/10/2026")


@pytest.mark.parametrize("issue", ["Emitido em:\n02/10/2026", "Impresso em 02/10/2026 às",
                                  "Gerado em 02/10/2026 às 08:15:05", "Emitido em 02/10/2026 às\n08:15"])
def test_issue_never_owns_a_posting_or_its_date(issue):
    first, second = santander_pages()
    rows = parse_verified_statement([first, second.replace("PIX ENVIADO", issue + "\nPIX ENVIADO")]).rows
    assert len(rows) == 4
    assert (rows[-1].transaction.date, rows[-1].transaction.amount, rows[-1].transaction.description) == (
        "2026-09-25", -50, "PIX ENVIADO")


def test_all_fragments_of_a_wrapped_reference_have_provenance():
    first, second = santander_pages()
    ref = "PIX ENVIADO REF.\n02 de outubro\nde 2026\nDEBITO"
    row = parse_verified_statement([first, second.replace("PIX ENVIADO DEBITO", ref)]).rows[-1]
    assert row.transaction.date == "2026-09-25"
    assert row.transaction.description == "PIX ENVIADO REF. 02 de outubro de 2026"
    assert row.source_line_refs == ((2, 5), (2, 6), (2, 7), (2, 8))


@pytest.mark.parametrize("grouped", [True, False])
def test_a_repeated_owner_after_contact_cannot_switch_accounts(grouped):
    first, second = santander_pages() if grouped else sumup_pages()
    header = "EMPRESA TESTE Agência: " + ("1234" if grouped else "0001") + " Conta: 123456"
    second = header + "\n" + second if grouped else second + "\n" + header + "\n29/09/2026 09:00 - 8,00 Pix enviado"
    assert len(parse_verified_statement([first, second]).rows) == (4 if grouped else 5)
    with pytest.raises(InvalidFileContentError):
        parse_verified_statement([first, second.replace("123456", "654321")])
