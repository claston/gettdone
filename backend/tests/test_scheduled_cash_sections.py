"""Signed native sections must not anticipate cash or suppress settled repeats."""

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.normalization.text import normalize_description_text
from app.application.pdf_parser import parse_pdf_transactions
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.scheduled_cash import FUTURE, POSTED, sample

HEADER = ("Extrato bancário", "Agência 1234 Conta 123456-8", "Período: 01/01/2026 a 15/02/2026")
COLUMNS = "Data Lançamento Valor"
ROW = "02/01/2026 PIX ENVIADO LOJA LIMA -17,50"
NEXT = "03/01/2026 PIX RECEBIDO SOL +35,00"
PENDING = (FUTURE, COLUMNS, ROW)


def parse(*pages):
    return parse_pdf_transactions(generate_native_text_pdf(pages))


def test_descending_intervals_and_each_occurrence_survive_conversion():
    raw, expected = sample()
    result = build_default_conversion_pipeline().run(filename="extrato.pdf", raw_bytes=raw, analysis_id="scheduled")
    data, parsed = result.analysis_data, result.parsed_document
    assert len(expected) == 144
    assert [(r.date, round(100 * r.amount), r.description, r.external_reference_id, r.source_page, r.running_balance)
            for r in parsed.canonical_transactions] == expected
    assert sum(len(r.source_line_refs) == 2 for r in parsed.canonical_transactions) == 68
    assert (data.bank_branch, data.account_number) == ("1234", "123456-8")
    assert data.opening_balance is data.closing_balance is None
    assert parsed.parse_metrics["document_start"] == "2026-01-01"
    assert parsed.parse_metrics["document_end"] == "2026-02-15"
    assert parsed.parse_metrics["printed_balance_checks"] == 34
    assert not parsed.parse_metrics.get("financial_controls_validated")
    assert not parsed.parse_metrics.get("statement_validation_failed")
    assert data.pdf_processing_metrics["scheduled_entries_excluded"] == 8
    assert data.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    for rows in (data.preview_transactions, data.report_transactions):
        assert [(r.date, round(r.amount * 100), r.description, r.document_number, r.source_page, r.running_balance)
                for r in rows] == [(d, c, normalize_description_text(h), ref, p, b) for d, c, h, ref, p, b in expected]
        assert "scheduled_transactions_excluded" in rows[0].warning_types
        assert len({r.transaction_id for r in rows}) == len(expected)


@pytest.mark.parametrize("offset", [0, 1, 3])
@pytest.mark.parametrize("future,posted,columns", [
    (FUTURE, POSTED, COLUMNS),
    (FUTURE, POSTED, "Data Descrição Valor"),
    ("Lançamentos futuros/pendentes", POSTED, COLUMNS),
    ("Pagamentos agendados:", "Lançamentos realizados", "Data Histórico Valor"),
    ("Transações pendentes", "Lançamentos do período", "Data Lançamento Valor (R$)"),
])
def test_schedule_before_between_and_after_identical_cash(offset, future, posted, columns):
    entries = (ROW, NEXT, ROW)
    page = (*HEADER, posted, columns, *entries[:offset], future, columns, ROW,
            "Total de agendamentos R$ 17,50", *((posted, columns, *entries[offset:]) if offset < 3 else ()))
    result = parse(page)
    assert [(r.date, r.amount) for r in result.transactions] == [
        ("2026-01-02", -17.5), ("2026-01-03", 35), ("2026-01-02", -17.5)]
    assert result.parse_metrics["scheduled_entries_excluded"] == 1


@pytest.mark.parametrize("columns", ["Data Histórico Valor", "Data Descrição Valor", COLUMNS])
def test_ocr_text_preserves_scheduled_boundary_even_with_a_summary(columns):
    from tests.test_sicoob_channel_pending import parse_pages

    lines = (*HEADER, POSTED, columns, ROW, FUTURE, columns, ROW, "Total de agendamentos R$ 17,50",
             POSTED, columns, NEXT, ROW)
    parsed = parse_pages([[(s, .08, .05 + .033 * i) for i, s in enumerate(lines)]], "ocr")
    assert [r.amount for r in parsed.transactions] == [-17.5, 35, -17.5]
    assert parsed.parse_metrics["scheduled_entries_excluded"] == 1


