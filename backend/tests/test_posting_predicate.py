"""Documentary decoration must not change which operation was executed."""
import pytest

from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.cash_section import explicit_completion
from app.application.parsers.posting_authority import PostingScope, include_posting, unsettled_posting
from app.application.parsers.sheet import parse_operational_sheet_rows
from tests.h3_finance.cases import Scenario, build
from tests.h3_finance.reader import observe, render
from tests.h3_finance.statements import BUSINESS
from tests.test_posting_authority import _analysis, _physical
from tests.test_scheduled_cash_sections import COLUMNS, FUTURE, NEXT, POSTED
from tests.test_scheduled_cash_sections import HEADER as SIGNED_HEADER

HEADER = ("Data", "Histórico", "Valor", "Situação")
FEE = ("09/03/2026", "TARIFA", "-1,00", "Efetivado")


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
@pytest.mark.parametrize("event", ["PIX DEBITADO", "PIX LIQUIDADO - PEDIDO 411"])
def test_one_explicit_debit_cannot_be_omitted_behind_a_reference(fmt, event):
    for prefix in ("", "123 ", "001 - ", "DOC. 00491: ", "[0451] ", "NSU 078 | ", "REF. 78 / "):
        source = (HEADER, FEE, (FEE[0], prefix + event, "-13,22", "Pendente"))
        assert observe(fmt, source).blocked, prefix
        with pytest.raises(InvalidFileContentError):
            parse_operational_sheet_rows("test." + fmt, render(fmt, source))


@pytest.mark.parametrize("prefix", ["", "00017 / ", "(033) ", "COD. 071 - ", "DOC 123: ", "BCO 341 | "])
@pytest.mark.parametrize("memo", [
    "PIX: DEBITADO", "PIX - FOI LIQUIDADO. REF 91", "TED 005 CREDITADA", "PIX DEBI\nTADO",
    "TRANSFERÊNCIA AGENDADA E DEPOIS EFETIVADA", "PIX Complemento: DEBITADO",
    "PIX LIQUIDADO - PEDIDO 411", "DEVOLUÇÃO EFETIVADA DE TED NÃO PAGA", "TARIFA DEBITADA",
])
def test_executed_event_has_the_same_authority_in_a_cell_and_in_an_excluded_section(prefix, memo):
    decorated = prefix + memo
    with pytest.raises(InvalidFileContentError):
        include_posting(decorated, ["Pendente"])
    scope = PostingScope(excluded=True)
    with pytest.raises(InvalidFileContentError):
        scope.omit(decorated)
    assert not scope.metrics()
    assert include_posting(decorated, ["Efetivada"])


@pytest.mark.parametrize("memo", [
    "PIX NÃO DEBITADO", "PIX AGENDADO REF. TED LIQUIDADA", "PIX REFERENTE A PIX DEBITADO",
    "ESTORNO DE PIX DEBITADO", "PIX LOJA DEBITADO LTDA", "PIX Favorecido: PIX LIQUIDADO",
    "PIX NOTA: COMPRA PAGA", "PIX Referência: TED DEBITADA", "PIX 315 AGUARDANDO LIQUIDAÇÃO",
])
def test_another_event_or_negative_predicate_does_not_execute_an_instruction(memo):
    for prefix in ("", "123 ", "DOC 712 / "):
        desc = prefix + memo
        assert not include_posting(desc, ("Pendente",))
        scope = PostingScope(excluded=True)
        scope.omit(desc)
        assert scope.metrics() == {"scheduled_entries_excluded": 1}


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_eligibility_view_does_not_rewrite_code_reference_memo_or_repeated_occurrences(fmt):
    rows = [(FEE[0], f"{code} PIX AGENDADO", "-13,22", "Efetivado", "00411")
            for code in ("123", "124", "123")]
    source = ((*HEADER, "Documento"), *rows, (FEE[0], "123 PIX NÃO DEBITADO", "-13,22", "Pendente", "00411"))
    data = _analysis(render(fmt, source), fmt)
    assert data.unposted_count == 1
    assert [(r.description, r.document_number, r.amount) for r in data.report_transactions] == [
        (row[1], row[-1], -13.22) for row in rows]


@pytest.mark.parametrize("body", ["ESTORNO DE PIX CANCELADO", "PIX LOJA CANCELADO LTDA",
                                  "PIX AGENDADO E EFETIVADO", "PIX EFETIVADO, DEPOIS CONTESTADO"])
def test_metadata_cannot_confirm_a_subsequent_failure_or_turn_a_name_into_a_status(body):
    desc = "DOC 827 - " + body
    assert not unsettled_posting(desc)
    assert unsettled_posting(desc + " NÃO EFETIVADO")


