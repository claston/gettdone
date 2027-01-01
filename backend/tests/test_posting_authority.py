"""Execution belongs to an occurrence, never to an amount or to a substring."""
import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.cash_section import unsettled_posting
from app.application.parsers.sheet import parse_operational_sheet_rows
from app.application.pdf_parser import parse_pdf_transactions
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.h3_finance.cases import Scenario, build
from tests.h3_finance.reader import observe, render
from tests.h3_finance.statements import BUSINESS, BUSINESS_HEADER, positioned
from tests.test_business_type_columns import physical


@pytest.mark.parametrize("memo", [
    "Estorno de PIX cancelado", "DEVOLUÇÃO EFETIVADA DE TED NÃO PAGA", "PIX LOJA AGENDADO LTDA",
    "TARIFA DE PAGAMENTO NÃO AUTORIZADO", "PIX RECEBIDO", "PIX AGENDADO EFETIVADO",
    "PIX LOJA CANCELADO LTDA", "PIX RECEBIDO REF. SALDO DO DIA", "Tarifa de cancelamento de agendamento",
    "PIX AGENDADO E EFETIVADO", "PIX EFETIVADO, DEPOIS CONTESTADO", "PIX LOJA FUTURA",
    "Devolução recebida de pagamento cancelado", "PIX CRÉDITO CONTESTADO E LIQUIDADO",
    "PIX BRASIL FUTURO TECNOLOGIA LTDA", "PIX RECEBIDO DE ESCOLA FUTURO LTDA",
    "LANÇAMENTOS FUTUROS LTDA", "PIX RECEBIDO Complemento: lançamentos futuros",
])
def test_reference_to_another_event_is_not_its_status(memo):
    assert not unsettled_posting(memo)


@pytest.mark.parametrize("memo", [
    "PIX NÃO FOI CONCLUÍDO", "Transferência em análise", "Pagamento processando", "Crédito não lançado",
    "PIX 3526 CANCELADO", "PIX CANCELADO APÓS ENVIO", "CRÉDITO DE ESTORNO DE PIX FALHOU",
    "PIX SOLICITAÇÃO AINDA NÃO ACEITA", "PAGAMENTO sujeito a confirmação", "PIX NÃO DEBITADO",
    "PIX NÃO AUTORIZADO", "PIX NÃO PAGO", "PIX AGUARDANDO APROVAÇÃO", "PIX SEM EFEITO", "PIX FALHOU",
    "ESTORNO DE PIX CANCELADO NÃO EFETIVADO", "DEVOLUÇÃO RECUSADA", "TED AGUARDANDO AUTORIZAÇÃO",
    "PIX SEM SUCESSO", "PIX AGUARDANDO PROCESSAMENTO", "TED AGUARDANDO EFETIVAÇÃO",
    "PIX A PROCESSAR", "PIX FALHA NO PROCESSAMENTO", "PAGAMENTO EM ABERTO",
    "PIX DE ESCOLA FUTURO LTDA NÃO EFETIVADO", "PIX NÃO EFETIVADO ESCOLA FUTURO LTDA",
    "PIX NÃO DEBITADO Complemento: lançamentos futuros", "PIX PENDENTE Complemento: pagamentos agendados",
])
def test_status_of_current_event_cannot_be_confirmed_by_position(memo):
    assert unsettled_posting(memo)


@pytest.mark.parametrize("value", ["-27,130", "-27,1300", "-27,13000"])
def test_cent_precision_in_a_bound_typed_cell(value):
    row = ("09/03/2025", "PIX ENVIADO", "0021", "Débito", value, "50,87")
    assert parse_pdf_transactions(physical(row)).transactions[0].amount == -27.13
    for bad in ((*row[:4], value + "1", row[-1]), (row[0], "PIX NÃO ENVIADO", *row[2:]),
                (*row[:3], "Crédito", *row[4:])):
        with pytest.raises(InvalidFileContentError):
            parse_pdf_transactions(physical(bad))


@pytest.mark.parametrize("kind", ["timed_return", "group_return"])
@pytest.mark.parametrize("title", ["Lançamentos não efetivados (2)", "Lançamentos futuros (2)", "Operações previstas (2)",
                                   "Agendamentos futuros - 2 pagamentos", "Lançamentos futuros (2 operações)",
                                   "Lançamentos futuros: 2 itens"])
def test_repeated_columns_and_counts_do_not_post_the_excluded_pair(kind, title):
    first, second = build(Scenario(kind, "pdf")).rows
    result = observe("pdf", ((*first[:-1], "Agendamentos futuros (2)"), (title, *second[1:])))
    assert [(row.day, row.cents) for row in result.entries] == [("2026-09-11", 7320)]
    assert result.scheduled == 2 and result.pages == (1,)


@pytest.mark.parametrize("kind", ["timed_return", "group_return"])
def test_heading_with_conflicting_qualifier_is_not_a_return(kind):
    first, second = build(Scenario(kind, "pdf")).rows
    assert observe("pdf", (first, ("Lançamentos efetivados - 2 pendentes", *second[1:]))).blocked


