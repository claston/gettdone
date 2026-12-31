"""The same printed roles must survive reader selection and pagination."""
import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.parsers.pdf.native_cash_columns import _kind
from app.application.parsers.pdf.verified_statements import parse_verified_statement
from app.application.pdf_parser import parse_pdf_transactions
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.fixtures.statement_issuer import book, cells, positioned_pdf, sample
from tests.test_passive_conversion import cents


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")


@pytest.mark.parametrize("cooperative", [True, False])
@pytest.mark.parametrize("party,detail", [("Bradesco", "23/12 EMPORIO"), ("LOCAL", "EMPORIO"),
                                         ("Banco Bradesco", "29/02 MERCADO ITAU")])
def test_document_and_narrative_are_distinct_on_every_page(cooperative, party, detail):
    data, expected = sample(cooperative, party=party, detail=detail)
    a = build_default_conversion_pipeline().run(filename="ledger.pdf", raw_bytes=data, analysis_id="cells").analysis_data
    assert (a.bank_code, a.bank_branch, a.account_number) == (
        ("748", None, "005127-3") if cooperative else ("001", "0247", "000512-9"))
    assert cents(a.opening_balance) == 37000
    assert cents(a.closing_balance) == expected[-1].position
    for rows in (a.preview_transactions, a.report_transactions):
        assert [(r.date, r.description, r.document_number, cents(r.amount), cents(r.running_balance), r.source_page)
                for r in rows] == [(f.day, f.memo, f.reference, f.cents, f.position, f.page) for f in expected]
    metrics = a.pdf_processing_metrics
    assert metrics["printed_balance_checks"] == len(expected) + int(not cooperative)
    assert metrics["scheduled_entries_excluded"] == (3 if cooperative else 0)
    if not cooperative:
        assert metrics["document_period_unavailable"] and not metrics["financial_controls_validated"]
        assert "período" in build_pdf_review_guidance(a)["message"].lower()
    else:
        message = build_pdf_review_guidance(a)["message"]
        assert "3 lançamentos futuros" in message and "agência" in message


@pytest.mark.parametrize("issuer", ["Sicredi", "Banco do Brasil", "Caixa", ""])
@pytest.mark.parametrize("mention", ["PIX BRADESCO", "BRADESCO", "TED BANCO BRADESCO", "FAVORECIDO BRADESCO"])
def test_monthly_candidate_does_not_borrow_issuer_from_posting(issuer, mention):
    header = f"{issuer}\nPeríodo de 01/01/2032 a 31/01/2032\nData Histórico Documento Valor Saldo\nSaldo Anterior 10,00"
    assert _kind([header + "\n01/01/2032 CREDITO 1,00 11,00", mention + "\n02/01/2032 DEBITO -1,00 10,00"]) is None


def changed(cooperative, value, replacement):
    pages = cells(cooperative, *book(cooperative))
    assert any(t == value for page in pages for _, _, t in page)
    return [[(x, y, replacement if t == value else t) for x, y, t in page] for page in pages]


@pytest.mark.parametrize("old,new", [("03/01/2032", "03/01"), ("1,23 D", "-1,23 C"),
                                      ("04/01/2032", "30/02/2032"), ("4,21 C", "")])
def test_posting_requires_unambiguous_day_and_signed_value(old, new):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(changed(False, old, new)))