def test_status_column_of_native_pdf_binds_the_decorated_memo():
    header = ("Data", "Descrição", "Documento", "Tipo", "Situação", "Valor", "Saldo")
    actual = ("08/03/2025", "PIX RECEBIDO", "888002", "Crédito", "Efetivado", "8,00", "78,00")

    def parse(memo):
        other = ("09/03/2025", memo, "888001", "Débito", "Pendente", "13,00", "")
        return _analysis(_physical((*BUSINESS, header, other, actual), (24, 98, 234, 305, 367, 445, 525)))

    assert parse("123 PIX ENVIADO").unposted_count == 1
    with pytest.raises(InvalidFileContentError):
        parse("123 PIX DEBITADO")


@pytest.mark.parametrize("kind", ["timed_return", "group_return"])
@pytest.mark.parametrize("split", [False, True])
def test_an_execution_in_a_non_cash_section_survives_a_wrapped_code_and_predicate(kind, split):
    first, second = build(Scenario(kind, "pdf")).rows
    def read(verb):
        lines = ["123 PIX", verb] if split else ["123 PIX " + verb]
        if kind == "timed_return":
            lines[0] = "10/09/2026 15:20 - 18,47 " + lines[0]
            lines.extend(second[-2:])
        else:
            lines[-1] += " DEBITO R$ 18,47"
        return observe("pdf", (first, ("Lançamentos futuros", second[1], *lines)))

    assert [x.cents for x in read("AGENDADO").entries] == [7320]
    assert read("DEBITADO").blocked


def test_ocr_uses_event_and_detail_but_never_counterparty_to_resolve_a_conflict():
    cells = build(Scenario("section", "ocr")).rows

    def read(name, detail):
        changed = {0.23: "123 PIX", 0.43: name, 0.62: detail}
        return observe("ocr", tuple((changed.get(x, text) if y == 0.42 else text, x, y) for text, x, y in cells))

    assert [x.cents for x in read("PIX DEBITADO", "Agendado").entries] == [-2137]
    assert read("PRAIA", "CREDITADO").blocked


@pytest.mark.parametrize("memo", [
    "PIX Nº 00072 EFETIVADO", "PIX N.º 0045 DEBITADO", "PIX [A-771] EFETIVADO", "TRANSFERÊNCIA VIA PIX EFETIVADA",
    "PAGAMENTO DE BOLETO EFETIVADO", "DOC 315 DEBITADO", "PIX CRÉDITO 315 CREDITADO",
    "PIX DÉBITO 00.128-5 LIQUIDADO", "PIX ANTERIOR EFETIVADO", "PIX EFETIVADO?",
    "OPERAÇÃO EFETIVADA", "TRANSAÇÃO LIQUIDADA", "TRANSFERÊNCIA BANCÁRIA EFETIVADA",
    "PIX ENVIADO E LIQUIDADO", "EFETIVADO", "EFETIVADO - PEDIDO 411", "PIX Nº: 007 DEBITADO",
    "PIX Nº 780-9 LIQUIDADO", "EMPRÉSTIMO EFETIVADO", "PIX DEBITADO EM 10/05/2026",
    "PIX 00.128-X EFETIVADO", "PIX [A-771-B] EFETIVADO", "DOC. 00872-3 TED LIQUIDADA",
    "PIX AGENDADO 807 EFETIVADO", "TRANSFERÊNCIA VIA PIX 307 EFETIVADA",
])
def test_document_role_and_event_qualifier_cannot_hide_a_conflict(memo):
    for prefix in ("", "123 ", "NSU 7 "):
        assert explicit_completion(prefix + memo)
        with pytest.raises(InvalidFileContentError):
            include_posting(prefix + memo, ["Cancelada"])


@pytest.mark.parametrize("memo", [
    "PIX NÃO FOI EFETIVADO", "TARIFA REFERENTE A PIX EFETIVADO", "PIX PARA LOJA PAGAMENTO EFETIVADO LTDA",
    "PIX AGENDADO REF. TED LIQUIDADA", "PIX AGENDADO PARA PAGAMENTO DE BOLETO JÁ LIQUIDADO",
    "PIX REFERENTE A TED LIQUIDADA", "PIX REF. A PAGAMENTO EFETIVADO EM OUTRA CONTA",
    "PIX REF. 00.128-X DE OUTRO PAGAMENTO EFETIVADO", "PIX REF. 771 TED LIQUIDADA",
    "PIX PARA LOJA A-771-B EFETIVADO LTDA", "PIX AGENDADO 807 NÃO EFETIVADO",
    "TRANSFERÊNCIA VIA PIX 307 NÃO EFETIVADA", "OPERAÇÃO NÃO FOI EFETIVADA",
])
def test_unrelated_predicate_cannot_invalidate_a_future_appendix(memo):
    assert not explicit_completion("123 " + memo)
    assert explicit_completion("EFETIVADO")


