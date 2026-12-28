"""Synthetic daily cash statements through the selected reader and downloads."""

from dataclasses import replace

import pytest

from app.application.errors import InvalidFileContentError
from app.application.normalization.text import normalize_description_text
from app.application.pdf_parser import parse_pdf_transactions
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.h3_finance.cases import Scenario, build
from tests.h3_finance.oracle import Fact, signature
from tests.test_passive_conversion import cents
from tests.test_review_balances import change, review

BOOK = build(Scenario("pagination", "pdf", variant=4))
FIRST, SECOND = BOOK.rows


def parse(*pages):
    return parse_pdf_transactions(generate_native_text_pdf(pages))


def facts(rows):
    return [Fact(r.date, cents(r.amount), r.description, r.external_reference_id or "") for r in rows]


@pytest.mark.parametrize("header", [(), FIRST[:3], FIRST[:7], ("Página 2 de 2",), (FIRST[7],)])
def test_compatible_headers_and_repeated_day(header):
    result = parse(FIRST, header + SECOND)
    assert result.parse_metrics["selected_parser"] == "grouped"
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert tuple(row.source_page for row in result.canonical_transactions) == BOOK.pages
    assert not result.parse_metrics.get("balance_bounds_unavailable")


@pytest.mark.parametrize("boundary", [
    "Lançamentos futuros", "Operações canceladas", "Posição de investimentos",
    "Titular: Empresa Sul", "Saldo do dia R$ 116,37",
])
def test_foreign_prefix_cannot_inherit_the_day(boundary):
    result = parse(FIRST, (boundary, "Compra indevida - R$ 9,00", *SECOND[-2:]))
    assert [(r.date, r.amount) for r in result.transactions] == [
        ("2025-04-08", 21.37), ("2025-04-08", -5), ("2025-04-07", 20)]
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert result.parse_metrics["statement_validation_failed"]


@pytest.mark.parametrize("boundary", ["Agência 3456 Conta 654321-0", "31 de abril de 2025", "Período 01/05/2025 a 31/05/2025"])
def test_incompatible_owner_or_impossible_day(boundary):
    with pytest.raises(InvalidFileContentError):
        parse(FIRST, (boundary, *SECOND))


@pytest.mark.parametrize("section", [(), ("Saldo do dia R$ 131,37", "Agendamentos")])
def test_resumption_never_reopens_the_cursor_for_pending_cash(section):
    result = parse(FIRST, (*SECOND[:-2], *section, "Pix agendado - R$ 5,00", *SECOND[-2:]))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert not result.parse_metrics.get("balance_bounds_unavailable")


def test_repeated_day_before_detail_keeps_the_original_owner():
    result = parse(FIRST[:9], (FIRST[7], *FIRST[9:], *SECOND))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert [page for page, _ in result.canonical_transactions[0].source_line_refs] == [1, 2]


@pytest.mark.parametrize("cut", [1, 2])
def test_continuation_is_not_an_institutional_header(cut, tmp_path):
    from tests.test_ofx_identity import ids
    from tests.test_statement_review_parity import convert

    pages = build(Scenario("pagination", "pdf", variant=cut)).rows
    def ofx(name, source):
        _, path = convert(tmp_path / name, generate_native_text_pdf(source))
        return path.read_text(encoding="cp1252")

    delivered = ofx("split", pages)
    assert "<BANKID>000" in delivered
    assert ids(delivered) == ids(ofx("whole", (pages[0] + pages[1],)))
    titled = (("Banco Santander", *pages[0]), pages[1])
    assert "<BANKID>033" in ofx("titled", titled)


@pytest.mark.parametrize("line", ["Disponível para saque + R$ 5,00", "Pix agendado - R$ 5,00", "Total + R$ 9,00",
                                  "Pix não realizado - R$ 5,00", "Pagamento rejeitado - R$ 5,00",
                                  "Crédito pré-aprovado + R$ 5,00", "Pagamento recusado - R$ 5,00"])
def test_signed_non_posting_cannot_resume_a_day(line):
    result = parse(FIRST + SECOND[:-2], (line, *SECOND[-2:]))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)


def test_counterparty_is_not_a_status():
    result = parse(FIRST, ("Pix enviado Loja Futuro - R$ 5,00", *SECOND[1:]))
    assert normalize_description_text(result.transactions[2].description) == "PIX ENVIADO LOJA FUTURO"
    assert not result.parse_metrics.get("balance_bounds_unavailable")


@pytest.mark.parametrize("status", [
    "Pix não efetuado", "Pagamento a vencer", "Pix em análise", "Pix aguardando autorização",
    "Pix com falha", "Pix a efetivar",
    "Pix enviado cancelado", "Pix não compensado", "Pix para agendamento",
])
def test_ineligible_prefix_is_excluded_even_without_printed_totals(status):
    first = FIRST[:3] + FIRST[7:] + SECOND[:-2]
    result = parse(first, (f"{status} - R$ 9,00", *SECOND[-2:]))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)


