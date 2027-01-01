from decimal import Decimal
from itertools import groupby
from typing import NamedTuple, Protocol, Sequence

from app.application.balance_checks import make_balance_check
from app.application.models import CanonicalTransaction
from app.application.normalization.money import MonetaryPrecisionError, money_float

_DESCENDING_RUNNING_BALANCE_LAYOUTS = {
    "account_detail_descending_cash_v1",
    "banco_bv_extrato_conta_corrente_saldo_dia_v1",
    "banco_pan_extrato_conta_pix_saldo_v1",
    "credisis_extrato_conta_corrente_descendente_v1",
    "stone_extrato_conta_corrente_a4_v1",
    "santander_aplicativo_empresas_conta_corrente_extrato_v1",
    "santander_internet_banking_empresarial_movimentacao_a4_data_historico_valor_v1",
    "trust_srm_bank_extrato_conta_corrente_v1",
}
_DYNAMIC_RUNNING_BALANCE_ORDER_LAYOUTS = {
    "caixa_extrato_por_periodo_web_v1",
    "cora_extrato_periodo_disponivel_v1",
    "stone_extrato_conta_corrente_a4_v1",
}
_DESCENDING_DATE_GROUPS_WITH_ASCENDING_BALANCE_LAYOUTS = {
    "bradesco_empresas_negocios_extrato_lancamentos_v1",
}
_STONE_RUNNING_BALANCE_LAYOUT = "stone_extrato_conta_corrente_a4_v1"


class _BalanceRow(Protocol):
    date: str
    amount: float
    running_balance: float | None


class PostingBounds(NamedTuple):
    opening: float
    closing: float
    descending: bool


def _posting_chain(rows: Sequence[_BalanceRow], descending: bool) -> PostingBounds | None:
    opening = None
    previous_day = None
    prefix = Decimal(0)
    for row in reversed(rows) if descending else rows:
        if previous_day is not None and row.date < previous_day:
            return None
        previous_day = row.date
        prefix += Decimal(str(row.amount))
        if row.running_balance is not None:
            implied = Decimal(str(row.running_balance)) - prefix
            if opening is not None and opening != implied:
                return None
            opening = implied
    if opening is None:
        return None
    try:
        return PostingBounds(money_float(opening), money_float(opening + prefix), descending)
    except MonetaryPrecisionError:
        # An optional projection cannot invalidate otherwise readable postings.
        return None


def posting_bounds(rows: Sequence[_BalanceRow], *, descending: bool | None = None) -> PostingBounds | None:
    """Only for a single ledger of post-movement positions, never a scope decision.

    Consider the two document directions, never a permutation chosen to balance.
    A single day has no chronological direction. Without a reader's order we
    need a complete chain and exactly one consistent direction.
    """
    if not rows:
        return None
    if descending is not None or len(rows) == 1:
        return _posting_chain(rows, bool(descending))
    reverse = rows[0].date > rows[-1].date
    ordered = rows[::-1] if reverse else rows
    chain = _posting_chain(ordered, False)
    if rows[0].date == rows[-1].date:
        if any(r.running_balance is None for r in rows):
            return None
        other = _posting_chain(rows, True)
        return (chain or other) if (chain is None) != (other is None) else None
    if chain is None:
        return None

    # A descending sequence of days need not reverse the postings within
    # each day. An isolated checkpoint inside a group cannot decide that.
    for _, group in groupby(ordered, key=lambda r: r.date):
        day = list(group)
        if len(day) == 1 and day[0].running_balance is not None:
            break
        if len(day) > 1 and all(r.running_balance is not None for r in day):
            other = _posting_chain(day, True)
            direct = _posting_chain(day, False)
            if direct and (other is None or other.opening == direct.opening):
                break
    else:
        return None
    return chain._replace(descending=reverse)


def opening_from_posting(rows: Sequence[_BalanceRow], *, descending: bool | None = None) -> float | None:
    bounds = posting_bounds(rows, descending=descending)
    return bounds.opening if bounds else None


def calculate_running_balances(preview_rows, report_rows, opening_balance, *, is_opening=None, fill_only=False):
    """Project a series in accounting order without changing the physical row order."""
    cursor = round(float(opening_balance), 2) if opening_balance is not None else None
    for preview, report in zip(preview_rows, report_rows, strict=False):
        if preview.is_deleted or report.is_deleted:
            preview.running_balance = report.running_balance = None
            continue
        if is_opening and is_opening(report):
            cursor = round(float(report.amount), 2)
        elif cursor is not None:
            cursor = round(cursor + float(report.amount), 2)
        if not fill_only or report.running_balance is None:
            preview.running_balance = report.running_balance = cursor
    return cursor


