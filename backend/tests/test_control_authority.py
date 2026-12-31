"""Independent statement facts, including uncertainty and excluded schedules."""
from dataclasses import replace

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError, PdfFinancialValidationError
from app.application.pdf_parser import (
    _parse_pdf_transactions_from_page_texts,
    _parse_scanned_pdf_with_textract_text_pages,
    parse_pdf_transactions,
)
from app.application.pdf_review_guidance import build_pdf_review_guidance
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.control_authority import bb_book, bb_pages, btg_book, btg_pages, inactive_lines, textract
from tests.fixtures.positioned_cash_statements import positioned_pdf


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def analysis(raw):
    return build_default_conversion_pipeline().run(filename="book.pdf", raw_bytes=raw, analysis_id="book").analysis_data


def assert_book(a, book):
    assert a.transactions_total == len(book)
    for rows in (a.preview_transactions, a.report_transactions):
        for actual, expected in zip(rows, book, strict=True):
            assert (actual.date, actual.amount, actual.description, actual.document_number, actual.running_balance,
                    actual.source_page) == (expected.day, expected.cents / 100, expected.memo.upper(), expected.reference,
                                            expected.position / 100 if expected.position is not None else None, expected.page)
            assert actual.source_regions


@pytest.mark.parametrize("memo", ["SAQUE AGÊNCIA 1234", "TED ENVIADA AGÊNCIA 0099 CONTA 008811"])
def test_btg_counterparty_in_a_posting_is_not_the_statement_owner(memo):
    book = btg_book(8)
    pages = btg_pages(book)
    pages[0][11] = pages[0][11].replace(book[-1].memo, memo)
    a = analysis(generate_native_text_pdf(tuple(map(tuple, pages))))
    assert (a.bank_branch, a.account_number) == ("0012", "00072841")
    assert a.transactions_total == len(book)
    assert a.preview_transactions[-1].description == memo.replace("Ê", "E")


@pytest.mark.parametrize("suffix", [" - 7", "- 7", " -X", "\n-7"])
def test_btg_footer_preserves_the_whole_check_digit(suffix):
    pages = btg_pages(btg_book(8))
    for page in pages:
        page[-2] = page[-2].replace("00072841", "00072841" + suffix)
    a = analysis(generate_native_text_pdf(tuple(map(tuple, pages))))
    assert a.account_number == "00072841" + "".join(suffix.split())


@pytest.mark.parametrize("suffix", [" - 77", " - *", " 12", " - 7X", " ****", " · Conta 22222-3"])
def test_btg_footer_never_publishes_an_account_prefix(suffix):
    pages = btg_pages(btg_book(8))
    for page in pages:
        page[-2] = page[-2].replace("00072841", "00072841" + suffix)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf(tuple(map(tuple, pages))))


def test_btg_continuation_can_end_the_account_at_the_copyright_notice():
    book = btg_book(8)
    pages = btg_pages(book)
    for page in pages:
        page[-2] = page[-2].replace("00072841", "00072841 - 7")
    pages[1][-2] = pages[1][-2].split(" · PDF gerado em")[0]
    a = analysis(generate_native_text_pdf(tuple(map(tuple, pages))))
    assert (a.bank_branch, a.account_number) == ("0012", "00072841-7")
    assert_book(a, book)


@pytest.mark.parametrize("suffix", [" - 77", " 654", " - *", " - 4"])
def test_btg_copyright_does_not_clear_an_incomplete_or_conflicting_owner(suffix):
    pages = btg_pages(btg_book(8))
    pages[0][-2] = pages[0][-2].replace("00072841", "00072841 - 7")
    pages[1][-2] = pages[1][-2].split(" · PDF gerado em")[0] + suffix
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf(tuple(map(tuple, pages))))