def test_scheduled_section_crosses_page_and_does_not_bind_posted_year(monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "true")
    monkeypatch.setattr("app.application.pdf_parser._extract_pdf_page_texts_with_ocr",
                        lambda *args, **kwargs: pytest.fail("A verified exclusion must not trigger an OCR retry"))
    result = parse(
        (*HEADER, *PENDING, "Página 1 de 3"),
        (COLUMNS, "01/05/2026 PAGAMENTO DE LUZ -23,80", POSTED, COLUMNS, NEXT, "Página 2 de 3"),
    )
    assert [(r.date, r.amount, r.source_page) for r in result.canonical_transactions] == [("2026-01-03", 35, 2)]
    assert result.parse_metrics["partial_statement"]
    assert result.parse_metrics["scheduled_entries_excluded"] == 2
    assert {"scheduled_transactions_excluded", "partial_statement"} <= set(result.canonical_transactions[0].warnings)


def test_control_words_in_memo_and_detail_are_not_boundaries():
    result = parse((*HEADER, *PENDING, POSTED, COLUMNS,
                    "03/01/2026 PIX RECEBIDO REFERENTE AO SALDO DO DIA +9,00",
                    "Complemento: lançamentos futuros", ROW))
    assert [r.description for r in result.transactions] == [
        "PIX RECEBIDO REFERENTE AO SALDO DO DIA Complemento: lançamentos futuros", "PIX ENVIADO LOJA LIMA"]


@pytest.mark.parametrize("head", [HEADER, ()])
def test_explicit_sections_separate_full_dates_even_without_column_titles(head):
    result = parse((*head, FUTURE, ROW, POSTED, NEXT, ROW))
    assert [(r.date, r.amount) for r in result.transactions] == [("2026-01-03", 35), ("2026-01-02", -17.5)]
    assert result.parse_metrics["scheduled_entries_excluded"] == 1
    assert bool(result.parse_metrics.get("document_period_unavailable")) == (not head)


def test_merchant_named_total_and_already_settled_schedule_remain_cash():
    result = parse((*HEADER, "Agendamentos futuros", COLUMNS, ROW,
                    "Lançamentos contabilizados", COLUMNS, "02/01/2026 TOTAL EXPRESS -8,50",
                    "02/01/2026 PIX AGENDADO EFETIVADO -15,00"))
    assert [r.amount for r in result.transactions] == [-8.5, -15]
    assert result.parse_metrics["scheduled_entries_excluded"] == 1


def test_scheduled_period_cannot_supply_missing_cash_year():
    with pytest.raises(PdfFinancialValidationError):
        parse((HEADER[0], FUTURE, HEADER[-1], COLUMNS, ROW, POSTED, COLUMNS, "03/01 PIX RECEBIDO SOL +35,00"))
    with pytest.raises(PdfFinancialValidationError):
        parse((FUTURE, ROW, POSTED, "03/01 PIX RECEBIDO SOL +35,00"))


def test_consistent_repeated_openings_are_not_movements():
    result = parse((*HEADER, *PENDING, POSTED, COLUMNS, "Saldo anterior +100,00", ROW),
                   (POSTED, COLUMNS, "Saldo anterior +100,00", NEXT))
    assert [r.amount for r in result.transactions] == [-17.5, 35]
    assert result.parse_metrics["printed_opening_balance"] == 100
    assert not result.parse_metrics.get("statement_validation_failed")


def test_split_posting_keeps_both_memo_lines_and_value_source():
    result = parse((*HEADER, *PENDING, POSTED, COLUMNS, "02/01/2026 PIX ENVIADO", "LOJA LIMA", "-17,50", NEXT))
    first, second = result.canonical_transactions
    assert (first.description, first.amount, second.amount) == ("PIX ENVIADO LOJA LIMA", -17.5, 35)
    assert first.source_line_refs == ((1, 9), (1, 10), (1, 11))