def resolve_descending_running_balance(
    rows: Sequence[_BalanceRow],
    *,
    layout_name: str | None = None,
) -> bool:
    resolved_layout_name = str(layout_name or "").strip().lower()
    if not resolved_layout_name:
        resolved_layout_name = next(
            (
                str(getattr(row, "layout_name", "") or "").strip().lower()
                for row in rows
                if getattr(row, "layout_name", None)
            ),
            "",
        )
    default_descending = uses_descending_running_balance(resolved_layout_name)
    if resolved_layout_name not in _DYNAMIC_RUNNING_BALANCE_ORDER_LAYOUTS:
        return default_descending

    ascending_failures, descending_failures, checked_count = _score_running_balance_orders(rows)
    if checked_count == 0 or ascending_failures == descending_failures:
        return default_descending
    return descending_failures < ascending_failures


def _score_running_balance_orders(rows: Sequence[_BalanceRow]) -> tuple[int, int, int]:
    previous_running_balance: float | None = None
    ascending_amounts = 0.0
    descending_amounts = 0.0
    ascending_failures = 0
    descending_failures = 0
    checked_count = 0
    tolerance = 0.01

    for row in rows:
        amount = float(row.amount)
        running_balance = row.running_balance
        if previous_running_balance is None:
            if running_balance is not None:
                previous_running_balance = float(running_balance)
                descending_amounts = amount
            continue

        ascending_amounts += amount
        if running_balance is None:
            descending_amounts += amount
            continue

        current_running_balance = float(running_balance)
        ascending_expected = previous_running_balance + ascending_amounts
        descending_expected = previous_running_balance - descending_amounts
        ascending_failures += abs(current_running_balance - ascending_expected) > tolerance
        descending_failures += abs(current_running_balance - descending_expected) > tolerance
        checked_count += 1
        previous_running_balance = current_running_balance
        ascending_amounts = 0.0
        descending_amounts = amount

    return ascending_failures, descending_failures, checked_count


def resolve_ascending_running_balance_order(rows: Sequence[_BalanceRow]) -> list[int]:
    resolved_order: list[int] = []
    previous_running_balance: float | None = None
    group_start = 0

    while group_start < len(rows):
        group_date = getattr(rows[group_start], "date", None)
        group_end = group_start + 1
        while group_end < len(rows) and getattr(rows[group_end], "date", None) == group_date:
            group_end += 1

        group_indices = list(range(group_start, group_end))
        ordered_group = _resolve_ascending_date_group_order(
            rows,
            group_indices=group_indices,
            previous_running_balance=previous_running_balance,
        )
        resolved_order.extend(ordered_group)
        for index in reversed(ordered_group):
            if rows[index].running_balance is not None:
                previous_running_balance = float(rows[index].running_balance)
                break
        group_start = group_end

    return resolved_order


def _resolve_ascending_date_group_order(
    rows: Sequence[_BalanceRow],
    *,
    group_indices: list[int],
    previous_running_balance: float | None,
) -> list[int]:
    if len(group_indices) < 2 or any(rows[index].running_balance is None for index in group_indices):
        return group_indices

    remaining = list(group_indices)
    ordered: list[int] = []
    current_balance = previous_running_balance
    tolerance = 0.01

    while remaining:
        matching_previous_balance = [
            index
            for index in remaining
            if current_balance is not None
            and abs(_required_previous_balance(rows[index]) - current_balance) <= tolerance
        ]
        if matching_previous_balance:
            selected = matching_previous_balance[0]
        else:
            remaining_balances = [float(rows[index].running_balance) for index in remaining]
            roots = [
                index
                for index in remaining
                if not any(
                    abs(_required_previous_balance(rows[index]) - balance) <= tolerance
                    for balance in remaining_balances
                )
            ]
            selected = roots[0] if roots else remaining[0]

        ordered.append(selected)
        remaining.remove(selected)
        current_balance = float(rows[selected].running_balance)

    return ordered


def _required_previous_balance(row: _BalanceRow) -> float:
    return round(float(row.running_balance) - float(row.amount), 2)


def uses_descending_running_balance(layout_name: str | None) -> bool:
    return str(layout_name or "").strip().lower() in _DESCENDING_RUNNING_BALANCE_LAYOUTS


def _resets_ascending_balance_on_backward_date(layout_name: str | None) -> bool:
    return (
        str(layout_name or "").strip().lower()
        in _DESCENDING_DATE_GROUPS_WITH_ASCENDING_BALANCE_LAYOUTS
    )


def _is_stone_fee_credit_pair(
    fee: CanonicalTransaction,
    credit: CanonicalTransaction,
    *,
    tolerance: float,
) -> bool:
    # Both printed orders share the balance after the credit and its fee.
    if fee.amount > 0 and credit.amount < 0:
        fee, credit = credit, fee
    fee_layout = str(fee.layout_name or "").strip().lower()
    credit_layout = str(credit.layout_name or "").strip().lower()
    return (
        fee_layout == _STONE_RUNNING_BALANCE_LAYOUT
        and credit_layout == _STONE_RUNNING_BALANCE_LAYOUT
        and fee.date == credit.date
        and fee.amount < 0
        and credit.amount > 0
        and "TARIFA" in fee.description.upper()
        and fee.running_balance is not None
        and credit.running_balance is not None
        and abs(fee.running_balance - credit.running_balance) <= tolerance
    )