@pytest.mark.parametrize("separator", [" - ", " – ", " | ", "\n"])
def test_btg_owner_separators_are_distinct_from_the_check_digit(separator):
    pages = btg_pages(btg_book(8))
    for page in pages:
        page[-2] = ("Titular: LOJA FICTÍCIA · " + page[-2]).replace("00072841", "00072841-7").replace(" · ", separator)
    a = analysis(generate_native_text_pdf(tuple(map(tuple, pages))))
    assert (a.bank_branch, a.account_number, a.transactions_total) == ("0012", "00072841-7", 8)


@pytest.mark.parametrize("role", ["payee", "separate_payee", "memo_only"])
def test_btg_never_attributes_a_beneficiary_account_to_the_statement(role):
    pages = btg_pages(btg_book(8))
    for page in pages:
        if role != "memo_only":
            page[-2] = "Dados do destinatário" + (" " if role == "payee" else "\n") + page[-2]
        else:
            page[-2] = "PDF gerado em 02/02/2034"
            page.insert(0, "Extrato conta corrente")
    if role == "memo_only":
        pages[0][12] = "03/01/2034 TED BANCO 208 AGÊNCIA 0003 CONTA 000044-6"
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf(tuple(map(tuple, pages))))


@pytest.mark.parametrize("header", ["Valor", "Valor USD", "Valor R$"])
@pytest.mark.parametrize("complete", [False, True])
def test_bb_currency_requires_a_posting_column_not_a_limit(header, complete):
    opening, book, closing = bb_book(8)
    pages = bb_pages(book, opening, closing, appendix=False, split=False)
    pages[0] = [(x, y, header if s == "Valor R$" else s) for x, y, s in pages[0]]
    pages[0].extend([(300, 752, "Limites disponíveis"), (472, 752, "Valor R$")])
    if complete:
        pages[0].extend([(255, 752, "Histórico"), (538, 752, "Saldo")])
    p = parse_pdf_transactions(positioned_pdf(pages))
    assert len(p.transactions) == len(book)
    assert p.parse_metrics.get("posting_currency") == ("BRL" if header == "Valor R$" else None)


@pytest.mark.parametrize("dash", ["-", "–", "—"])
def test_checked_turnover_does_not_supply_missing_balances(dash):
    book = btg_book()
    pages = btg_pages(book, dash)
    parsed = _parse_pdf_transactions_from_page_texts(["\n".join(p) for p in pages])
    assert len(parsed.transactions) == len(book)
    metrics = parsed.parse_metrics
    assert not metrics.get("financial_controls_validated") and "ledger_amount" not in metrics
    assert not metrics.get("statement_validation_failed")
    assert metrics["export_recommendation"] == "review_recommended"
    if dash == "-":
        a = analysis(generate_native_text_pdf(tuple(map(tuple, pages))))
        assert_book(a, book)
        assert a.opening_balance is None and a.closing_balance is None
        assert (a.bank_code, a.bank_branch, a.account_number) == ("208", "0012", "00072841")
        assert "saldo final" in build_pdf_review_guidance(a)["message"].lower()


@pytest.mark.parametrize("fault", ["total", "missing", "direction", "account", "truncated", "extra_amount"])
def test_missing_controls_never_make_cash_optional(fault):
    pages = btg_pages(btg_book())
    if fault == "total":
        pages[0][5] = "Total de entradas R$ 0,00"
    elif fault == "missing":
        pages[0].pop(6)
    elif fault == "direction":
        pages[0][12] = "- " + pages[0][12]
    elif fault == "account":
        pages[1][-2] = pages[1][-2].replace("00072841", "00072842")
    elif fault == "truncated":
        pages[0][12] = "-"
    else:
        pages[0][12] = "R$ 12,00 " + pages[0][12]
    with pytest.raises(PdfFinancialValidationError):
        _parse_pdf_transactions_from_page_texts(["\n".join(p) for p in pages])