def test_daily_positions_under_an_inferred_single_value_profile():
    columns = "Data Histórico Valor"
    body = (POSTED, columns, "03/01/2026 Saldo do dia: +152,50", NEXT, NEXT,
            "02/01/2026 Saldo do dia: +82,50", ROW, "Saldo anterior: +100,00")
    control = parse((*HEADER, *body))
    assert [r.amount for r in control.transactions] == [35, 35, -17.5]
    raw = generate_native_text_pdf(((*HEADER, FUTURE, columns, ROW, *body),))
    result = build_default_conversion_pipeline().run(filename="extrato.pdf", raw_bytes=raw, analysis_id="signed")
    data = result.analysis_data
    assert [(r.amount, r.running_balance) for r in data.preview_transactions] == [(35, None), (35, None), (-17.5, None)]
    assert data.bank_name is None
    assert data.pdf_processing_metrics["scheduled_entries_excluded"] == 1
    assert data.pdf_processing_metrics["printed_balance_checks"] == 2
    assert data.opening_balance == 100
    assert data.closing_balance is None


@pytest.mark.parametrize("suffix", [
    ("Outras movimentações", ROW),
    ("Movimentações", COLUMNS, NEXT),
    ("Total de agendamentos R$ 17,50", COLUMNS, NEXT),
    (POSTED, COLUMNS, "03/01/2026 PIX AGENDADO LOJA -17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX ENVIADO", FUTURE, "-17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX ENVIADO", "Saldo do dia", "-17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX ENVIADO", "PIX RECEBIDO NOVO", "-17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX ENVIADO", "Outras movimentações", "-17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX ENVIADO SEM VALOR"),
    (POSTED, COLUMNS, "03/01/2026 PIX ENVIADO LOJA +17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX RECEBIDO LOJA -17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX LOJA 17,50"),
    (POSTED, COLUMNS, "03/01/2026 PIX ENVIADO LOJA -17,50 +3,00"),
    (POSTED, COLUMNS, "01/05/2026 PIX ENVIADO LOJA -17,50"),
    (POSTED, COLUMNS, "Agência 1234 Conta 333333-9", NEXT),
])
def test_uncertain_transition_or_posting_never_publishes_a_prefix(suffix):
    with pytest.raises(PdfFinancialValidationError):
        parse((*HEADER, POSTED, COLUMNS, ROW, *PENDING, *suffix))


def test_different_daily_position_warns_without_changing_the_printed_amount():
    result = parse((*HEADER, *PENDING, POSTED, COLUMNS, "Saldo do dia 03/01/2026 R$ 135,01",
                    NEXT, "Saldo do dia 02/01/2026 R$ 100,00"))
    assert [r.amount for r in result.transactions] == [35]
    assert result.parse_metrics["statement_validation_failed"]
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert "financial_validation_failed" in result.canonical_transactions[0].warnings


def test_ordinary_inline_and_summary_without_scheduled_rows():
    for summary in ((), ("Total de agendamentos R$ 0,00",)):
        result = parse((*HEADER, *summary, POSTED, COLUMNS, ROW, NEXT))
        assert [r.amount for r in result.transactions] == [-17.5, 35]
        assert not result.parse_metrics.get("scheduled_entries_excluded")
        assert result.parse_metrics["selected_parser"] == "inline"


def test_bound_cash_and_balance_grid_keeps_authority():
    result = parse(("Extrato bancário", FUTURE, "Data Histórico Valor Saldo", ROW,
                    POSTED, "Data Histórico Valor Saldo", NEXT + " 135,00"))
    assert result.parse_metrics["parser_selection_reason"] == "printed_statement_columns"
    assert [(r.amount, r.running_balance) for r in result.canonical_transactions] == [(35, 135)]