@pytest.mark.parametrize("kind", ["timed_return", "group_return"])
def test_negative_qualifier_preserves_explicit_schedule_only(kind):
    first, second = build(Scenario(kind, "pdf")).rows
    for title, planned in (("Agendamentos futuros - ainda não debitados", 2), ("Lançamentos não efetivados", 0)):
        raw = render("pdf", (first[:-1], (title, *second[1:])))
        analysis = _analysis(raw)
        assert [row.amount for row in analysis.report_transactions] == [73.20]
        assert analysis.pdf_processing_metrics["scheduled_entries_excluded"] == planned
        assert analysis.unposted_count == 2 - planned
        assert ("scheduled_transactions_excluded" in analysis.preview_transactions[0].warning_types) == bool(planned)
        message = build_pdf_review_guidance(analysis)["message"]
        assert "futuros ou pendentes" not in message
        assert ("sem efetivação confirmada" in message) == (not planned)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("status", ["Status da transação", "Situação", "Estado da operação"])
def test_status_belongs_to_one_occurrence_only(fmt, status):
    headers = ("Data", "Descrição", "Valor", status, "Status de conciliação")
    debit = ("01/03/2026", "PIX ENVIADO", "-17,50", "Efetivado", "Pendente")
    returned = ("01/03/2026", "Estorno de PIX cancelado", "17,50", "Efetivado", "Cancelada")
    future = (*debit[:3], "Agendado", "")
    out = observe(fmt, (headers, debit, future, headers, returned, debit))
    assert [item.cents for item in out.entries] == [-1750, 1750, -1750]
    for state in ("Cancelada?", "Estornada", "Contestada", "Devolvida", "Não identificada"):
        assert observe(fmt, (headers, debit, (*future[:3], state, ""))).blocked
    assert observe(fmt, (headers, debit, (*headers[:3], "Saldo", ""), returned)).blocked


def test_sale_with_one_day_under_two_date_columns_is_not_proof_of_deposit():
    doc = build(Scenario("sale", "pdf"))
    with pytest.raises(InvalidFileContentError, match="venda"):
        parse_pdf_transactions(render("pdf", doc.rows))


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_do_not_erase_a_direct_conflict_or_a_posted_reversal(fmt):
    head = ("Data", "Histórico", "Valor", "Status da operação")
    original = ("09/03/2026", "PIX DEBITADO", "-13,22", "Efetivado")
    reversal = ("09/03/2026", "Estorno de PIX cancelado", "13,22", "Efetivado")
    assert observe(fmt, (head, (*original[:3], "Pendente"), reversal)).blocked
    assert observe(fmt, (head, original, (*reversal[:3], "Cancelado"))).blocked
    assert [item.cents for item in observe(fmt, (head, original, reversal)).entries] == [-1322, 1322]


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("day", ["Date", "Data de movimento", "Data de lançamento"])
def test_redundant_dates_and_unsigned_opposite_placeholder(fmt, day):
    headers = ("Data", day, "Histórico", "Valor", "D/C", "Débito")
    debit = ("2028-02-29", "29/02/2028", "PIX", "12,34", "D", "12,34")
    credit = ("2028-03-03", "03/03/2028", "PIX", "12,34", "C", "0,00")
    assert [(item.day, item.cents) for item in observe(fmt, (headers, debit, credit)).entries] == [
        ("2028-02-29", -1234), ("2028-03-03", 1234)]
    for wrong in (("2028-02-28", *debit[1:]), (*credit[:-1], "-0,00"), (*credit[:-1], "12,34"),
                  (*debit[:-1], "0,00"), (*credit[:-2], "", "0,00")):
        assert observe(fmt, (headers, wrong)).blocked


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("reverse", [True, False])
def test_exclusion_does_not_reset_direction_of_column(fmt, reverse):
    header = ("Data", "Descrição", "Valor", "Tipo", "Situação")
    for sign in ("", "+"):
        rows = [("13/07/2026", "PIX ALFA", sign + "43,12", "", "Efetivada"),
                ("13/07/2026", "PIX BETA", "55,08", "Débito", "Pendente")]
        if reverse:
            rows.reverse()
        source = (header, *rows)
        out = observe(fmt, source)
        raw = render(fmt, source)
        if sign:
            assert [item.cents for item in out.entries] == [4312]
            assert [r.amount for r in parse_operational_sheet_rows("test." + fmt, raw).rows] == [43.12]
        else:
            assert out.blocked
            with pytest.raises(InvalidFileContentError):
                parse_operational_sheet_rows("test." + fmt, raw)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_execution_with_reference_cannot_be_erased_by_status(fmt):
    header = ("Data", "Descrição", "Valor", "Situação")
    settled = ("13/07/2026", "PIX AGENDADO", "-43,12", "Efetivada")
    assert [r.cents for r in observe(fmt, (header, settled)).entries] == [-4312]
    for memo in ("PIX EFETIVADO EM 13/07/2026", "PIX LIQUIDADO - PEDIDO 411", "TED DEBITADA"):
        assert observe(fmt, (header, settled, ("13/07/2026", memo, "-2,34", "Cancelada"))).blocked


