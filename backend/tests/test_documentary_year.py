"""The date of a posting is determined before layout selection removes the header."""
import pytest

from app.application import pdf_parser
from app.application.errors import InvalidFileContentError
from app.application.normalization.date import infer_default_statement_year, parse_statement_date
from app.application.normalization.pdf_grouped_date_rules import parse_grouped_date_line
from app.application.parsers.pdf.statement_year import bind_statement_years
from tests.test_statement_review_policy import SANTANDER


@pytest.mark.parametrize("heading", ["setembro/2026", "Resumo - setembro/2026", "setembro /\n2026",
                                     "Competência:\nsetembro de 2026", "Mês de referência: 09/2026"])
def test_month_survives_profile_scope(heading):
    page = SANTANDER.replace("setembro/2026", heading + "\nEmissão: 05/03/2032")
    # Use the document number field to keep the sign unambiguous across profiles.
    page = page.replace("PIX RECEBIDO - ", "PIX RECEBIDO 123456 ").replace("PIX ENVIADO - ", "PIX ENVIADO 654321 ")
    parsed = pdf_parser._parse_pdf_transactions_from_page_texts([page])
    assert [(t.date, t.description.split()[:2], t.amount) for t in parsed.transactions] == [
        ("2026-09-01", ["PIX", "RECEBIDO"], 50), ("2026-09-02", ["PIX", "ENVIADO"], -20)]
    assert [t.source_page for t in parsed.canonical_transactions] == [1, 1]


@pytest.mark.parametrize("other", ["", "Emissão: 30/09/2030", "Vencimento 30/09/2030",
                                   "Agendamento em 10/09/2030", "PIX REF. 01/09/2030",
                                   "PIX REF.\n09/2024", "REFERÊNCIA DO PAGAMENTO\n09/2024", "PERÍODO ANTERIOR\n09/2024",
                                   "setembro/2016\nsetembro/2029", "setembro/2016\nPeríodo: ilegível"])
def test_unrelated_or_conflicting_dates_cannot_supply_a_year(other):
    with pytest.raises(InvalidFileContentError):
        pdf_parser._parse_pdf_transactions_from_page_texts([SANTANDER.replace("setembro/2026", other)])


@pytest.mark.parametrize("token", ["01/01", "31 DE DEZEMBRO", "29/02", "01/03/202", "01 MAR"])
def test_missing_evidence_never_uses_the_clock(token):
    with pytest.raises(InvalidFileContentError):
        parse_statement_date(token, fallback_year=None)


@pytest.mark.parametrize("token", ["01/01", "01 MAR", "01/01/202"])
def test_grouped_titles_require_a_year(token):
    with pytest.raises(InvalidFileContentError):
        parse_grouped_date_line(token, inferred_year=None)


def test_no_majority_vote_from_narrative():
    rows = ["12/12 PIX REF 03/03/2041", "Vencimento 01/01/2041", "Impressão 01/01/2041"]
    assert infer_default_statement_year(rows) is None
    assert infer_default_statement_year(["Resumo - dezembro/1998", *rows]) == 1998


def test_bind_across_pages_without_moving_source_or_merging_sections():
    pages = ["Período:\n31/12/1999 a 29/02/2000\n31/12 PIX 1,00", "01/01 PIX 1,00\n28/02 PIX 1,00\n"
             "29/02 PIX 1,00\nResumo - janeiro/2001\n01/01 PIX 1,00"]
    lines = pdf_parser._flatten_statement_lines(pages)
    bound = bind_statement_years(lines, "generic_statement_ptbr")
    assert [(t.page_number, t.line_number, t.statement_year) for t in bound if "PIX" in t.text] == [
        (1, 3, 1999), (2, 1, 2000), (2, 2, 2000), (2, 3, 2000), (2, 5, 2001)]


@pytest.mark.parametrize("period", ["01/01/2019 a 31/12/2021", "01/01/2019 a 28/02/2019"])
def test_ambiguous_or_impossible_day_rejected(period):
    lines = pdf_parser._flatten_statement_lines([f"Período: {period}\n01/03 PIX 1,00"])
    with pytest.raises(InvalidFileContentError):
        bind_statement_years(lines, "generic_statement_ptbr")


@pytest.mark.parametrize("citation", ["Emissão:\n09/2021", "PIX Referente a\nsetembro/2021"])
def test_month_in_body_cannot_open_a_new_statement(citation):
    page = SANTANDER.replace("02/09 PIX", citation + "\n02/09 PIX")
    parsed = pdf_parser._parse_pdf_transactions_from_page_texts([page])
    assert [(r.date, r.amount) for r in parsed.transactions] == [("2026-09-01", 50), ("2026-09-02", -20)]


@pytest.mark.parametrize("citation", [
    "Emissão:\n01/09/2034", "PIX referente a\n01/09/2034",
    "Emissão:\n23/04/2035", "23/04/2035 10:30:15", "PIX referente a\n10/09/2034",
    "01/09/2034 EMISSAO", "15/10/2030 Vencimento", "SALDO EM 31/12/2024 10,00",
])
def test_detached_date_cannot_become_a_header(citation):
    page = SANTANDER.replace("setembro/2026", "").replace("SALDO EM 31/08 100,00", citation)
    with pytest.raises(InvalidFileContentError):
        pdf_parser._parse_pdf_transactions_from_page_texts([page])