@pytest.mark.parametrize("event", ["TARIFA", "REEMBOLSO", "ESTORNO"])
def test_nominal_reference_in_an_appendix_is_not_explicit_completion(event):
    assert not explicit_completion(f"123 {event} DE PAGAMENTO NÃO AUTORIZADO")
    assert explicit_completion(f"123 {event} EFETIVADO DE PAGAMENTO NÃO AUTORIZADO")


@pytest.mark.parametrize("memo", ["PIX AGENDADO 807 EFETIVADO", "018 PIX AGENDADO Nº: 771 LIQUIDADO",
                                  "PIX AGENDADO 00.128-X EFETIVADO", "PIX AGENDADO [A-771-B] EFETIVADO",
                                  "PIX AGENDADO E DEPOIS EFETIVADO"])
def test_an_execution_after_a_qualified_instruction_still_resolves_its_own_state(memo):
    assert not unsettled_posting(memo)
    assert include_posting(memo, ["Concluída"])
    with pytest.raises(InvalidFileContentError):
        include_posting(memo, ["Pendente"])


@pytest.mark.parametrize("shuffled", [False, True])
def test_positive_status_cannot_be_lost_when_a_business_grid_moves_to_the_future(shuffled):
    header = ("Data", "Descrição", "Documento", "Tipo", "Situação", "Valor", "Saldo")
    actual = ("08/03/2025", "PIX RECEBIDO", "888002", "Crédito", "Efetivado", "8,00", "78,00")

    def read(status, memo="123 PIX ENVIADO"):
        other = ("09/03/2025", memo, "888001", "Débito", status, "13,00", "")
        return _analysis(_physical((*BUSINESS, header, actual, "Lançamentos futuros", header, other),
                                   (24, 98, 234, 305, 367, 445, 525), shuffled=shuffled))

    assert read("Pendente").pdf_processing_metrics["scheduled_entries_excluded"] == 1
    for status in ("Efetivado", "Contestada", ""):
        with pytest.raises(InvalidFileContentError):
            read(status)
    with pytest.raises(InvalidFileContentError):
        read("Pendente", "123 PIX DEBITADO")


@pytest.mark.parametrize("name", ["PIX DE ESCOLA FUTURO S/A", "PIX LOJA CANCELADO S/A"])
def test_separators_in_a_legal_suffix_do_not_change_a_posting(name):
    for prefix in ("", "DOC 00872: "):
        assert include_posting(prefix + name, ["Liquidada"])
        assert unsettled_posting(prefix + name + " NÃO DEBITADO")


def test_a_detail_belongs_to_its_own_scheduled_row_before_exclusion():
    rows = (*SIGNED_HEADER, POSTED, COLUMNS, NEXT, FUTURE, COLUMNS, "02/01/2026 123 PIX -17,50")
    assert [r.cents for r in observe("pdf", ((*rows, "Complemento: AGENDADO"),)).entries] == [3500]
    assert observe("pdf", ((*rows, "Complemento: DEBITADO"),)).blocked


def test_excluded_group_without_posted_day_still_checks_the_whole_memo():
    first, _ = build(Scenario("group_return", "pdf")).rows
    assert observe("pdf", ((*first, "123 PIX", "DEBITADO DEBITO R$ 18,47"),)).blocked
    control = observe("pdf", ((*first, "123 PIX", "AGENDADO DEBITO R$ 18,47"),))
    assert [x.cents for x in control.entries] == [7320] and control.scheduled == 1


def test_a_bare_execution_after_a_page_break_cannot_be_silently_discarded():
    first, second = build(Scenario("timed_return", "pdf")).rows
    heading = (*first, "10/09/2026 15:20 - 18,47 123 PIX")
    assert observe("pdf", (heading, ("DEBITADO", *second[-2:]))).blocked


@pytest.mark.parametrize("prefix", ["", "123 "])
def test_wrapped_group_recipient_is_not_the_owner_and_a_second_event_cannot_merge(prefix):
    first, _ = build(Scenario("group_return", "pdf")).rows
    start = (*first[:-1], prefix + "PIX ENVIADO AGÊNCIA 0099 CONTA 2020")
    parsed = observe("pdf", ((*start, "DÉBITO R$ 18,47"),))
    assert [x.cents for x in parsed.entries] == [7320, -1847]
    assert parsed.account != "2020"
    assert observe("pdf", ((*start, prefix + "PIX DEBITADO DÉBITO R$ 18,47"),)).blocked
