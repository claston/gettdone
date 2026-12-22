"""Synthetic monthly ledger. The financial model precedes the PDF layout."""
from dataclasses import dataclass, replace
from decimal import Decimal
from random import Random

import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import bradesco_monthly_native, grid_pdf


@dataclass(frozen=True)
class Posting:
    day: int
    history: str
    cents: int
    reference: str


PAIR = (Posting(4, "TARIFA TESTE", -800, "4001"),
        Posting(5, "TRANSFERENCIA PIX LOJA FICTICIA", 800, "4002"))


def money(cents):
    return f"{Decimal(cents) / 100:.2f}".replace(".", ",")


def ledger(rows=PAIR, *, gap=15, dx=0, dy=0, wrap=True, split=False, reverse=False, shuffle=False,
           tie=False, missing_date=False, discrepancy=0, scale=1):
    def band(y, *cells):
        return [(text, (x + dx) / 1000, y / 800) for x, text in cells]

    header = [
        *band(40, (40, "Extrato Mensal / Por Período Bradesco net empresa")),
        *band(62, (40, "Extrato de: Ag: 1234 | CC: 123456-7 | Entre 01/03/2025 e 31/03/2025")),
        *band(110, (50, "Data"), (160, "Lançamento"), (460, "Dcto."), (610, "Crédito (R$)"),
              (730, "Débito (R$)"), (870, "Saldo (R$)")),
        *band(142, (50, "28/02/2025"), (160, "SALDO ANTERIOR"), (875, "100,00")),
    ]
    cells = []
    balance = 10000
    for i, row in enumerate(rows):
        y = 200 + i * gap + (dy if i else 0)
        balance += row.cents
        if i or not missing_date:
            cells.extend(band(y, (50, f"{row.day:02}/03/2025")))
        first, _, last = row.history.partition(" LOJA ") if wrap else (row.history, "", "")
        line = y - 4.5 if last else y
        if split and " " in first:
            a, b = first.split(" ", 1)
            cells.extend(band(line, (160, a), (240, b)))
        else:
            cells.extend(band(line, (160, first)))
        cells.extend(band(y, (460, row.reference), (625 if row.cents > 0 else 740, money(row.cents)),
                          (875, money(balance))))
        if last:
            cells.extend(band(y + 4.5, (160, "LOJA " + last)))
    if shuffle:
        Random(3).shuffle(cells)
    if tie:
        cells.extend(band(200 + gap / 2, (160, "COMPLEMENTO")))
    credit = sum(r.cents for r in rows if r.cents > 0)
    debit = sum(r.cents for r in rows if r.cents < 0)
    total = band(y + 55, (160, "Total"), (625, money(credit + discrepancy)),
                 (740, money(debit)), (875, money(balance)))
    return grid_pdf([header + (cells[::-1] if reverse else cells) + total], scale)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def converted(rows=PAIR, **layout):
    result = parse_pdf_transactions(ledger(rows, **layout))
    actual = tuple(Posting(int(row.date[-2:]), row.description, Decimal(str(row.amount)) * 100,
                           source.external_reference_id)
                   for row, source in zip(result.transactions, result.canonical_transactions, strict=True))
    assert actual == rows
    assert [r.date for r in result.transactions] == [f"2025-03-{r.day:02}" for r in rows]
    assert all(c.source_page == 1 and c.source_line_refs and c.source_regions
               for c in result.canonical_transactions)
    assert result.parse_metrics["export_recommendation"] == (
        "review_recommended" if layout.get("discrepancy") else "safe_to_export")
    return actual


@pytest.mark.parametrize("gap", [15, 16, 17, 24])
def test_wrapped_credit_never_becomes_part_of_previous_debit(gap):
    converted(gap=gap)


def test_both_lines_of_credit_are_located_in_its_source_region():
    first, second = parse_pdf_transactions(ledger()).canonical_transactions
    debit, credit = first.source_regions[0], second.source_regions[0]
    # Both printed baselines in the synthetic 800-point page.
    for y in (210.5, 219.5):
        assert credit.top <= y / 800 <= credit.top + credit.height
        assert y / 800 > debit.top + debit.height


def test_page_break_keeps_posting_day_and_separates_wrapped_histories():
    rows = parse_pdf_transactions(bradesco_monthly_native(continuation_header=False)).canonical_transactions
    assert [(r.source_page, r.date, r.description) for r in rows] == [
        (1, "2026-12-01", "RECEBIMENTO CARTÃO EMPRESA FICTÍCIA"),
        (2, "2026-12-01", "PAGTO ELETRON COBRANCA EMPRESA TESTE"),
        (2, "2026-12-02", "TRANSFERENCIA PIX DESTINO TESTE"),
    ]


def test_total_mismatch_keeps_both_histories_for_review():
    converted(discrepancy=1)


@pytest.mark.parametrize("defect", ["tie", "missing_date"])
def test_do_not_guess_between_rows_or_use_the_opening_day(defect):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(ledger(gap=24, wrap=False, **{defect: True}))


@pytest.mark.parametrize("before,after", [
    ({}, {"dy": 3}), ({}, {"dx": 22}), ({}, {"split": True}),
    ({"split": True}, {}), ({}, {"reverse": True}), ({"wrap": False}, {}),
    ({"split": True}, {"split": True, "shuffle": True}),
], ids=["MA-01", "MA-02", "MA-03", "MA-04", "MA-05", "MA-11", "MA-03+05"])
def test_equivalent_layout_preserves_all_postings(before, after):
    assert converted(**before) == converted(**after)


@pytest.mark.parametrize("addition", [
    (Posting(6, "TAXA", -235, "4003"),),
    (replace(PAIR[1], reference="4003"),),
    (Posting(5, "PIX ALFA", -313, "4003"), Posting(5, "PIX BETA", 313, "4004")),
], ids=["MA-06", "MA-09", "MA-10"])
def test_insertion_keeps_the_original_occurrences(addition):
    original = converted()
    assert converted(PAIR + addition) == original + addition


@pytest.mark.parametrize("change", [{"history": "PAGAMENTO LOJA AZUL"}, {"cents": 1754}], ids=["MA-07", "MA-08"])
def test_change_stays_local_to_the_edited_occurrence(change):
    first, second = converted()
    assert converted((PAIR[0], replace(PAIR[1], **change))) == (first, replace(second, **change))


def test_generated_ledgers_preserve_each_occurrence():
    rng = Random(4613)
    for _ in range(24):
        amount = rng.randint(1, 5000)
        rows = tuple(Posting(4 + i // 2, rng.choice(("PIX", "TARIFA", "PAGAMENTO")) + " LOJA " +
                             rng.choice(("AZUL", "VERDE", "ALFA NORTE")), rng.choice((-amount, amount)), f"{i:06}")
                     for i in range(rng.randint(2, 6)))
        converted(rows, gap=rng.choice((15, 16, 18, 25)), dx=rng.randint(-18, 18),
                  reverse=rng.choice((False, True)), scale=rng.choice((.8, 1, 1.25)))