@pytest.mark.parametrize("split, appendix", [(False, False), (True, True), (False, True), (True, False)])
def test_only_the_dated_position_closes_the_posted_ledger(split, appendix):
    opening, book, closing = bb_book()
    raw = positioned_pdf(bb_pages(book, opening, closing, split=split, appendix=appendix))
    result = parse_pdf_transactions(raw)
    assert len(result.transactions) == len(book)
    assert result.parse_metrics["printed_balance_checks"] == 19
    assert result.parse_metrics["scheduled_entries_excluded"] == int(appendix)
    assert result.parse_metrics["ledger_date"] == "2034-01-31"
    assert [r.external_reference_id for r in result.canonical_transactions] == [f.reference for f in book]
    a = analysis(raw)
    assert_book(a, book)
    assert (a.bank_code, a.bank_branch, a.account_number) == ("001", "0217-2", "000381-4")
    assert (a.opening_balance, a.closing_balance) == (opening / 100, closing / 100)
    if appendix:
        assert "1 lançamento futuro" in build_pdf_review_guidance(a)["message"]


@pytest.mark.parametrize("fault", ["ambiguous", "lost", "reopen", "orphan", "date", "account"])
def test_future_heading_cannot_hide_a_second_book_or_unowned_amount(fault):
    opening, book, closing = bb_book(8)
    pages = bb_pages(book, opening, closing)
    last = pages[-1]
    idx = next(i for i, (_, _, s) in enumerate(last) if s == "Lançamentos futuros")
    _, y, _ = last[idx]
    if fault == "ambiguous":
        last[idx - 1] = (284, y + 24, "SALDO BLOQUEADO")
    elif fault == "lost":
        last.pop()
    elif fault == "date":
        last[-3] = (20, y - 37, "12/01/2034")
    elif fault == "reopen":
        last.extend([(20, y - 60, "01/03/2034"), (260, y - 60, "000 Saldo Anterior"), (539, y - 60, "1,00 C")])
    elif fault == "orphan":
        last.insert(idx, (463, y + 9, "1,00 C"))
    else:
        last.append((20, y - 60, "Conta corrente 009999-1"))
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(positioned_pdf(pages))


def detached_snapshot():
    lines = inactive_lines()
    lines[5:6] = ["Saldo do dia 2 de", "janeiro de 2035"]
    return lines + ["Data de emissão", "02/01/2035"]


@pytest.mark.parametrize("lines", [inactive_lines(), detached_snapshot()])
def test_inactive_month_excludes_query_date_and_snapshot(lines):
    result = _parse_scanned_pdf_with_textract_text_pages(textract(lines))
    assert result.transactions == []
    metrics = result.parse_metrics
    assert metrics["statement_no_activity"] == 1
    assert (metrics["statement_period_start"], metrics["statement_period_end"]) == ("2034-12-01", "2034-12-31")
    assert not metrics["financial_controls_validated"]
    assert not {"ledger_amount", "verified_opening_balance", "verified_closing_balance"}.intersection(metrics)


@pytest.mark.parametrize("fault", ["cash", "blank", "continuation", "wrong_month", "wrong_range", "one_of_two",
                                   "credit", "second_account", "no_declaration", "unknown", "bad_date"])
def test_all_lines_and_pages_must_support_inactivity(fault):
    lines = inactive_lines()
    pages = [lines]
    if fault == "cash":
        lines.insert(12, "04/12/2034 PIX 2,35")
    elif fault == "blank":
        pages.append([])
    elif fault == "continuation":
        pages.append(["04/12/2034", "Pix recebido", "R$ 1,11"])
    elif fault == "wrong_month":
        lines[7] = lines[7].replace("Dezembro", "Novembro")
    elif fault == "wrong_range":
        lines[4] = lines[4].replace("01/12", "02/12")
    elif fault == "one_of_two":
        lines.append("Página 1 de 2")
    elif fault == "credit":
        lines[9] = "R$ 7,50"
    elif fault == "second_account":
        lines.append("Agência: 0002 Conta: 0011111")
    elif fault == "no_declaration":
        lines.pop(12)
    elif fault == "unknown":
        lines.append("PIX ENVIADO")
    else:
        lines[5] = "Saldo do dia 32/01/2035"
    try:
        parsed = _parse_scanned_pdf_with_textract_text_pages(textract(*pages))
    except InvalidFileContentError:
        return
    assert not parsed.parse_metrics.get("statement_no_activity")


