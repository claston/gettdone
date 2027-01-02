"""Fictional InfinitePay movements. The oracle is fixed before drawing the PDF."""

import random
from decimal import Decimal

import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import public_client, worker_case
from tests.test_passive_conversion import read_export

# Day, signed cents, reference in the printed history.
PAIR = [(1, -1753, 101), (1, 1753, 102)]
BASE = [*PAIR, (2, 103, 103)]


def amount(cents):
    return f"{'+' if cents >= 0 else '-'} {abs(cents) // 100},{abs(cents) % 100:02}"


def expected(rows):
    return [(f"2026-10-{day:02}", value, f"PIX LOJA {ref} " + ("RECEBIDO" if value > 0 else "ENVIADO"))
            for day, value, ref in rows]


def pages_for(rows, *, size=8, shift=0, summary=False, wrap=False):
    pages = []
    balance = 10000
    for i, (day, value, ref) in enumerate(rows):
        if i % size == 0:
            page = [
                ("InfinitePay Relatório de movimentações", .03, .03),
                ("01 Out, 2026 - 31 Out, 2026", .03, .07),
                ("Data", .03, .27), ("Hora", .13, .27), ("Tipo de transação", .24, .27),
                ("Nome", .43, .27), ("Detalhe", .68, .27), ("Valor (R$)", .91, .27),
                ("Central de ajuda ajuda@infinitepay.io", .03, .94),
                (f"Página {len(pages) + 1} de {(len(rows) + size - 1) // size}", .81, .94),
            ]
            pages.append(page)
        y = .32 + (i % size) * .059
        if i == 0 or day != rows[i - 1][0]:
            page.append((f"{day:02} Out, 2026", .03, y))
        page.extend([(f"10:{i % 60:02}", .13, y), ("Pix", .24, y),
                     (f"LOJA {ref}", .43, y), ("Recebido" if value > 0 else "Enviado", .68, y + (.015 if wrap else 0)),
                     (amount(value), .91 + shift, y + shift)])
        balance += value
        if summary and (i + 1 == len(rows) or rows[i + 1][0] != day):
            page.extend([("Saldo do dia", .24, y + .032), (amount(balance), .91, y + .032)])
    if summary:
        totals = [("Saldo inicial", 10000), ("Total de entradas", sum(max(v, 0) for _, v, _ in rows)),
                  ("Total de saídas", sum(min(v, 0) for _, v, _ in rows)), ("Saldo final do período", balance)]
        for i, (label, val) in enumerate(totals):
            y = .1 + i * .04
            pages[0].extend([(label, .5, y), (amount(val), .91, y)])
    return pages


def parse(pages):
    return parse_pdf_transactions(grid_pdf(pages))


def postings(result):
    return [(r.date, Decimal(str(r.amount)) * 100, r.description.upper()) for r in result.transactions]


def test_summary_is_an_independent_control_not_a_source_of_movements():
    complete = pages_for(BASE, summary=True)
    checked = parse(complete)
    assert checked.parse_metrics["financial_controls_validated"] == 1
    assert checked.parse_metrics["printed_balance_checks"] == 3
    assert postings(checked) == expected(BASE)
    complete[0] = [("+ 18,57" if text == "+ 18,56" else text, x, y) for text, x, y in complete[0]]
    wrong = parse(complete)
    assert postings(wrong) == expected(BASE)
    assert wrong.parse_metrics["financial_controls_validated"] == 0
    assert "financial_validation_failed" in wrong.canonical_transactions[0].warnings
    bare = parse(pages_for(BASE))
    assert postings(bare) == postings(checked)
    metrics = bare.parse_metrics
    assert metrics["financial_controls_validated"] == metrics["printed_balance_checks"] == 0
    assert metrics["export_recommendation"] == "review_recommended"
    assert metrics["balance_bounds_unavailable"] == 1
    assert metrics["partial_statement"] == 0
    assert not {"verified_opening_balance", "verified_closing_balance"} & metrics.keys()
    assert all(r.running_balance is None for r in bare.canonical_transactions)