def test_invalid_monetary_row_cannot_disappear_from_a_declared_period():
    page = "Período: 01/2025\n00/00/0000 PIX RECEBIDO 10,00\n01/01 PIX RECEBIDO 25,00\n02/01 PIX ENVIADO -25,00"
    with pytest.raises(InvalidFileContentError):
        pdf_parser._parse_pdf_transactions_from_page_texts([page])


@pytest.mark.parametrize("year", [1996, 1999, 2000, 2004, 2019, 2020, 2096, 2099])
@pytest.mark.parametrize("reverse", [True, False])
def test_year_by_membership_is_independent_of_row_order(year, reverse):
    from calendar import isleap

    end = year + 1
    dates = [("31/12", year), ("01/01", end), ("28/02", end)]
    if isleap(end):
        dates.append(("29/02", end))
    if reverse:
        dates.reverse()
    text = [f"Período: 31/12/{year} a 01/03/{end}", *(f"{day} PIX 10,00" for day, _ in dates)]
    rows = bind_statement_years(pdf_parser._flatten_statement_lines(["\n".join(text)]), "generic_statement_ptbr")
    assert [row.statement_year for row in rows[1:]] == [expected for _, expected in dates]


def test_complete_posting_closes_a_section_before_the_next_declaration():
    page = "Período: 01/2025\n02/01/2025 PIX 10,00C\nPeríodo: 02/2025\n02/02 PIX 20,00C"
    lines = pdf_parser._flatten_statement_lines([page])
    assert bind_statement_years(lines, "sicoob_sisbr_extrato_conta_corrente_historico_movimentacao_v1")[-1].statement_year == 2025


def test_cycle_requires_consistent_reference_and_handles_december_without_january_purchase():
    from app.application.parsers.pdf.layout_specific.santander_credit_card import _parse_invoice_sections

    def purchases(title):
        lines = pdf_parser._flatten_statement_lines([title + "\nDespesas\n23/12\nSUPERMERCADO\n112,76"])
        return [r.transaction.date for r in _parse_invoice_sections(lines)]

    span = "Período: 01/11/2025 a 05/01/2026"
    assert purchases(span) == purchases("Data: 05/01/2026") == ["2025-12-23"]
    for title in ("Data: 99/99/2026", span + "\nData: 05/01/2027", "Vencimento: 05/01/2026"):
        with pytest.raises(InvalidFileContentError):
            purchases(title)


@pytest.mark.parametrize("stamp", [None, (7, 2010), (8, 2037)])
def test_day_only_and_cdb_never_get_a_period_from_pdf_metadata(stamp):
    from app.application.parsers.pdf.layout_specific.banco_do_brasil_cdb import BB_CDB_LAYOUT, BancoDoBrasilCdbLayoutParser
    from app.application.parsers.pdf.layout_specific.banrisul import BANRISUL_MONOSPACE_LAYOUT, BanrisulLayoutParser
    from app.application.parsers.pdf.layout_specific.contract import LayoutSpecificParseContext

    context = LayoutSpecificParseContext(reference_month_year=stamp)

    def read(parser, name, text):
        lines = bind_statement_years(pdf_parser._flatten_statement_lines([text]), name)
        result = parser.parse(layout_name=name, lines=lines, context=context)
        return [(r.transaction.date, r.transaction.amount, r.external_reference_id) for r in result.rows]

    mono = "MOVIMENTOS DA CONTA CORRENTE\n"
    lines = "03 REND CDB AUT 0000RC 0,62"
    cdb = "31/12 Aplicação - 0910058285917\nvalor capital 25,00\n02/01 Resgate - 0910058285917\nvalor líquido 26,00"
    with pytest.raises(InvalidFileContentError):
        read(BanrisulLayoutParser(), BANRISUL_MONOSPACE_LAYOUT, mono + lines)
    with pytest.raises(InvalidFileContentError):
        read(BancoDoBrasilCdbLayoutParser(), BB_CDB_LAYOUT, cdb)
    assert read(BanrisulLayoutParser(), BANRISUL_MONOSPACE_LAYOUT, mono + "MOVIMENTOS NOV/2021\n" + lines) == [
        ("2021-11-03", 0.62, "0000RC")]
    assert read(BancoDoBrasilCdbLayoutParser(), BB_CDB_LAYOUT, "Período: 31/12/2023 a 02/01/2024\n" + cdb) == [
        ("2023-12-31", -25, "0910058285917"), ("2024-01-02", 26, "0910058285917")]

@pytest.mark.parametrize("heading", [
    "(Período: 01/06/26 - 30/06/26)",
    "Cooperativa 9999 Conta 00000-0 Período: 01/06/2026 - 30/06/2026",
    "Cooperativa: 9999 / NOMEConta: 00000-0 / EMPRESAPeríodo: 01/06/2026 - 30/06/2026",
    "Cooperativa: Conta: Período:\nEmissão: 01/06/2035\n01/06/2026 - 30/06/2026",
])
def test_range_in_account_field_takes_precedence_over_issue_date(heading):
    lines = pdf_parser._flatten_statement_lines([heading + "\n15/06 PIX 100,00"])
    assert bind_statement_years(lines, "tabular_v1")[-1].statement_year == 2026
