"""Printed day, section and memo ownership are independent of pagination."""

import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf

HEADER = ("Nubank", "Agência 0001 Conta 00004567-8", "01 DE JUNHO DE 2025 a 30 DE JUNHO DE 2025 VALORES EM R$")
START = (*HEADER, "Movimentações", "12 JUN 2025 Total de entradas + 60,00", "Transferência recebida Alfa 20,00")
TAIL = ("Referência 000182", "Transferência recebida Beta 20,00", "Transferência recebida Beta 20,00",
        "Total de saídas - 40,00", "Aplicação RDB 40,00", "13 JUN 2025 Total de entradas + 1,00", "Pix recebido 1,00")
EXPECTED = [
    ("2025-06-12", 20, "Transferência recebida Alfa Referência 000182"),
    ("2025-06-12", 20, "Transferência recebida Beta"),
    ("2025-06-12", 20, "Transferência recebida Beta"),
    ("2025-06-12", -40, "Aplicação RDB"),
    ("2025-06-13", 1, "Pix recebido"),
]


@pytest.mark.parametrize("cut", range(7))
@pytest.mark.parametrize("header", [HEADER, ()], ids=["range", "bare"])
def test_every_break_preserves_each_occurrence(cut, header):
    raw = generate_native_text_pdf((START + TAIL[:cut], header + TAIL[cut:]))
    result = parse_pdf_transactions(raw)
    assert [(r.date, r.amount, r.description) for r in result.transactions] == EXPECTED
    rows = result.canonical_transactions
    assert [r.source_page for r in rows] == [1, *[1 if i < cut else 2 for i in (1, 2, 4, 6)]]
    if not cut:
        ref = (2, len(header) + 1)
        assert ref in rows[0].source_line_refs
        assert all(ref not in row.source_line_refs for row in rows[1:])
    assert not result.parse_metrics["financial_controls_validated"]


def test_repeated_day_does_not_separate_a_wrapped_memo():
    raw = generate_native_text_pdf((START, (*HEADER, "12 JUN 2025", *TAIL)))
    assert [(r.date, r.amount, r.description) for r in parse_pdf_transactions(raw).transactions] == EXPECTED


@pytest.mark.parametrize("heading", [("Nubank", "VALORES EM R$"), ("Página 2 de 2", *HEADER), HEADER])
def test_printed_day_balance_is_a_control_even_without_a_positioned_summary(heading):
    raw = generate_native_text_pdf((START, (*heading, *TAIL[:5], "Saldo do dia 20,00", *TAIL[5:], "Saldo do dia 21,00")))
    result = parse_pdf_transactions(raw)
    assert [(r.date, r.amount, r.description) for r in result.transactions] == EXPECTED
    assert [r.running_balance for r in result.canonical_transactions] == [None, None, None, 20, 21]
    assert not result.parse_metrics["financial_controls_validated"]


def test_footer_does_not_hide_another_group_or_absorb_a_numeric_day():
    raw = generate_native_text_pdf(((*START, *TAIL[:3], "Extrato gerado dia 19/06/2025",
                                     "13/06/2025", "Total de saídas - 40,00", "Aplicação RDB R$ - 40,00"),))
    result = parse_pdf_transactions(raw)
    assert [(r.date, r.amount, r.description) for r in result.transactions] == [
        *EXPECTED[:3], ("2025-06-13", -40, "Aplicação RDB"),
    ]


def test_counterparty_is_part_of_the_memo_and_does_not_replace_the_owner():
    details = ("Nubank Pagamentos S.A.", "Agência: 0001", "Conta: 001234-5")
    raw = generate_native_text_pdf((START, (*HEADER, *details, *TAIL[1:])))
    result = parse_pdf_transactions(raw)
    assert result.transactions[0].description == "Transferência recebida Alfa " + " ".join(details)
    assert [r.description for r in result.transactions[1:]] == [row[2] for row in EXPECTED[1:]]


@pytest.mark.parametrize("amount", ["R$ 1 015,00", "-1 015,00", "1.015,00"])
def test_spaced_thousands_remain_part_of_the_amount(amount):
    raw = generate_native_text_pdf(((*START, *TAIL[:3], "Total de saídas - 1.015,00", f"Compra no débito {amount}"),))
    result = parse_pdf_transactions(raw)
    assert (result.transactions[-1].description, result.transactions[-1].amount) == ("Compra no débito", -1015)


def test_split_year_has_its_own_day():
    raw = generate_native_text_pdf(((*START, *TAIL[:3]), (*HEADER, "13 JUN", "2025", *TAIL[3:5])))
    result = parse_pdf_transactions(raw)
    assert [(r.date, r.amount) for r in result.transactions] == [("2025-06-12", 20)] * 3 + [("2025-06-13", -40)]


