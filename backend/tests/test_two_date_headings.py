"""A wrapped header must still establish the role of each date."""
import pytest

from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.period_signed_tables import parse_two_date_statement


def block(header, dates="04/03 05/03"):
    return ("Março 2032 (01/03/2032 - 31/03/2032) Entradas: R$ 0,00 Saídas: R$ 7,50\n"
            f"{header}\n{dates} Pagamento Mercado -R$ 7,50\nSaldo do dia 05/03 R$ 24,70")


@pytest.mark.parametrize("header,dates", [
    ("Data Data\nLançamento Contábil Tipo Descrição Valor", "04/03 05/03"),
    ("Data Data\nContábil Lançamento Tipo Descrição Valor", "05/03 04/03"),
    ("Data lançamento Data contábil Tipo Descrição Valor", "04/03 05/03"),
])
def test_posting_date_survives_a_wrapped_heading(header, dates):
    result = parse_two_date_statement([block(header, dates)])
    assert [(r.transaction.date, r.transaction.amount) for r in result.rows] == [("2032-03-04", -7.5)]


@pytest.mark.parametrize("header", [
    "Data Data", "Data Data\nLançamento Contábil Tipo Valor", "Data Data\nContábil Contábil Tipo Descrição Valor",
    "Data Data\nConta: 88888-9\nLançamento Contábil Tipo Descrição Valor",
])
def test_incomplete_or_interrupted_header_is_not_an_authority(header):
    with pytest.raises(InvalidFileContentError):
        parse_two_date_statement([block(header)])


@pytest.mark.parametrize("separator", [" ", " • "])
def test_short_branch_and_explicit_period_are_scoped_to_the_verified_table(separator):
    from app.application.parsers.pdf.ofx_evidence import statement_headers
    from app.application.parsers.service import ParsedDocument

    page = f"C6 BANK\nAgência: 7{separator}Conta: 00003355\n" + block("Data Data\nLançamento Contábil Tipo Descrição Valor")
    statement = parse_two_date_statement([page])
    parsed = ParsedDocument(file_type="pdf", transactions=[], extracted_text=page,
                            layout_inference_name=statement.layout)
    facts = statement_headers(parsed)["statement-1"]
    assert (facts["bank_branch"], facts["account_number"]) == ("7", "00003355")
    assert statement.document_period == ("2032-03-01", "2032-03-31")


def test_bullet_within_digits_is_not_a_field_separator():
    from app.application.parsers.pdf.period_signed_tables import labelled_account

    assert labelled_account(["Agência: 7 • Conta: 0000•3355"]) is None
    assert labelled_account(["Agência: 7•7 Conta: 00003355"]) is None