def test_same_token_in_date_column_is_not_a_continuation():
    pages = cells(False, *book(False))
    pages[1] = [(21 if t.startswith("23/12") else x, y, t) for x, y, t in pages[1]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


def test_missing_header_does_not_erase_the_new_account_or_discard_the_second_page():
    pages = cells(False, *book(False))
    pages[1].insert(0, (21, 789, "Agência: 0555 Conta: 000111-4"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


def test_one_cent_discrepancy_cannot_be_fixed_by_changing_a_movement():
    parsed = parse_pdf_transactions(positioned_pdf(changed(True, "368,77", "368,78")))
    assert [cents(t.amount) for t in parsed.transactions] == [f.cents for f in book(True)[1]]
    assert not parsed.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("marker", ["Conta: 090003-5", "Agência: 0789", "Moeda: USD", "SAC Bradesco",
                                    "Período de 01/03/2032 a 31/03/2032"])
@pytest.mark.parametrize("cooperative", [True, False])
def test_context_on_next_page_is_not_a_history_continuation(marker, cooperative):
    pages = cells(cooperative, *book(cooperative))
    pages[1].insert(0, (98, 789, marker))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("label", ["PIX NÃO EFETIVADO", "TRANSFERÊNCIA EM ANÁLISE", "SALDO DO DIA",
                                   "PIX REJEITADO", "PIX NÃO REALIZADO"])
def test_unsettled_or_control_cannot_be_confirmed_by_arithmetic(label):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(changed(True, "PIX DEBITO", label)))


def test_counter_gap_preserves_cash_for_review_without_global_validation():
    data = positioned_pdf(changed(True, "Pág. 1 de 2", "Pág. 1 de 3"))
    parsed = parse_pdf_transactions(data)
    assert parsed.parse_metrics["partial_statement"] and not parsed.parse_metrics["financial_controls_validated"]
    assert [cents(t.amount) for t in parsed.transactions] == [f.cents for f in book(True)[1]]


@pytest.mark.parametrize("closing", ["31/01/2032", "01/02/2032"])
def test_closing_must_not_exceed_printed_period(closing):
    pages = changed(False, "31/01/2032", closing)
    pages[0].insert(3, (21, 752, "Período de 01/01/2032 a 31/01/2032"))
    if closing == "01/02/2032":
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(positioned_pdf(pages))
    else:
        assert parse_pdf_transactions(positioned_pdf(pages)).parse_metrics["financial_controls_validated"]


def test_sequential_ledger_never_loses_a_short_or_damaged_posting():
    text = """Sicredi
Cooperativa: 0754 Conta: 407119-2
Extrato (Período de 30/12/2031 a 02/01/2032)
Data Histórico Documento Valor (R$) Saldo (R$)
Saldo Anterior 15,42
31/12/2031 CREDITO 201 2,00 17,42
02/01 DEBITO BRADESCO 202 -7,42 10,00
SicrediFone 0800 000 0000"""
    result = parse_verified_statement([text])
    assert [r.transaction.date for r in result.rows] == ["2031-12-31", "2032-01-02"]
    for damaged in ("", "02/01/203", "03/01", "31/02", "02/XX"):
        with pytest.raises(PdfFinancialValidationError):
            parse_verified_statement([text.replace("02/01 DEBITO", damaged + " DEBITO")])
    for signed in ("- 7,42", "-R$ 7,42", "−   7,42"):
        actual = parse_verified_statement([text.replace("-7,42", signed)])
        assert cents(actual.rows[-1].transaction.amount) == -742
        assert actual.rows[-1].transaction.description == "DEBITO BRADESCO 202"
    for bad_opening in ("15,427", "+ 15,42X", "- + 15,42", "15,42 0,00"):
        with pytest.raises(PdfFinancialValidationError):
            parse_verified_statement([text.replace("15,42", bad_opening)])


@pytest.mark.parametrize("memo", ["SALDO ANTERIOR", "SALDO ANTERIOR EM CONTA"])
def test_position_and_amount_do_not_open_another_ledger(memo):
    pages = cells(False, *book(False))
    pages[1][1] = (*pages[1][1][:2], memo)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


def test_unpositioned_cd_pair_owns_the_following_narrative():
    lines = ["Banco do Brasil", "Extrato Conta Corrente", "Agência: 0198 Conta: 0018421-3",
             "Emissão: 05/06/2030", "Data Histórico Documento Valor Saldo",
             "30/04/2030 Saldo Anterior 18,45 C", "02/05/2030 Pix Pago 003.018 22,50 D 4,05 D",
             "19/02 PAPELARIA", "03/05/2030 Pix Recebido 000.123 7,25 C 3,20 C", "31/05/2030 Saldo Final 3,20 C"]
    pages = [[(30, 760 - i * 22, s) for i, s in enumerate(lines)]]
    parsed = parse_pdf_transactions(positioned_pdf(pages))
    assert [(r.description, cents(r.amount)) for r in parsed.transactions] == [
        ("Pix Pago 19/02 PAPELARIA", -2250), ("Pix Recebido", 725)]
    assert [r.external_reference_id for r in parsed.canonical_transactions] == ["003.018", "000.123"]
    assert parsed.parse_metrics["document_period_unavailable"]
    pages[0].insert(8, (30, 595, "9,15 D"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("signed", ["- 1,23", "-R$ 1,23"])
def test_positioned_and_flat_amounts_obey_the_same_sign(signed):
    parsed = parse_pdf_transactions(positioned_pdf(changed(True, "-1,23", signed)))
    assert [cents(t.amount) for t in parsed.transactions] == [f.cents for f in book(True)[1]]
    assert parsed.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("month,start", [(2, 1), (2, 2), (1, 3)])
def test_period_breaks_and_counter_restarts_preserve_positions_and_pages(month, start):
    from dataclasses import replace
    from datetime import date

    opening, facts = book(True)
    later = []
    for f in facts:
        posted = date.fromisoformat(f.day).replace(month=month)
        if month == 1:
            posted = posted.replace(day=posted.day + 2)
        later.append(replace(f, day=posted.isoformat(), position=f.position + facts[-1].position - opening))
    pages = cells(True, opening, facts)
    new_pages = cells(True, facts[-1].position, later)
    new_pages[0][3] = (21, 746, f"Extrato (Período de {start:02}/{month:02}/2032 a 28/{month:02}/2032)")
    a = build_default_conversion_pipeline().run(filename="blocks.pdf", raw_bytes=positioned_pdf(pages + new_pages),
                                                analysis_id="blocks").analysis_data
    actual = [(r.date, r.description, r.document_number, cents(r.amount), r.source_page) for r in a.preview_transactions]
    assert actual == [(f.day, f.memo, f.reference, f.cents, f.page + offset)
                      for rows, offset in ((facts, 0), (later, len(pages))) for f in rows]
    assert [p["pages"] for p in a.document_parts] == [[1, 2], [3, 4]]
    assert a.pdf_processing_metrics["scheduled_entries_excluded"] == 6
    assert bool(a.pdf_processing_metrics["financial_controls_validated"]) == (month == 2 and start == 1)
    if month == 1 or start != 1:
        assert a.closing_balance is None and build_pdf_review_guidance(a)


def test_no_split_header_or_issuer_in_a_flat_ledger_with_a_bank_counterparty():
    header = "Período de 01/01/2032 a 31/01/2032\nData Histórico Doc. Montante Saldo\nSaldo Anterior 10,00"
    assert _kind([header + "\n01/01/2032 CREDITO 1,00 11,00", "02/01/2032 DEBITO BRADESCO -1,00 10,00"]) is None