@pytest.mark.parametrize("mutation", ["off_grid", "extra_sign", "cancelled", "pending", "other_owner", "masked"])
def test_turnover_cannot_legitimize_unassigned_evidence(mutation):
    pages = btg_pages(btg_book())
    if mutation == "off_grid":
        pages[0][9:9] = ["02/01/2034", "PIX ANEXO", "- R$ 1,20 -"]
    elif mutation == "extra_sign":
        pages[0][16] = "- " + pages[0][16]
    elif mutation in {"cancelled", "pending"}:
        pages[0][11] = "08/01/2034 " + ("TRANSFERÊNCIA CANCELADA" if mutation == "cancelled" else "PIX NÃO EFETIVADO")
    else:
        account = "00888888-X" if mutation == "other_owner" else "00***841"
        pages[1][-2] = f"Agência 0012 · Conta {account} · PDF gerado em 02/02/2034"
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf(tuple(map(tuple, pages))))


@pytest.mark.parametrize("fault", ["missing_month", "short", "new_owner", "orphan", "sign", "posted", "unlabelled"])
def test_cash_schedule_requires_one_confirmed_owner_and_all_dates(fault):
    opening, book, closing = bb_book(8)
    pages = bb_pages(book, opening, closing, split=False)
    last = pages[-1]
    y = next(y for x, y, s in last if s == "999 S A L D O")
    if fault in {"missing_month", "short"}:
        last[:] = [(x, top, ("01/0?/2034" if fault == "missing_month" else "01/01") if x == 111 and top == 640 else s)
                   for x, top, s in last]
    elif fault == "new_owner":
        last.append((20, y + 65, "Conta corrente 99881-2"))
    elif fault == "orphan":
        last.append((463, y + 10, "3,14 D"))
    elif fault == "sign":
        last.append((585, y, "D"))
    elif fault == "posted":
        last[-2] = (260, y - 68, "PIX EFETIVADO")
    else:
        last[:] = [item for item in last if item[2] != "Lançamentos futuros"]
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("state", ["EFETUADO", "PROCESSADO", "CONCLUÍDO", "LIQUIDADO"])
def test_execution_status_conflicts_with_future_cash_grid(state):
    opening, book, closing = bb_book(8)
    page, = bb_pages(book, opening, closing)
    page[-2] = (260, page[-2][1], "PIX " + state)
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(positioned_pdf([page]))
    page[-2] = (260, page[-2][1], "PIX NÃO " + state)
    parsed = parse_pdf_transactions(positioned_pdf([page]))
    assert len(parsed.transactions) == 8 and parsed.parse_metrics["scheduled_entries_excluded"] == 1


def test_future_table_on_next_page_does_not_reopen_the_book():
    opening, book, closing = bb_book(8)
    page, = bb_pages(book, opening, closing)
    index = next(i for i, cell in enumerate(page) if cell[2] == "Lançamentos futuros")
    result = parse_pdf_transactions(positioned_pdf([page[:index], page[index:]]))
    assert result.parse_metrics["scheduled_entries_excluded"] == 1
    assert len(result.transactions) == len(book)