def annotate_balance_consistency(
    canonical_transactions: list[CanonicalTransaction],
    *,
    balance_checkpoints: dict[int, float] | None = None,
    descending: bool | None = None,
    exact_cents: bool = False,
) -> tuple[int, int]:
    """Count arithmetic comparisons and mismatches, never independent confirmations."""
    checked_count = 0
    failed_count = 0
    previous_balance_row: CanonicalTransaction | None = None
    amounts_since_balance = Decimal(0)
    movements_since_balance: list[float] = []
    tolerance = 0.01

    def differs(reported, expected):
        difference = abs(Decimal(str(reported)) - expected)
        return difference != 0 if exact_cents else difference > Decimal(str(tolerance))

    if descending is None:
        descending = resolve_descending_running_balance(canonical_transactions)

    for index, current in enumerate(canonical_transactions):
        checkpoint = (balance_checkpoints or {}).get(index)
        if checkpoint is not None:
            if current.running_balance is None:
                previous_balance_row = CanonicalTransaction(
                    date=current.date,
                    description="SALDO ANTERIOR",
                    amount=0.0,
                    type="inflow",
                    layout_name=current.layout_name,
                    running_balance=checkpoint,
                )
                amounts_since_balance = Decimal(str(current.amount))
                movements_since_balance = [current.amount]
                continue

            checked_count += 1
            expected_current_balance = Decimal(str(checkpoint)) + Decimal(str(current.amount))
            if differs(current.running_balance, expected_current_balance):
                failed_count += 1
                if "balance_consistency_failed" not in current.warnings:
                    current.warnings.append("balance_consistency_failed")
                current.balance_check = make_balance_check(reference_balance=checkpoint, movements=[current.amount],
                    expected_balance=expected_current_balance, reported_balance=current.running_balance)
            previous_balance_row = current
            amounts_since_balance = Decimal(str(current.amount)) if descending else Decimal(0)
            movements_since_balance = [current.amount] if descending else []
            continue

        if (
            descending
            and previous_balance_row is not None
            and current.running_balance is not None
            and current.date > previous_balance_row.date
        ):
            # A forward date jump inside a descending layout starts another
            # statement/period, so balances on the two sides are unrelated.
            previous_balance_row = current
            amounts_since_balance = Decimal(str(current.amount))
            movements_since_balance = [current.amount]
            continue

        if (
            not descending
            and previous_balance_row is not None
            and current.running_balance is not None
            and current.date < previous_balance_row.date
            and _resets_ascending_balance_on_backward_date(current.layout_name)
        ):
            # Bradesco groups days newest-first while keeping the transactions
            # inside each day in ascending running-balance order. A backward
            # date jump therefore starts an independent daily balance chain.
            previous_balance_row = current
            amounts_since_balance = Decimal(0)
            movements_since_balance = []
            continue

        if previous_balance_row is None:
            if current.running_balance is not None:
                previous_balance_row = current
                amounts_since_balance = Decimal(str(current.amount)) if descending else Decimal(0)
                movements_since_balance = [current.amount] if descending else []
            continue

        if (descending and current.running_balance is not None
                and "partial_statement_unpaired_credit" in previous_balance_row.warnings
                and current.layout_name == _STONE_RUNNING_BALANCE_LAYOUT):
            # The first credit's fee is on a preceding, absent page. Its gross
            # amount cannot bridge to the next pair's net balance.
            previous_balance_row = current
            amounts_since_balance = Decimal(str(current.amount))
            movements_since_balance = [current.amount]
            continue

        if descending:
            # Pair only adjacent movements, once: a third row with the same
            # balance still needs its own check, as do intervening movements.
            if previous_balance_row is canonical_transactions[index - 1] and _is_stone_fee_credit_pair(
                previous_balance_row,
                current,
                tolerance=tolerance,
            ):
                amounts_since_balance += Decimal(str(current.amount))
                movements_since_balance.append(current.amount)
                continue
            if current.running_balance is None:
                amounts_since_balance += Decimal(str(current.amount))
                movements_since_balance.append(current.amount)
                continue
            expected_current_balance = Decimal(str(previous_balance_row.running_balance)) - amounts_since_balance
        else:
            amounts_since_balance += Decimal(str(current.amount))
            movements_since_balance.append(current.amount)
            if current.running_balance is None:
                continue
            expected_current_balance = Decimal(str(previous_balance_row.running_balance)) + amounts_since_balance

        checked_count += 1
        if differs(current.running_balance, expected_current_balance):
            failed_count += 1
            if "balance_consistency_failed" not in current.warnings:
                current.warnings.append("balance_consistency_failed")
            current.balance_check = make_balance_check(reference_balance=previous_balance_row.running_balance,
                movements=movements_since_balance, expected_balance=expected_current_balance,
                reported_balance=current.running_balance, descending=descending, reference=previous_balance_row)
        previous_balance_row = current
        amounts_since_balance = Decimal(str(current.amount)) if descending else Decimal(0)
        movements_since_balance = [current.amount] if descending else []

    return checked_count, failed_count
