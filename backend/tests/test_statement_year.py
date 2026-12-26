"""Civil dates belong to the movement and its own statement period."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import _parse_pdf_transactions_from_page_texts, parse_pdf_transactions
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf

HEADER = ("Conta Poupança", "Período FEVEREIRO/2024", "Data Lançamento Valor (R$) Saldo (R$)")
RANGE = "Período de 20/12/2023 a 10/01/2024"


def read(*pages):
    return parse_pdf_transactions(generate_native_text_pdf(pages))


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("repeat", [False, True])
def test_short_dates_in_local_range(reverse, repeat):
    rows = [("31/12 Compra -1,87", "2023-12-31"), ("02/01 Pix recebido 2,17", "2024-01-02")]
    if reverse:
        rows.reverse()
    first = ("Extrato de conta corrente", RANGE, rows[0][0])
    second = (*((RANGE,) if repeat else ()), rows[1][0])
    result = read(first, second)
    assert [t.date for t in result.transactions] == [r[1] for r in rows]
    assert [t.amount for t in result.transactions] == ([2.17, -1.87] if reverse else [-1.87, 2.17])


@pytest.mark.parametrize("lines", [
    ("08/02 Pix recebido 2,00",),
    ("Data Descrição Valor", "08/02 Pix recebido 2,00"),
    ("Banco do Brasil", "08/02 Pix recebido 2,00"),
    ("08/02 Pix recebido", "2,00"),
    ("08/02/202 Pix recebido 2,00",),
])
def test_unscoped_fragments_cannot_be_published(lines):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline

    raw = generate_native_text_pdf((lines,))
    with pytest.raises(PdfFinancialValidationError):
        build_default_conversion_pipeline().run(filename="fragment.pdf", raw_bytes=raw, analysis_id="fragment")


@pytest.mark.parametrize("title", ["Conta Poupança", "Conta corrente"])
def test_new_account_cannot_inherit_anonymous_period(title):
    with pytest.raises(PdfFinancialValidationError):
        read((title, *HEADER[1:], "08/02 Pix recebido 2,00"), (title + " 2222", "09/02 Tarifa -1,00"))


def test_repeated_account_and_page_numbers_preserve_year():
    result = read(("Conta corrente 2222", "Período: 02/2024", "08/02 Pix recebido 2,00", "1/2"),
                  ("Conta corrente 2222", "09/02 Tarifa -1,00", "2/2"))
    assert [r.date for r in result.transactions] == ["2024-02-08", "2024-02-09"]


def test_period_precedes_date_filter_and_survives_page_continuation():
    result = read((*HEADER, "28/02 Juros até 1/4/13 1,87"), (HEADER[-1], "29/02 Juros aplicados 2,17"))
    assert [(t.date, t.description, t.amount) for t in result.transactions] == [
        ("2024-02-28", "Juros até 1/4/13", 1.87), ("2024-02-29", "Juros aplicados", 2.17)]
    assert [(t.source_page, t.source_line) for t in result.canonical_transactions] == [(1, 4), (2, 2)]


def test_explicit_dates_survive_print_year_and_descending_order():
    result = read(("Extrato de conta corrente", "Emissão 02/01/2026",
                   "21/12/25 Pix recebido 3,00", "05/01 /2025 Pix recebido 4,00"))
    assert [r.date for r in result.transactions] == ["2025-12-21", "2025-01-05"]


def test_distinct_periods_on_one_page_preserve_occurrences():
    result = read((*HEADER, "03/02 Pix recebido 2,00", "Período: 02/2025", HEADER[-1],
                   "03/02 Pix recebido 2,00", "03/02 Pix recebido 2,00"))
    assert [r.date for r in result.transactions] == ["2024-02-03", "2025-02-03", "2025-02-03"]


@pytest.mark.parametrize("lines", [
    ("Emissão 01/03/2024", "08/02 Juros até 1/4/13 1,87"),
    ("08/02 Juros aplicados 1,87",),
    ("Período: 01/01/2023 a 31/12/2024", "08/02 Juros aplicados 1,87"),
    ("Período: 02/2025", "08/02 Pix recebido 1,00", "29/02 Juros até 1/4/24 1,87"),
    ("Período: 02/2025", "08/02 /2024 Juros aplicados 1,87"),
    ("Período FEVEREIRO/2025", "Período FEVEREIRO/2024", "08/02 Juros aplicados 1,87"),
    ("Período: 02/2025", "08/03 Juros aplicados 1,87"),
    ("Período: 02/2025", "08/02 Juros aplicados 1,87", "Período: 03/20XX", "08/03 Pix recebido 2,00"),
])
def test_ambiguous_or_partial_statement_is_held(lines):
    with pytest.raises(PdfFinancialValidationError):
        read((HEADER[0], *lines))


@pytest.mark.parametrize("day", ["08/02", "08/02/2024"])
def test_savings_without_independent_component_date_cannot_be_released(day):
    with pytest.raises(PdfFinancialValidationError):
        read((*HEADER, "SALDO TOTAL 100,00", f"{day} Juros até 1/4/13 1,87",
              "Bônus especial 2,17", "SALDO TOTAL 104,04"))


@pytest.mark.parametrize("prefix", ["02/01 08:30", "02/01, 08:30", "02/01/2024, 08:30"])
def test_time_on_posting_is_not_a_print_timestamp(prefix):
    result = read(("Extrato de conta corrente", "Período: 20/12/2023 até 10/01/2024",
                   "31/12 Compra -1,87", f"{prefix} Pix recebido 2,17"))
    assert [(t.date, t.amount) for t in result.transactions] == [("2023-12-31", -1.87), ("2024-01-02", 2.17)]


@pytest.mark.parametrize("rows", [
    ("08/02 Pix recebido", "2,00", "09/02 Tarifa", "-1,00"),
    ("08/02 Pix recebido 2,00", "09/02 Tarifa -1,00", "Total de créditos 2,00", "Total de débitos 1,00"),
    ("08/02", "Pix recebido 2,00", "09/02", "Tarifa -1,00"),
])
def test_savings_preserves_assigned_amounts_and_controls(rows):
    result = read((*HEADER, *rows))
    assert [(r.date, r.amount) for r in result.transactions] == [("2024-02-08", 2), ("2024-02-09", -1)]


@pytest.mark.parametrize("title", ["Extrato Poupança - FEVEREIRO/2025", "Conta Poupança FEVEREIRO/2025"])
def test_new_title_replaces_prior_month(title):
    result = read((*HEADER, "08/02 Pix recebido 2,00"), (title, "09/02 Tarifa -1,00"))
    assert [t.date for t in result.transactions] == ["2024-02-08", "2025-02-09"]


@pytest.mark.parametrize("heading", ["Agência 0010 Conta 90001-1", "Data Histórico Valor Saldo", "Banco do Brasil"])
def test_range_survives_inferred_profile(heading):
    result = read(("Extrato de conta corrente", heading, RANGE, "31/12 Compra -1,87", "02/01 Pix recebido 2,17"))
    assert [t.date for t in result.transactions] == ["2023-12-31", "2024-01-02"]


@pytest.mark.parametrize("row", ["08/02 Juros 1,87 Bônus 2,17", "08/02 Juros 1,87 09/02 Bônus 2,17",
                                 "08/02/2024 Juros 1,87 09/02/2024 Bônus 2,17", "08/02/202 Pix recebido 2,00"])
def test_no_partial_or_truncated_date(row):
    with pytest.raises(PdfFinancialValidationError):
        read((*HEADER, row))


def test_statement_context_is_bound_before_specialized_reader():
    result = read(("Banco Santander Brasil S.A.", "Extrato", RANGE, "Agência 1234 Conta Corrente 123456-7",
                   "Movimentação", "Data Descrição Nº Documento Valor R$ Saldo R$",
                   "31/12 Resgate automático 60,00 1.120,00", "02/01 Aplicação automática 60,00- 1.060,00",
                   "Saldo em 02/01 1.060,00"))
    assert result.parse_metrics["selected_parser"] == "layout_specific_santander_statement"
    assert [t.date for t in result.transactions] == ["2023-12-31", "2024-01-02"]


def test_savings_title_precedes_historical_note():
    result = read(("Itaú extrato de poupança jan 2025", "Minha conta Minha agência",
                   "data descrição agência/origem rentabilidade % entradas R$ saídas R$ saldo R$",
                   "02/01 Juros 0,5000 0,68 0,00", "Regra até 1/4/13"))
    assert [(r.date, r.amount) for r in result.transactions] == [("2025-01-02", .68)]


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_year_in_downloaded_files(tmp_path, pro):
    from tests.test_review_balances import review

    raw = generate_native_text_pdf(((*HEADER, "Emissão 20/03/2025", "29/02 Pix recebido 2,00",
                                     "29/02 Pix recebido 2,00", "29/02 Tarifa -1,00"),))
    with review(tmp_path, raw, pro) as (_, save, export, reopen):
        expected = [("2024-02-29", 2), ("2024-02-29", 2), ("2024-02-29", -1)]
        stored = reopen()["report_transactions"]
        assert [(r["date"], r["amount"]) for r in stored] == expected
        assert [(r["date"], float(r["amount"])) for r in export("csv")] == expected
        assert [("-".join(reversed(r[0].split("-"))), (r[2] or 0) - (r[3] or 0))
                for r in export("xlsx")["Conversao"][1:]] == expected
        ofx = export("ofx")
        assert [d[:8] for d in ofx["DTPOSTED"]] == ["20240229"] * 3
        assert [float(s) for s in ofx["TRNAMT"]] == [2, 2, -1]
        assert len(set(ofx["FITID"])) == 3
        row = stored[1]
        edit = {"row_id": row["transaction_id"], "description": row["description"], "credit": 2}
        save([{**edit, "date": "2024-02-28"}])
        ids = export("ofx")["FITID"]
        assert [a != b for a, b in zip(ids, ofx["FITID"], strict=True)] == [False, True, False]
        save([{**edit, "action": "restore", "date": row["date"]}])
        assert export("ofx") == ofx


@pytest.mark.real_http
@pytest.mark.parametrize("rows", [
    ("29/02 Pix recebido 2,00", "01/03 Tarifa -1,00"),
    ("08/02 Juros 1,87", "Bônus especial 2,17", "SALDO TOTAL 104,04"),
])
def test_temporal_hold_prevents_partial_delivery(tmp_path, rows):
    from tests.ocr_conversion_http_helpers import public_client, worker_case

    raw = generate_native_text_pdf(((*HEADER, *rows),))
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-period"},
                               files={"file": ("statement.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and "analysis_id" not in response.json()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))


def test_grouped_date_uses_period_without_modifying_source_text():
    text = "\n".join((*HEADER, "29/02", "Pix recebido 3,00", "Tarifa -1,00"))
    result = _parse_pdf_transactions_from_page_texts([text])
    assert [t.date for t in result.transactions] == ["2024-02-29"] * 2
    assert result.source_page_texts == (text,)
