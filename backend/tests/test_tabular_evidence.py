"""Occurrence-level contracts for declarations, balances and competing roles."""
import csv
from dataclasses import replace
from io import BytesIO, StringIO
from random import Random

import pytest
from openpyxl import Workbook

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.financial_scenarios import Entry, Statement, money
from tests.test_contextual_classification import cents, check, observe

FIRST = "2024-12-30"
TURN = "2025-01-01"
PIX = Entry(FIRST, "PIX MERCADO", -1500, "0004", "DEBIT")
OPEN = Entry("2024-12-29", "SALDO INICIAL", 10000)
NEXT = Entry(TURN, "SALDO ANTERIOR", 8500)
CASH = Entry("2025-01-02", "SAQUE", -4000, "0055", "DEBIT")
BASE = Statement("monthly", 10000, (PIX, CASH), ((0, OPEN), (1, NEXT)))


def render(rows, fmt):
    table = [["Data", "Histórico", "Valor", "Documento", "Tipo", "Saldo", "Operação"]]
    for item, position, operation in rows:
        table.append([item.day, item.memo, money(item.cents), item.ref, item.direction,
                      "" if position is None else money(position), operation])
    if fmt == "xlsx":
        book = Workbook()
        for row in table:
            book.active.append(row)
        out = BytesIO()
        book.save(out)
        return out.getvalue()
    text = StringIO()
    csv.writer(text, delimiter=";").writerows(table)
    return text.getvalue().encode()


def convert(rows, fmt="csv"):
    return build_default_conversion_pipeline().run(
        filename="statement." + fmt, raw_bytes=render(rows, fmt), analysis_id="an_evidence")


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_purchase_and_summary_reach_decision_with_distinct_evidence(monkeypatch, fmt):
    from app.application import conversion_pipeline

    captured = []
    classify = conversion_pipeline.control_evidence

    def inspect(kind, rows, **kw):
        captured.append(rows)
        return classify(kind, rows, **kw)

    monkeypatch.setattr(conversion_pipeline, "control_evidence", inspect)
    total = Entry("2024-12-31", "TOTAL", -1500)
    rows = [(PIX, 8500, "PAGAMENTO")]
    purchase = convert(rows + [(total, 7000, "COMPRA CARTAO")], fmt).analysis_data
    summary = convert(rows + [(total, 8500, "RESUMO")], fmt).analysis_data
    assert captured[0] != captured[1]
    for pair, op, pos in zip(captured, ["COMPRA CARTAO", "RESUMO"], [70, 85], strict=True):
        assert pair[0].reference == "0004" and pair[0].evidence.raw_type == "DEBIT"
        assert (pair[1].evidence.operation, pair[1].evidence.balance) == (op, pos)
    assert (purchase.transactions_total, purchase.net_total) == (2, -30)
    assert (summary.transactions_total, summary.net_total) == (1, -15)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_terminal_purchase_is_not_a_ledger_balance(fmt):
    rows = [(PIX, 8500, "PAGAMENTO"),
            (Entry("2024-12-31", "TED LOJA", -2500, "0005", "DEBIT"), 6000, "PAGAMENTO"),
            (Entry(CASH.day, "SALDO FINAL", -4000), 2000, "COMPRA CARTAO")]
    result = convert(rows, fmt)
    data = result.analysis_data
    assert (data.transactions_total, data.net_total, data.closing_balance) == (3, -80, None)
    assert observe(data, data.report_transactions) == observe(data, data.preview_transactions)
    assert result.publication.by_sequence[3].evidence.balance == 20


@pytest.mark.parametrize("qualifier", ["", " JAN/25", " JAN. 2025", " (Jan-25)", " de janeiro de 2025"])
def test_month_qualification_preserves_reopening(qualifier):
    restart = replace(NEXT, memo=NEXT.memo + qualifier)
    before = check(replace(BASE, observations=((0, OPEN),)), "csv")
    for postings in [(PIX, CASH), (PIX, replace(CASH, day=TURN)), (PIX,)]:
        data = check(replace(BASE, postings=postings, observations=((0, OPEN), (1, restart))), "xlsx")
        assert cents(data.net_total) == cents(before.net_total) + (4000 if len(postings) == 1 else 0)


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_partial_anchor_same_day(fmt):
    data = convert([(PIX, 8500, "PAGAMENTO"), (NEXT, 8500, "POSIÇÃO"),
                    (replace(CASH, day=TURN), 4500, "SAQUE")], fmt).analysis_data
    assert (data.transactions_total, data.net_total, data.opening_balance, data.closing_balance) == (2, -55, None, 45)


@pytest.mark.parametrize("start,a,b,doc1,doc2,serial", [
    (-40324, 7426, -10911, "0099", "", "000001"), (62189, 11594, -11594, "0099", "", "000001"),
    (79853, 18657, -18657, "0099", "0099", "00321"), (0, 2752, 2752, "", "00102", "000001"),
    (-44639, 3688, 3688, "", "00102", "000001"), (40418, 2154, -1705, "", "00102", "00321"),
    (-19016, 10048, -10048, "", "", "000001"),
])
@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_numbered_reopening_between_independent_positions(start, a, b, doc1, doc2, serial, fmt):
    carry = start + a + b
    postings = (Entry(FIRST, "PIX", a, doc1), Entry("2024-12-31", "TED", b, doc2),
                Entry(CASH.day, "SAQUE", -210, "20250102"))
    controls = ((0, Entry(FIRST, "SALDO ANTERIOR", start)), (2, Entry("2024-12-31", "SALDO FINAL", carry)),
                (2, Entry(TURN, "SALDO ANTERIOR 01/2025", carry, serial)),
                (3, Entry(CASH.day, "SALDO FINAL", carry - 210)))
    check(Statement("restart", start, postings, controls), fmt)


