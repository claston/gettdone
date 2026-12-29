"""Optional deep tier only. Use structured draws, never arbitrary file bytes."""

from dataclasses import replace
from datetime import date
from random import Random

from hypothesis import find, given, seed, settings
from hypothesis import strategies as st

from .cases import CASES, Scenario
from .monetary import KINDS
from .statements import OPERATIONS


@st.composite
def scenarios(draw, bases=CASES):
    base = draw(st.sampled_from(bases))
    if base.kind in ("sale", "position"):
        return base
    if base.kind in ("route_period", "route_crossing", "route_overlap"):
        return replace(base, variant=draw(st.integers(0, 4)))
    if base.kind in ("crossing", "overlap", "gross_difference"):
        return replace(base, variant=draw(st.integers(0, 3)))
    amount = draw(st.integers(1, 99999))
    if base.kind in KINDS:
        return replace(base, cents=amount, day=draw(st.dates(date(2024, 1, 1), date(2026, 12, 31))),
                       memo=draw(st.sampled_from(("Pix recebido", "Crédito avulso", "Ajuste anterior"))))
    if base.kind == "retype":
        return replace(base, cents=amount, variant=draw(st.integers(0, 1)),
                       memo=draw(st.sampled_from(("Debit refund", "Credit reversal", "Payment received"))))
    if base.kind in ("resume", "portfolio"):
        return replace(base, cents=amount, variant=draw(st.integers(1, 2)), memo=draw(st.sampled_from(OPERATIONS)))
    if base.kind == "sparse":
        return replace(base, cents=amount, variant=draw(st.integers(1, 2)),
                       header=draw(st.sampled_from(("Saldo", "Saldo disponível", "Saldo atual"))))
    if base.kind == "reference":
        return replace(base, cents=amount, memo=f"PIX LOJA {draw(st.integers(1, 9999))}")
    if base.fmt in ("grid", "ocr", "pdf"):
        return replace(base, cents=amount)
    return replace(
        base,
        cents=amount,
        day=draw(st.dates(date(2024, 1, 1), date(2026, 12, 31))),
        memo=draw(st.sampled_from(("Pix recebido", "Crédito avulso", "Pix loja", "Depósito de vendas"))),
        more=tuple(draw(st.lists(st.integers(1, 99999), max_size=5))),
        header=draw(st.sampled_from(("Situação", "Status da transação", "Situação financeira"))),
        variant=base.variant or draw(st.integers(0, 2)),
    )


def campaign(bases, count, number, visit):
    @seed(number)
    @settings(max_examples=count, database=None, deadline=None)
    @given(scenarios(bases))
    def run(example):
        visit(example)

    run()


def reduce_failure(base: Scenario, failure, count, number):
    """The caller must check the causal predicate, including the passing control."""
    return find(scenarios((base,)), failure, random=Random(number), settings=settings(max_examples=count, deadline=None, database=None))