@pytest.mark.parametrize("count,size,sign", [(1, 1, -1), (9, 3, 1), (24, 5, 0), (92, 10, 1)])
def test_generated_native_grid_preserves_occurrences_and_sources(count, size, sign):
    rng = random.Random(4614 + count)
    model = [(1 + i * 28 // count, (sign or rng.choice([-1, 1])) * rng.randint(1, 150000), 7000 + i)
             for i in range(count)]
    result = parse(pages_for(model, size=size, shift=.002))
    assert postings(result) == expected(model)
    assert [r.source_page for r in result.canonical_transactions] == [1 + i // size for i in range(count)]
    assert all(r.source_regions for r in result.canonical_transactions)
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_insertion_offsetting_pair_repetition_repagination_and_wrapping():
    start = [(1, 1305, 100)]
    for model in (start, start + PAIR, start + PAIR + PAIR[1:], start + PAIR + PAIR[1:] + BASE[-1:]):
        reference = postings(parse(pages_for(model)))
        assert reference == expected(model)
        assert postings(parse(pages_for(model, size=2, shift=-.002, wrap=True))) == reference
    assert sum(v for _, v, _ in start + PAIR) == sum(v for _, v, _ in start)


def test_missing_page_preserves_partial_warning():
    result = parse(pages_for(BASE, size=2)[:1])
    assert postings(result) == expected(PAIR)
    assert "partial_statement" in result.canonical_transactions[0].warnings
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("extra", [
    [("Saldo inicial", .5, .1), ("+ 12,00", .91, .1)],
    [("Resumo financeiro", .5, .1)], [("Saldo final do", .5, .15)],
    [("Saldo do dia", .24, .6), ("+ 12,00", .91, .6)],
    [("+ 12,00", .91, .6)], [("10:04", .13, .6)], [("03 Out, 2026", .03, .6)],
    [("Pix", .24, .6), ("NOME", .43, .6)], [("10:04", .13, .96), ("+ 2,00", .91, .96)],
    [("Moeda da conta USD", .3, .13)], [("Subtotal", .24, .6), ("+ 12,00", .7, .6)],
])
def test_unexplained_residue_is_not_evidence_of_an_absent_summary(extra):
    pages = pages_for(BASE)
    pages[-1].extend(extra)
    with pytest.raises(PdfFinancialValidationError):
        parse(pages)


@pytest.mark.parametrize("old,new", [
    ("+ 1,03", "1,03"), ("+ 1,03", ""), ("10:02", "24:00"), ("01 Out, 2026", ""),
    ("02 Out, 2026", "02 Nov, 2026"), ("Pix", "Venda futura"), ("Pix", "Subtotal"),
    ("Recebido", "Agendado"), ("Recebido", "Enviado"),
    ("InfinitePay Relatório de movimentações", "InfinitePay Relatório de vendas"),
])
def test_ambiguous_postings_or_non_cash_report_are_rejected(old, new):
    page = [(new if t == old else t, x, y) for t, x, y in pages_for(BASE)[0] if t != old or new]
    with pytest.raises(PdfFinancialValidationError):
        parse([page])


def test_conflicting_accounts_cannot_be_joined():
    pages = pages_for(BASE, size=2)
    for i, page in enumerate(pages):
        page.append((f"Agência 1234 Conta 000{i + 1}", .03, .11))
    with pytest.raises(PdfFinancialValidationError):
        parse(pages)


@pytest.mark.real_http
def test_downloads_without_summary_keep_duplicates_and_no_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    model = [*PAIR, PAIR[1], BASE[-1]]
    raw = grid_pdf(pages_for(model, size=2))

    def exports(client, analysis, owner):
        assert analysis["bank_code"] == "542"
        assert analysis["opening_balance"] is analysis["closing_balance"] is None
        assert analysis["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
        files = {fmt: read_export(client, analysis["analysis_id"], owner, fmt) for fmt in ("csv", "xlsx", "ofx")}
        ofx = files["ofx"]
        assert not ofx["BALAMT"]
        assert len(set(ofx["FITID"])) == len(model)
        assert [(d[:8], Decimal(v) * 100, h.upper())
                for d, v, h in zip(ofx["DTPOSTED"], ofx["TRNAMT"], ofx["MEMO"], strict=True)] == [
                    (d.replace("-", ""), v, h) for d, v, h in expected(model)]
        assert [(r["date"], Decimal(r["amount"]) * 100, r["description"]) for r in files["csv"]] == expected(model)
        cells = files["xlsx"]["Conversao"][1:]
        assert [(Decimal(str(r[2] or 0)) * 100 - Decimal(str(r[3] or 0)) * 100, r[1]) for r in cells] == [
            (v, h) for _, v, h in expected(model)]
        assert all(r[4] is None for r in cells)
        return ofx["FITID"]

    owner = {"anonymous_fingerprint": "synthetic-infinitepay"}
    with public_client(tmp_path / "free") as client:
        response = client.post("/convert", files={"file": ("sample.pdf", raw, "application/pdf")}, data=owner)
        assert response.status_code == 200
        ids = exports(client, response.json()["analysis"], owner)
    with worker_case(tmp_path / "pro", raw) as (client, job):
        assert exports(client, job["result"]["analysis"], {}) == ids