@pytest.mark.parametrize("memo", ["TOTAL", "SUBTOTAL", "SALDO FINAL", "SALDO ANTERIOR"])
@pytest.mark.parametrize("op", ["VENDA POS", "COMPRA CARTÃO"])
def test_removing_discriminant_requires_resolution(memo, op):
    first = Entry(TURN, "PIX", 1700, "0071")
    second = Entry(TURN, memo, 1700)
    head = [(first, None, "PIX RECEBIDO")]
    assert convert(head + [(second, None, op)]).analysis_data.net_total == 34
    assert convert(head + [(replace(second, direction=op), None, "")]).analysis_data.net_total == 34
    for unknown in ["", "OUTRO"]:
        with pytest.raises(InvalidFileContentError, match="registro 2"):
            convert(head + [(second, None, unknown)])


@pytest.mark.parametrize("op,pos", [("COMPRA", 8500), ("RESUMO", 7000)])
def test_conflicting_delta(op, pos):
    with pytest.raises(InvalidFileContentError, match="registro 2"):
        convert([(PIX, 8500, "PAGAMENTO"), (Entry(FIRST, "TOTAL", -1500), pos, op)])


def test_divergent_control_keeps_postings_and_warns():
    head = [(OPEN, 10000, "POSIÇÃO"), (PIX, 8500, "PAGAMENTO")]
    for amount in [-1500, -1501]:
        data = convert(head + [(Entry(FIRST, "TOTAL DO DIA", amount), 8500, "RESUMO")]).analysis_data
        assert (data.transactions_total, data.net_total, data.closing_balance) == (1, -15, 85)
        assert bool(build_pdf_review_guidance(data)) == (amount != -1500)


def compose(seed, count, *, reserve=False):
    """Generate the ledger first. Vary placement and evidence independently of signed cents."""
    rng = Random(seed)
    for _ in range(count):
        start = rng.randint(-50000, 50000)
        ledger = []
        for month in ["2024-12", "2025-01", "2025-02"][:rng.randint(1, 3)]:
            amount = -rng.randint(1, 25000)
            for k in range(rng.randint(2, 5)):
                day = month + ("-01" if k < 2 else f"-{k:02}")
                text = rng.choice(["TOTAL", "SALDO FINAL", "SUBTOTAL", "SOMA"]) if k == 1 else "PIX\nLOJA"
                ledger.append(Entry(day, text, amount if k < 2 else rng.choice([amount, -amount]), "" if k else "003"))
        for variant in range(3):
            balance, rows, active = start, [], []
            previous = ""
            section = 0
            for k, item in enumerate(ledger):
                month = item.day[:7]
                if month != previous and (variant or not k):
                    suffix = {"2024-12": "", "2025-01": " JAN/25", "2025-02": " FEV. 2025"}[month]
                    rows.append((Entry(item.day, "SALDO INICIAL" + suffix, balance), balance, "POSIÇÃO"))
                    section = 0
                balance += item.cents
                section += item.cents
                active.append(len(rows))
                rows.append((item, balance, rng.choice(["PAGAMENTO", "VENDA POS", ""])))
                last = k + 1 == len(ledger) or ledger[k + 1].day[:7] != month
                if variant and (last or rng.choice([False, True])):
                    rows.append((Entry(item.day, "SUBTOTAL", section), balance, "RESUMO"))
                    section = 0
                if reserve and last:
                    for label, sign in [("CRÉDITOS", 1), ("DÉBITOS", -1)]:
                        gross = sum(abs(p.cents) for p in ledger if p.day[:7] == month and p.cents * sign > 0)
                        rows.append((Entry(item.day, "TOTAL DE " + label, gross, "0008"), balance, "RESUMO"))
                if variant == 2 and last:
                    rows.append((Entry(month + "-28", "SALDO FINAL", balance), balance, "POSIÇÃO"))
                previous = month
            if variant == 2:
                rows.reverse()
                active = [len(rows) - 1 - i for i in reversed(active)]
            expected = [(i + 1, rows[i][0].day, rows[i][0].cents, rows[i][0].ref, rows[i][0].memo) for i in active]
            yield rows, expected, start, start + sum(p.cents for p in ledger)


def test_structural_composition():
    for rows, expected, start, finish in compose(4617, 4):
        for fmt in ("csv", "xlsx"):
            data = convert(rows, fmt).analysis_data
            assert observe(data, data.preview_transactions) == observe(data, data.report_transactions) == expected
            assert (cents(data.opening_balance), cents(data.closing_balance)) == (start, finish)
            gap = any(row.memo == "SALDO FINAL" and op == "POSIÇÃO" and row.day[:7] < max(p[1][:7] for p in expected)
                      for row, _, op in rows)
            assert bool(build_pdf_review_guidance(data)) == gap