def test_offsetting_unexecuted_rows_do_not_count_as_postings():
    result = parse(FIRST + SECOND[:-2], ("Pix não efetuado - R$ 9,00", "Pix em análise + R$ 9,00", *SECOND[-2:]))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert not result.parse_metrics.get("balance_bounds_unavailable")


@pytest.mark.parametrize("status", ["Status: cancelado", "Não realizado", "Em análise"])
def test_status_below_the_amount_also_belongs_to_the_resumed_row(status):
    result = parse(FIRST + SECOND[:-2], ("Pix enviado - R$ 9,00", status, *SECOND[-2:]))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)


def test_repeated_heading_with_position_resumes_only_posted_cash():
    result = parse(FIRST, (FIRST[7], "Saldo do dia R$ 131,37", "Pix agendado - R$ 9,00",
                           "Pix cancelado + R$ 9,00", *SECOND))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert not result.parse_metrics.get("balance_bounds_unavailable")


@pytest.mark.parametrize("split", [True, False])
def test_counterparty_before_standalone_amount_is_not_a_detail_of_the_preceding_row(split):
    first = (*FIRST[:9], "Favorecido Loja", "- R$ 5,00")
    result = parse(first, SECOND) if split else parse(first + SECOND)
    assert [(r.amount, r.description) for r in result.transactions[:2]] == [
        (21.37, "Crédito loja"), (-5, "Favorecido Loja")]
    assert len(result.transactions) == len(BOOK.expected)
    assert not result.parse_metrics.get("balance_bounds_unavailable")


def test_summary_is_not_required_to_recover_a_signed_row():
    result = parse(FIRST[:3] + FIRST[7:], SECOND)
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert not result.parse_metrics.get("financial_controls_validated")


@pytest.mark.parametrize("cut", [0, 9, 10])
def test_recipient_of_next_payment_is_not_a_reference_to_the_credit(cut):
    tail = ("Favorecido: Loja para pagamento via Pix", "Pix enviado - R$ 5,00") + SECOND
    body = FIRST[:9] + tail
    result = parse(body[:cut], body[cut:]) if cut else parse(body)
    assert [r.description for r in result.transactions[:2]] == [
        "Crédito loja", "Favorecido: Loja para pagamento via Pix Pix enviado"]
    assert signature(facts(result.canonical_transactions[2:])) == signature(BOOK.expected[2:])
    if cut:
        assert [page for page, _ in result.canonical_transactions[1].source_line_refs] == [1 if cut == 10 else 2, 2]


@pytest.mark.parametrize("description", ["Pix enviado Loja Programada", "Pix agendado efetivado"])
def test_confirmed_payment_survives_pagination(description):
    tail = (description + " - R$ 5,00", *SECOND[1:])
    expected = list(BOOK.expected)
    expected[2] = replace(expected[2], memo=description)
    for result in (parse(FIRST + tail), parse(FIRST, tail)):
        assert signature(facts(result.canonical_transactions)) == signature(expected)


def test_payment_counterparty_cannot_override_the_issuer():
    from app.application.bank_identity import resolve_statement_issuer

    assert resolve_statement_issuer("Pix enviado - R$ 5,00\nBanco Santander") is None


@pytest.mark.parametrize("closing_at_end", [False, True])
def test_directional_footer_with_opening_at_top(closing_at_end):
    header = FIRST[:4] if closing_at_end else FIRST[:4] + FIRST[6:7]
    footer = FIRST[4:7] if closing_at_end else ("Total de entradas + R$ 48,37", "Total de saídas - R$ 17,00")
    result = parse(header + FIRST[7:] + SECOND[:1] + SECOND[3:] + footer)
    remaining = BOOK.expected[:3] + BOOK.expected[5:]
    assert signature(facts(result.canonical_transactions)) == signature(remaining)
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert result.parse_metrics["statement_validation_failed"]


def test_position_on_day_without_postings_must_reconcile():
    result = parse(FIRST + SECOND + ("06 de abril de 2025", "Saldo do dia R$ 110,00"))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert result.parse_metrics["statement_validation_failed"]


def test_new_period_owns_its_dates_without_asserting_continuity():
    later = tuple(t.replace("2025", "2026") for t in FIRST + SECOND)
    result = parse(FIRST, SECOND, later)
    expected = (*BOOK.expected, *(replace(m, day=m.day.replace("2025", "2026")) for m in BOOK.expected))
    assert signature(facts(result.canonical_transactions)) == signature(expected)
    assert tuple(r.source_page for r in result.canonical_transactions) == BOOK.pages + (3,) * len(BOOK.expected)
    assert result.parse_metrics["statement_blocks_count"] == 2
    assert result.parse_metrics["balance_bounds_unavailable"]