@pytest.mark.parametrize("appendix", [False, True])
@pytest.mark.parametrize("status", ["NÃO EFETIVADO", "EM ANÁLISE", "NÃO PROCESSADO", "RECUSADO", "EFETIVADO"])
def test_payment_status_cannot_depend_on_a_later_schedule(appendix, status):
    opening, book, closing = bb_book(8)
    page, = bb_pages(book, opening, closing, appendix=appendix)
    page.append((260, 630, status))
    raw = positioned_pdf([page])
    if status == "EFETIVADO":
        a = analysis(raw)
        assert [t.amount for t in a.report_transactions] == [r.cents / 100 for r in book]
        assert a.report_transactions[0].description.endswith(status)
        assert a.pdf_processing_metrics.get("scheduled_entries_excluded", 0) == int(appendix)
    else:
        with pytest.raises(PdfFinancialValidationError):
            analysis(raw)


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("snapshot", ["0,00", "762,19"])
@pytest.mark.parametrize("conflict", ["month", "cash", "issue", "turnover", "query", None])
def test_inactive_summary_must_never_fall_back_to_postings(monkeypatch, reverse, snapshot, conflict):
    from tests.ocr_conversion_http_helpers import configure_ocr

    lines = detached_snapshot()
    lines[7] = "R$ " + snapshot
    if conflict == "month":
        lines[8] = lines[8].replace("Dezembro", "Novembro")
    elif conflict == "cash":
        lines.insert(13, "16/12/2034 PIX ENVIADO R$ 4,56")
    elif conflict == "issue":
        lines[-1] = "01/01/2036"
    elif conflict == "turnover":
        lines[10] = "R$ 0,01"
    elif conflict == "query":
        lines[5] = "Saldo do dia 4 de"
    source = textract(lines)
    if reverse:
        page, = source.pages
        source = replace(source, pages=[replace(page, lines=[
            replace(line, line_index=i) for i, line in enumerate(reversed(page.lines), 1)])])
    raw = configure_ocr(monkeypatch, source)
    if conflict:
        with pytest.raises(InvalidFileContentError):
            analysis(raw)
    else:
        a = analysis(raw)
        assert a.transactions_total == 0
        assert not a.preview_transactions and not a.report_transactions
        assert a.opening_balance is None and a.closing_balance is None
        assert build_pdf_review_guidance(a)["category"] == "information"


def test_inactive_month_is_independent_of_line_serialization():
    source = textract(detached_snapshot())
    page, = source.pages
    result = _parse_scanned_pdf_with_textract_text_pages(replace(source, pages=[replace(
        page, lines=[replace(line, line_index=i) for i, line in enumerate(reversed(page.lines), 1)])]))
    assert result.parse_metrics["statement_no_activity"] == 1
    assert result.parse_metrics["statement_period_end"] == "2034-12-31"


@pytest.mark.real_http
@pytest.mark.parametrize("kind", ["turnover", "cash", "inactive"])
def test_document_scope_and_only_printed_closing_reach_downloads(kind, tmp_path, monkeypatch):
    from tests.ocr_conversion_http_helpers import configure_ocr, public_client

    if kind == "turnover":
        raw = generate_native_text_pdf(tuple(map(tuple, btg_pages(btg_book()))))
        n, account, note = 28, "00072841", "saldo final"
    elif kind == "cash":
        opening, book, closing = bb_book()
        raw = positioned_pdf(bb_pages(book, opening, closing))
        n, account, note = 88, "0003814", "1 lançamento futuro"
    else:
        raw = configure_ocr(monkeypatch, textract(detached_snapshot()))
        n, account, note = 0, "00419307", "não houve lançamentos"
    with public_client(tmp_path) as client:
        owner = {"anonymous_fingerprint": "synthetic-controls"}
        response = client.post("/convert", data=owner, files={"file": ("book.pdf", raw, "application/pdf")})
        assert response.status_code == 200
        a = response.json()["analysis"]
        assert note in a["review_guidance"]["message"]
        ofx = client.get("/convert-report/" + a["analysis_id"], params={**owner, "format": "ofx"})
        assert ofx.status_code == 200
        assert f"<ACCTID>{account}\r\n" in ofx.text and "<CURDEF>BRL" in ofx.text
        assert ofx.text.count("<STMTTRN>") == ofx.text.count("<FITID>") == n
        if kind == "cash":
            assert "<DTASOF>20340131" in ofx.text and "<BALAMT>634.24" in ofx.text
            assert "<DTSTART>" not in ofx.text and "<DTEND>" not in ofx.text
        else:
            assert "<LEDGERBAL>" not in ofx.text and "<AVAILBAL>" not in ofx.text
            if kind == "inactive":
                assert "<DTSTART>20341201" in ofx.text and "<DTEND>20350101" in ofx.text