@pytest.mark.parametrize("day", ["13 JUN2025", "13 JUN. 2025", "13 JUN 25"])
def test_next_day_cannot_become_a_memo(day):
    raw = generate_native_text_pdf(((*START, *TAIL[:3], "Agência: 0001 Conta: 001234-5"),
                                    ("VALORES EM R$", day, *TAIL[3:5])))
    result = parse_pdf_transactions(raw)
    assert result.transactions[2].description.endswith("Agência: 0001 Conta: 001234-5")
    assert result.transactions[-1].date == "2025-06-13"


def test_printed_reference_is_not_a_thousands_group():
    raw = generate_native_text_pdf(((*START, *TAIL[:3], "Total de saídas - 120,00", "Compra REF 123 120,00"),))
    last = parse_pdf_transactions(raw).transactions[-1]
    assert (last.description, last.amount) == ("Compra REF 123", -120)


@pytest.mark.parametrize("next_page", [
    (HEADER[0], "Agência 0001 Conta 00007890-2", HEADER[2]),
    (*HEADER[:2], HEADER[2].replace("JUNHO", "JULHO")),
    (*HEADER[:2], HEADER[2].replace("2025", "2026")),
    (*HEADER, "?? JUN 2025 Total de entradas + 40,00"),
    (*HEADER, "31 JUN 2025"),
    (*HEADER, "13 JUN 20??"),
    (*HEADER, "Total de saídas + 40,00"),
    (*HEADER, "Lançamentos futuros"),
    (*HEADER, "Transações canceladas"),
    (*HEADER, "Operações agendadas"),
    (*HEADER, "Titular: Empresa Leste"),
    (*HEADER, "Transferência recebida 8,00 28,00"),
    (*HEADER, "Transferência recebida -8,00"),
    (*HEADER, "Agência 1111 Conta 00000001-2"),
])
def test_ambiguous_continuation_cannot_publish_a_partial_statement(next_page):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf((START, next_page + TAIL[1:])))


def test_separate_period_requires_its_own_day_and_does_not_prove_continuity():
    first = START + TAIL
    second = tuple(t.replace("2025", "2026") for t in first)
    result = parse_pdf_transactions(generate_native_text_pdf((first, second)))
    assert [(r.date, r.amount, r.source_page) for r in result.canonical_transactions] == [
        (day.replace("2025", year), amount, page)
        for page, year in enumerate(("2025", "2026"), 1) for day, amount, _ in EXPECTED
    ]
    assert not result.parse_metrics["financial_controls_validated"]
    assert "statement_blocks_not_contiguous" in result.canonical_transactions[0].warnings


def test_new_period_cannot_silently_change_accounts():
    first = START + TAIL
    second = tuple(t.replace("2025", "2026").replace("4567", "9999") for t in first)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf((first, second)))


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
def test_daily_review_and_downloads(tmp_path, pro):
    from app.application.normalization.text import normalize_description_text
    from tests.test_review_balances import review

    raw = generate_native_text_pdf((START, HEADER + TAIL))
    with review(tmp_path, raw, pro) as (initial, save, export, reopen):
        first = initial["preview_transactions"][0]
        edit = {"row_id": first["transaction_id"], "date": first["date"], "credit": 20}
        for action in (None, "edit", "restore"):
            if action:
                save([{**edit, "description": "REVISADO" if action == "edit" else first["description"],
                       **({"action": "restore"} if action == "restore" else {})}])
            state = reopen()
            expected = [(day, amount, normalize_description_text(memo)) for day, amount, memo in EXPECTED]
            if action == "edit":
                expected[0] = ("2025-06-12", 20, "REVISADO")
            for rows in (state["preview_transactions"], state["report_transactions"], state["structured_result"]["transactions"]):
                assert [(r["date"], r["amount"], r["description"]) for r in rows] == expected
            ofx = export("ofx")
            assert [(day[:8], float(amount), normalize_description_text(memo))
                    for day, amount, memo in zip(ofx["DTPOSTED"], ofx["TRNAMT"], ofx["MEMO"], strict=True)] == [
                (day.replace("-", ""), amount, memo) for day, amount, memo in expected]
            assert len(set(ofx["FITID"])) == len(expected)
            assert ofx["BALAMT"] == []
            if not action:
                original = ofx["FITID"]
            else:
                assert ofx["FITID"][1:] == original[1:]
                assert (ofx["FITID"][0] == original[0]) == (action == "restore")
            assert [(r["date"], float(r["amount"]), r["description"]) for r in export("csv")] == expected
            assert [("-".join(reversed(r[0].split("-"))), (r[2] or 0) - (r[3] or 0), r[1])
                    for r in export("xlsx")["Conversao"][1:]] == expected


def test_unfinished_subtotal_keeps_legible_rows_under_review():
    result = parse_pdf_transactions(generate_native_text_pdf((START,)))
    assert [(r.date, r.amount) for r in result.transactions] == [("2025-06-12", 20)]
    assert "financial_validation_failed" in result.canonical_transactions[0].warnings
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert not result.parse_metrics["financial_controls_validated"]


def test_new_undated_movement_cannot_resume_a_completed_subtotal():
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(generate_native_text_pdf((START + TAIL[:3], HEADER + TAIL[1:])))