@pytest.mark.parametrize("repeat", [True, False])
def test_offsetting_discrepancies_at_end_of_statement(repeat):
    footer = tuple(t.replace("48,37", "49,37").replace("17,00", "18,00") for t in FIRST[3:7])
    result = parse(FIRST if repeat else FIRST[:3] + FIRST[7:], SECOND + footer)
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert result.parse_metrics["statement_validation_failed"]


def test_available_header_is_not_a_posting():
    result = parse(FIRST + SECOND[:-2], ("Total Disponível (R$)", "-9.999,99", *SECOND[-2:]))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert not result.parse_metrics.get("balance_bounds_unavailable")


@pytest.mark.parametrize("inline", [False, True])
def test_daily_position_with_the_heading_does_not_close_a_new_day(inline):
    position = "Saldo do dia R$ 131,37"
    title = (FIRST[7] + " " + position,) if inline else (FIRST[7], position)
    result = parse((*FIRST[:7], *title, *FIRST[8:]), SECOND)
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert not result.parse_metrics.get("balance_bounds_unavailable")


@pytest.mark.parametrize("value", ["131,37", "131,38"])
def test_daily_position_is_checked_in_accounting_order(value):
    result = parse(FIRST, (*SECOND[:-2], f"Saldo do dia R$ {value}", *SECOND[-2:], "Saldo do dia R$ 120,00"))
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert bool(result.parse_metrics.get("balance_bounds_unavailable")) == (value != "131,37")


@pytest.mark.parametrize("adjustment", [("48,37", "48,36"), ("17,00", "17,01"), ("131,37", "131,36")])
def test_a_cent_against_each_printed_control(adjustment):
    result = parse(tuple(t.replace(*adjustment) for t in FIRST), SECOND)
    assert signature(facts(result.canonical_transactions)) == signature(BOOK.expected)
    assert result.parse_metrics["balance_bounds_unavailable"]
    assert result.parse_metrics["statement_validation_failed"]
    assert not result.parse_metrics["financial_controls_validated"]


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
@pytest.mark.parametrize("loss", [False, True], ids=["complete", "offsetting"])
def test_downloads_through_review(tmp_path, pro, loss, monkeypatch):
    for setting in ("TEXTRACT_ENABLED", "PDF_OCR_ENABLED", "AI_RECOVERY_BEDROCK_ENABLED"):
        monkeypatch.setenv(setting, "false")
    monkeypatch.setenv("AI_RECOVERY_MODE", "off")
    # Remove opposite postings from the input, keeping the printed summary.
    tail = SECOND[:1] + SECOND[3:] if loss else SECOND
    book = BOOK.expected[:3] + BOOK.expected[5:] if loss else BOOK.expected
    bounds = [None, None] if loss else [10000, 13137]
    with review(tmp_path, generate_native_text_pdf((FIRST, tail)), pro) as (initial, save, export, reopen):
        first = initial["preview_transactions"][0]
        if loss:
            assert initial["review_guidance"]["category"] == "financial_discrepancy"
        for stage in ("initial", "edit", "restore"):
            expected = book
            if stage == "edit":
                save([change(first, 21.37, description="REVISTO")])
                expected = (replace(book[0], memo="REVISTO"), *book[1:])
            if stage == "restore":
                save([change(first, 21.37, action="restore")])
            state = reopen()
            assert [cents(state[k]) for k in ("opening_balance", "closing_balance")] == bounds
            if loss:
                assert state["pdf_processing_metrics"]["balance_bounds_unavailable"]
                assert state["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
            rows = [(m.day, m.cents, normalize_description_text(m.memo)) for m in expected]
            for data in (state["preview_transactions"], state["report_transactions"],
                         state["structured_result"]["transactions"], export("csv")):
                assert [(r["date"], cents(r["amount"]), r["description"]) for r in data] == rows
            xlsx = export("xlsx")
            assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0) - cents(r[3] or 0), r[1])
                    for r in xlsx["Conversao"][1:]] == rows
            assert [cents(r[1]) for r in xlsx["Resumo"][1:3]] == bounds
            ofx = export("ofx")
            assert [(day[:8], cents(amount), normalize_description_text(memo))
                    for day, amount, memo in zip(ofx["DTPOSTED"], ofx["TRNAMT"], ofx["MEMO"], strict=True)] == [
                (day.replace("-", ""), amount, memo) for day, amount, memo in rows]
            assert ofx["BALAMT"] == ([] if loss else ["131.37"])
            assert ofx["ACCTID"] == [BOOK.account.replace("-", "")]
            assert len(set(ofx["FITID"])) == len(rows)
            if stage == "initial":
                original = ofx["FITID"]
            else:
                assert ofx["FITID"][1:] == original[1:]
                assert (ofx["FITID"][0] == original[0]) == (stage == "restore")
