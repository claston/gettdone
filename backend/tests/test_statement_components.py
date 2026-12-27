"""A printed daily group owns each posting, including legitimate repeats."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.positioned_cash_statements import positioned_pdf

HEAD = ("Conta Poupança", "Período FEVEREIRO/2024", "Data Lançamento Valor (R$) Saldo (R$)", "Saldo total 100,00")
DAY = "Lançamentos do dia 29/02"
FIRST = "29/02 Juros até 1/4/13 1,87"
BONUS = "Bônus especial 2,17"
END = "Saldo total 104,04"


def read(*rows):
    return parse_pdf_transactions(generate_native_text_pdf((HEAD + rows,)))


def test_signed_components_repetitions_and_independent_partials():
    result = read(DAY, FIRST, BONUS, BONUS, "Atualização monetária 0,79", "Saque -5,00",
                  "Aplicação efetivada -2,00", "Rendimento creditado 0,50",
                  "Saldo parcial A 60,00", "Saldo parcial B 40,50", "Saldo total 100,50")
    assert [(r.date, r.amount, r.description, r.source_line) for r in result.canonical_transactions] == [
        ("2024-02-29", amount, memo, i) for i, (amount, memo) in enumerate([
            (1.87, "Juros até 1/4/13"), (2.17, "Bônus especial"), (2.17, "Bônus especial"),
            (.79, "Atualização monetária"), (-5, "Saque"), (-2, "Aplicação efetivada"),
            (.50, "Rendimento creditado")], 6)]


@pytest.mark.parametrize("rows", [
    (FIRST, BONUS, END),
    (DAY, FIRST, "Informações complementares", BONUS, END),
    (DAY, FIRST, "Conta Poupança 1234", BONUS, END),
    (DAY, FIRST, "Período MARÇO/2024", BONUS, END),
    (DAY, FIRST, "Saldo total 101,87", BONUS, END),
    (DAY, FIRST, BONUS),
    ("Lançamentos do dia 28/02", FIRST, BONUS, END),
    (DAY, FIRST, BONUS, "Saldo parcial A 60,00", "Saldo parcial B 44,03", END),
    (DAY, FIRST, BONUS, "Saldo total 104,03", "Lançamentos do dia 28/02", "28/02 Pix recebido 3,04",
     "Saldo total 107,08"),
    (DAY, FIRST, "29/02 " + BONUS, "Saldo total 104,03"),
    (DAY, FIRST, "Saque +2,17", END),
    (DAY, FIRST, BONUS, "22/02 Saldo total 104,04"),
    (DAY, FIRST, "Bônus 0,00 121,00", BONUS, END),
    ("Lançamentos futuros", HEAD[2], HEAD[3], DAY, FIRST, BONUS, END),
    (DAY, FIRST, BONUS, END, "Posição patrimonial", "29/02 Juros 1,00", "Saldo total 105,04"),
    (DAY, FIRST, "Rendimento projetado 2,17", "Saque -2,17", "Saldo total 101,87"),
    (DAY, FIRST, BONUS, "Saldo inicial 104,04"),
    (DAY, FIRST, BONUS, END, HEAD[2], DAY, FIRST, BONUS, "Saldo total 108,08"),
    (DAY, FIRST, BONUS, END, HEAD[2], "Saldo total 198,04", "Lançamentos do dia 28/02",
     "28/02 Pix recebido 3,04", "Saldo total 201,08"),
])
def test_no_invented_or_unverified_postings(rows):
    with pytest.raises(PdfFinancialValidationError):
        read(*rows)


def test_savings_dated_simulation_and_positions_are_not_cash():
    result = read(FIRST, "29/02 Simulação de bônus 2,17", "29/02 Posição patrimonial 120,00",
                  "Saldo total 101,87")
    assert [(r.date, r.amount) for r in result.transactions] == [("2024-02-29", 1.87)]


def test_information_closes_inheritance_but_preserves_posted_interest():
    result = read(DAY, FIRST, "Simulação de bônus 2,17", "Saldo total 101,87")
    assert [r.amount for r in result.transactions] == [1.87]
    with pytest.raises(PdfFinancialValidationError):
        read(DAY, FIRST, "Simulação de bônus 2,17", BONUS, END)


def test_zero_component_with_checked_position_is_not_a_posting():
    result = read(DAY, FIRST, "Bônus 0,00 101,87", BONUS, END)
    assert [(r.amount, r.source_line) for r in result.canonical_transactions] == [(1.87, 6), (2.17, 8)]


@pytest.mark.parametrize("other", ["Conta de Poupança 4567", "Agência 4321 Conta Poupança 1234"])
def test_account_and_branch_are_verified_before_inheriting_a_day(other):
    page = ("Agência 1234 Conta Poupança 1234", *HEAD, DAY, FIRST, BONUS, END,
            other, *HEAD[2:], DAY, FIRST, BONUS, END)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf((page,)))


def test_page_break_cannot_transport_day_or_component():
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf(((*HEAD, DAY, FIRST), (BONUS, END))))


def test_no_component_keeps_ordinary_dated_reader():
    assert [r.amount for r in read(FIRST).transactions] == [1.87]
    assert [r.amount for r in read(FIRST, "29/02 TED RECEBIDA 2,17", END).transactions] == [1.87, 2.17]


def test_structured_references_stay_with_equal_values():
    cells = [(20, 775, HEAD[0]), (20, 750, HEAD[1]), (20, 730, "Data"), (94, 730, "Lançamento"),
             (280, 730, "Documento"), (375, 730, "Valor"), (495, 730, "Saldo"), (94, 710, "SALDO TOTAL"),
             (495, 710, "100,00"), (20, 690, DAY), (20, 667, "29/02"), (94, 667, "Juros aplicados"),
             (280, 667, "0071"), (375, 667, "2,17"), (94, 645, "Bônus especial"), (280, 645, "0072"),
             (375, 645, "2,17"), (94, 622, "SALDO TOTAL"), (495, 622, "104,34")]
    result = parse_pdf_transactions(positioned_pdf([cells], shuffled=True))
    assert [(r.description, r.amount, r.external_reference_id) for r in result.canonical_transactions] == [
        ("Juros aplicados", 2.17, "0071"), ("Bônus especial", 2.17, "0072")]


def test_checking_component_in_single_value_grid():
    result = parse_pdf_transactions(generate_native_text_pdf(((
        "Extrato de conta corrente", "Data Histórico Valor", "08/02/2025 Juros aplicados 1,87",
        BONUS, "09/02/2025 Pix recebido 3,04"),)))
    assert [(r.date, r.amount) for r in result.transactions] == [
        ("2025-02-08", 1.87), ("2025-02-08", 2.17), ("2025-02-09", 3.04)]


@pytest.mark.parametrize("shuffled", [True, False])
def test_checking_requires_value_in_printed_column(shuffled):
    cells = [(20, 775, "Extrato de conta corrente"), (20, 730, "Data"), (94, 730, "Histórico"),
             (375, 730, "Valor"), (20, 667, "08/02/2025"), (94, 667, "Juros aplicados"), (375, 667, "1,87"),
             (94, 645, "Bônus especial"), (20, 622, "09/02/2025"), (94, 622, "Pix recebido"), (375, 622, "3,04")]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf([[*cells, (220, 645, "2,17")]], shuffled=shuffled))
    result = parse_pdf_transactions(positioned_pdf([[*cells, (375, 645, "2,17")]], shuffled=shuffled))
    assert [r.amount for r in result.transactions] == [1.87, 2.17, 3.04]


@pytest.mark.parametrize("estimate", ["Rendimento estimado", "Correção monetária estimada", "Bônus especial estimado"])
def test_estimated_yield_is_not_a_checking_posting(estimate):
    page = ("Extrato de conta corrente", "Data Histórico Valor", "08/02/2025 Juros aplicados 1,87",
            estimate + " 2,17", "09/02/2025 Pix recebido 3,04", "10/02/2025 Pagamento de boleto -4,10", "Página 1 de 1")
    result = parse_pdf_transactions(generate_native_text_pdf((page,)))
    assert [r.amount for r in result.transactions] == [1.87, 3.04, -4.10]


def test_separately_dated_payment_is_preserved_and_checked():
    result = read(DAY, FIRST, "29/02 Pagamento de boleto -1,00", "Saldo total 100,87")
    assert [r.amount for r in result.transactions] == [1.87, -1]
    with pytest.raises(PdfFinancialValidationError):
        read(FIRST, "29/02 " + BONUS, "Saldo total 104,03")


@pytest.mark.parametrize("prefix, component", [
    ("07/02/2025 Pix recebido 4,01", BONUS), ("Simulação", BONUS),
    ("Lançamentos futuros", BONUS), ("", "Juros de mora 2,17"),
    ("", "Juros debitados 2,17"), ("", "Juros cobrados 2,17"),
    ("", "Juros a debitar 2,17"), ("", "Rendimentos a creditar 2,17"),
])
def test_unbounded_checking_group_is_held(prefix, component):
    page = ("Extrato de conta corrente", prefix, "Data Histórico Valor", "08/02/2025 Juros aplicados 1,87",
            component, "09/02/2025 Pix recebido 3,04")
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf((page,)))


@pytest.mark.parametrize("shuffled", [False, True])
@pytest.mark.parametrize("column", [375, 495])
def test_moving_amount_to_balance_does_not_create_a_posting(column, shuffled):
    cells = [(20, 775, HEAD[0]), (20, 750, HEAD[1]), (20, 730, "Data"), (94, 730, "Lançamento"),
             (375, 730, "Valor (R$)"), (495, 730, "Saldo (R$)"), (94, 710, "SALDO TOTAL"), (495, 710, "100,00"),
             (20, 690, DAY), (20, 667, "29/02"), (94, 667, "Juros até 1/4/13"), (375, 667, "1,87"),
             (94, 645, "Bônus especial"), (column, 645, "2,17"), (94, 622, "SALDO TOTAL"), (495, 622, "104,04")]
    raw = positioned_pdf([cells], shuffled=shuffled)
    if column == 495:
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(raw)
    else:
        result = parse_pdf_transactions(raw)
        assert [(r.date, r.amount, r.source_line) for r in result.canonical_transactions] == [
            ("2024-02-29", 1.87, 6), ("2024-02-29", 2.17, 7)]


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_repeated_components_survive_review_and_regeneration(tmp_path, pro):
    from tests.test_review_balances import review

    raw = generate_native_text_pdf(((*HEAD, DAY, FIRST, BONUS, BONUS, "Saldo total 106,21"),))
    with review(tmp_path, raw, pro) as (_, save, export, reopen):
        def check(expected):
            assert [r["amount"] for r in reopen()["report_transactions"]] == expected
            assert [float(r["amount"]) for r in export("csv")] == expected
            assert [r[2] for r in export("xlsx")["Conversao"][1:]] == expected
            ofx = export("ofx")
            assert [float(n) for n in ofx["TRNAMT"]] == expected
            assert len(set(ofx["FITID"])) == 3
            assert not ofx["BALAMT"]
            return ofx["FITID"]

        first = check([1.87, 2.17, 2.17])
        row = reopen()["preview_transactions"][1]
        edit = {"row_id": row["transaction_id"], "description": row["description"], "date": row["date"]}
        save([{**edit, "credit": 3.17}])
        edited = check([1.87, 3.17, 2.17])
        # The surviving repeat becomes the first member of its original class.
        assert edited[0] == first[0] and edited[1] not in first and edited[2] == first[1]
        save([{**edit, "credit": 2.17, "action": "restore"}])
        assert check([1.87, 2.17, 2.17]) == first


@pytest.mark.real_http
def test_compensating_errors_block_delivery_in_both_products(tmp_path):
    from tests.ocr_conversion_http_helpers import public_client, worker_case

    raw = generate_native_text_pdf(((*HEAD, DAY, FIRST, BONUS, "Saldo total 104,03",
                                     "Lançamentos do dia 28/02", "28/02 Pix recebido 3,04", "Saldo total 107,08"),))
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-group"},
                               files={"file": ("statement.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and "analysis_id" not in response.json()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))