def _physical(rows, xs, *, shuffled=False):
    cells = [(x, 770 - 16 * i, text) for i, row in enumerate(rows)
             for x, text in zip(xs, (row,) if isinstance(row, str) else row) if text]
    return positioned_pdf([cells], shuffled=shuffled)


def _analysis(raw, fmt="pdf"):
    return build_default_conversion_pipeline().run(filename=f"extrato.{fmt}", raw_bytes=raw, analysis_id="posted").analysis_data


@pytest.mark.parametrize("kind,value", [("Débito", "12,35"), ("", "-12,35")])
def test_repeated_owner_keeps_only_an_intact_physical_grid(kind, value):
    owner = "Agência 1008 Conta 07881-3"
    first = (*BUSINESS, owner, BUSINESS_HEADER, ("09/03/2025", "PIX", "01234", "Crédito", "12,35", ""))
    row = ("10/03/2025", "LANÇAMENTOS FUTUROS LTDA", "01236", kind, value, "")
    for label in (owner, "Agência 1008 Conta 07881-4", "Agência 1009 Conta 07881-3"):
        raw = positioned_pdf(positioned((first, (label, row))))
        if label == owner:
            result = parse_pdf_transactions(raw)
            assert [(r.amount, r.source_page) for r in result.canonical_transactions] == [(12.35, 1), (-12.35, 2)]
        else:
            with pytest.raises(InvalidFileContentError):
                parse_pdf_transactions(raw)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_exclusion_notice_does_not_count_repeated_header_or_change_recommendation(fmt):
    headers = ("Data", "Histórico", "Valor", "Situação")
    row = ("01/03/2026", "PIX ENVIADO", "-17,50", "Efetivado")
    source = (headers, row, headers, (*row[:3], "Pendente"), (*row[:3], "Cancelada"))
    result = _analysis(render(fmt, source), fmt)
    assert result.unposted_count == 2
    assert result.pdf_processing_metrics is None
    note = build_pdf_review_guidance(result)
    assert note["category"] == "information" and "2 operações" in note["message"]
    assert build_pdf_review_guidance(_analysis(render(fmt, (headers, row)), fmt)) is None


@pytest.mark.parametrize("shuffled", [True, False])
def test_bound_status_and_memo_under_distinct_pdf_columns(shuffled):
    header = ("Data", "Descrição", "Documento", "Tipo", "Situação", "Valor", "Saldo")
    actual = ("08/03/2025", "PIX RECEBIDO", "888002", "Crédito", "Efetivado", "8,00", "78,00")
    canceled = ("09/03/2025", "COMPRA", "888001", "Débito", "Cancelada", "13,00", "")

    def read(first):
        return _analysis(_physical((*BUSINESS, header, first, actual), (24, 98, 234, 305, 367, 445, 525), shuffled=shuffled))

    result = read(canceled)
    assert [row.amount for row in result.report_transactions] == [8]
    assert "1 operação sem efetivação" in build_pdf_review_guidance(result)["message"]
    assert not result.pdf_processing_metrics["scheduled_entries_excluded"]
    for bad in ((canceled[0], "PIX DEBITADO", *canceled[2:]), (*canceled[:4], "Estornada", *canceled[5:])):
        with pytest.raises(InvalidFileContentError):
            read(bad)


@pytest.mark.parametrize("amount,refs", [("35,00", ("T101", "T102", "T103", "T104")),
                                         ("24,09", ("P8", "P4", "P5", "P7"))])
@pytest.mark.parametrize("shuffled", [True, False])
def test_balanced_ledger_cannot_erase_postings_named_after_totals(amount, refs, shuffled):
    def read(n, *, strip_dates=False, strip_refs=False):
        rows = [f"Extrato de {n} transferências efetivadas", "Conta: 1201", "Moeda: BRL",
                "Período: 01/04/2026 a 30/04/2026", ("Data", "Histórico", "Documento", "Valor"),
                ("", "Saldo inicial", "", "100,00")]
        for i, memo in enumerate(("Aporte", "Tarifa", "Total de entradas", "Total de saídas")):
            rows.append(("" if strip_dates and i >= 2 else f"0{i+1}/04/2026", memo,
                         "" if strip_refs and i >= 2 else refs[i], ("-" if i % 2 else "+") + amount))
        rows.append(("", "Saldo final", "", "100,00"))
        return _physical(rows, (40, 145, 315, 455), shuffled=shuffled)

    for n in (4, 2):
        raw = read(n, strip_dates=n == 2, strip_refs=n == 2)
        parsed = parse_pdf_transactions(raw)
        assert [row.external_reference_id for row in parsed.canonical_transactions] == list(refs[:n])
        assert all(r.source_regions and r.source_page == 1 for r in parsed.canonical_transactions)
        result = _analysis(raw)
        assert result.account_number == "1201"
        assert (result.opening_balance, result.closing_balance) == (100, 100)
        value = float(amount.replace(",", "."))
        assert [r.amount for r in result.report_transactions] == [value, -value] * (n // 2)
    for ambiguous in (read(4, strip_refs=True), read(4, strip_dates=True), read(2)):
        with pytest.raises(InvalidFileContentError):
            _analysis(ambiguous)
