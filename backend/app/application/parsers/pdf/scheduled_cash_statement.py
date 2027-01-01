"""Separate explicitly scheduled sections from signed, single-value cash rows."""

import re
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal

from app.application.normalization.pdf_amount_tokens import find_amount_tokens
from app.application.normalization.pdf_inline_amount_rules import extract_single_trailing_amount_match
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import extract_leading_date_candidate, is_amount_only_row, match_inline_row
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import scheduled_title, unsettled_heading
from app.application.parsers.pdf.grouped_pagination import _DETAIL, _POSTING, _inactive, attach_detail
from app.application.parsers.pdf.layout_specific.business_columns import business_section
from app.application.parsers.pdf.page_footers import page_footer_indexes
from app.application.parsers.pdf.statement_columns import (
    checked_value,
    has_statement_columns,
    posting_sign_agrees,
    printed_sign,
    single_sign,
)
from app.application.parsers.pdf.statement_review import document_period_unavailable, financial_mismatch
from app.application.parsers.pdf.statement_row_context import check_available_daily_intervals, labelled_row_period
from app.application.parsers.pdf.statement_year import SAVINGS_TITLE, _posting_year, bind_statement_years
from app.application.parsers.pdf.verified_statements import DATE, VerifiedStatement, _row, day, fail
from app.application.parsers.posting_authority import PostingScope, unsettled_posting

_COLUMNS = re.compile(r"DATA(?: DO (?:MOVIMENTO|LANCAMENTO))? (?:HISTORICO|DESCRICAO|LANCAMENTO) VALOR(?: \(R\$\))?")
_POSITION = re.compile(rf"(?:SALDO DO DIA:? ({DATE})|({DATE}) SALDO DO DIA):? (.+)")
_SUMMARY = re.compile(r"(?:TOTAL (?:DE |DOS )?(?:AGENDAMENTOS|LANCAMENTOS FUTUROS|ENTRADAS|SAIDAS)|"
                      r"SALDO (?:DISPONIVEL|PROJETADO|ANTERIOR|INICIAL|FINAL))")
_ACCOUNT = re.compile(r"(?:AGENCIA:? *([\d.-]+) )?CONTA(?: CORRENTE)?:? *([\d.-]+)")
_OPENING = re.compile(r"SALDO (?:ANTERIOR|INICIAL):? (.+)")
_BOUNDARY = re.compile(r"\b(?:DATA|SALDO|SUBTOTAL|TOTAL|PAGINA|EXTRATO|CONTA|AGENCIA|PERIODO|"
                       r"LANCAMENTOS|MOVIMENTACOES|TRANSACOES|OPERACOES|RESUMO|STATUS)\b")
_UNCERTAIN = ("Não foi possível separar os agendamentos das movimentações efetivadas. "
              "Confira os títulos das seções, as datas e os valores no extrato.")


def _complete_entry(line, rest, following):
    """A separate signed amount may close only one open memo on this page."""
    if find_amount_tokens(rest):
        return line, ()
    parts = [line]
    for _, (part, label) in following:
        if part.page_number != line.page_number:
            break
        parts.append(part)
        if is_amount_only_row(label):
            return replace(line, text=" ".join(p.text.strip() for p in parts)), tuple(
                (p.page_number, p.line_number) for p in parts)
        if (find_amount_tokens(label) or extract_leading_date_candidate(label) or _BOUNDARY.search(label)
                or _POSTING.match(label) or unsettled_heading(label) or not re.fullmatch(r"[A-Z][A-Z .'-]*", label)):
            break
    fail(_UNCERTAIN)


def _signed_entry(line, match):
    amount = extract_single_trailing_amount_match(match["rest"])
    if not amount:
        fail(_UNCERTAIN)
    memo, token = amount.description, amount.amount_token.value
    if (not printed_sign(token) or not posting_sign_agrees(memo, token)
            or _inactive(upper(memo), "") or re.match(r"^(?:SALDO|TOTAL(?:$| DE | DO )|SUBTOTAL)\b", upper(memo))):
        fail(_UNCERTAIN)
    # Headerless coverage must not let the date parser fall back to the current year.
    date = parse_row_date(match["date"], fallback_year=line.statement_year or _posting_year(match["date"], None))
    return _row(line.page_number, line.line_number, date, memo, checked_value(token, line.page_number))


def scheduled_cash_statement(lines, *, inferred_profile):
    """Scope before year binding. A scheduled date can be outside the printed cash period."""
    if not any(scheduled_title(line.text) for line in lines) or has_statement_columns(lines):
        return None
    labels = [upper(line.text) for line in lines]
    if any(map(SAVINGS_TITLE.match, labels)) or not any(map(match_inline_row, labels)):
        return None
    columns = any(map(_COLUMNS.fullmatch, labels))
    posted = any(business_section(label, False, line.page_number) is False for line, label in zip(lines, labels, strict=True))
    if not (posted or columns) or (inferred_profile and not (posted and columns)):
        return None
    footers = page_footer_indexes(lines)
    selected, controls, details = [], defaultdict(list), defaultdict(list)
    pending = closed = False
    scope = PostingScope()
    account = anchor = None
    periods, openings, refs = set(), set(), {}
    source = enumerate(zip(lines, labels, strict=True))
    for index, (line, label) in source:
        if _DETAIL.fullmatch(label) and not find_amount_tokens(label):
            if not anchor or anchor.page_number != line.page_number:
                fail(_UNCERTAIN)
            if pending:
                scope.extend_omission(line.text)
            else:
                details[anchor].append(line)
            continue
        scope.finish_omission()
        anchor = None
        if index in footers or _COLUMNS.fullmatch(label):
            continue
        section = True if scheduled_title(label) else business_section(label, False, line.page_number)
        if section is not None:
            pending, closed = section, False
            scope.transition(label, excluded=section)
            continue
        if owner := _ACCOUNT.fullmatch(label):
            if (pending or account) and account != owner.groups():
                fail("O extrato indica contas diferentes. Confira a conta de cada movimentação.")
            account = owner.groups()
            selected.append(line)
            continue
        if label.startswith("PERIODO") and not find_amount_tokens(label):
            if pending and label not in periods:
                fail(_UNCERTAIN)
            periods.add(label)
            selected.append(line)
            continue
        if position := _POSITION.fullmatch(label):
            if pending or not single_sign(position[3]):
                fail(_UNCERTAIN)
            value = checked_value(position[3], line.page_number)
            controls[day(position[1] or position[2])].append(Decimal(str(value)))
            continue
        if not pending and (initial := _OPENING.fullmatch(label)):
            if not single_sign(initial[1]):
                fail(_UNCERTAIN)
            openings.add(Decimal(str(checked_value(initial[1], line.page_number))))
            continue
        if (summary := extract_single_trailing_amount_match(label)) and _SUMMARY.fullmatch(summary.description.rstrip(":")):
            closed = pending
            continue
        if match := match_inline_row(line.text.strip()):
            if closed:
                fail(_UNCERTAIN)
            line, fragments = _complete_entry(line, match["rest"], source)
            if pending:
                amount = extract_single_trailing_amount_match(match_inline_row(line.text.strip())["rest"])
                if not amount:
                    fail(_UNCERTAIN)
                scope.start_omission(amount.description)
            else:
                selected.append(line)
                if fragments:
                    refs[line] = fragments
            anchor = line
            continue
        if label in {"EXTRATO BANCARIO", "EXTRATO DE CONTA CORRENTE", "EXTRATO CONTA CORRENTE"} and line.line_number == 1:
            selected.append(line)
            continue
        if pending or find_amount_tokens(label) or extract_leading_date_candidate(label) or (selected and scope.metrics()):
            fail(_UNCERTAIN)
    scope.finish_omission()
    if not scope.metrics():
        return None

    rows = []
    layout = "generic_statement_ptbr"
    for original, line in zip(selected, bind_statement_years(selected, layout), strict=True):
        if match := match_inline_row(line.text.strip()):
            rows.append(_signed_entry(line, match))
            if original in refs:
                rows[-1] = replace(rows[-1], source_line_refs=refs[original])
            for detail in details[original]:
                attach_detail(rows, line, detail)
            if unsettled_posting(rows[-1].transaction.description):
                fail(f"Não foi possível confirmar se houve débito ou crédito na página {line.page_number}. "
                     "Confira a situação da operação no extrato.")
    if not rows:
        fail(_UNCERTAIN)
    period = labelled_row_period("\n".join(periods))
    if not period[0]:
        document_period_unavailable()
    # These observations check day-to-day deltas, not individual running balances
    # or the bounds of the account statement. Keep the printed posting order.
    _, checks = check_available_daily_intervals(rows, controls)
    if len(openings) > 1:
        financial_mismatch()
    opening = next(iter(openings)) if len(openings) == 1 else None
    if opening is not None and controls:
        first = min(controls)
        expected = opening + sum(Decimal(str(row.transaction.amount)) for row in rows if row.transaction.date <= first)
        if any(value != expected for value in controls[first]):
            financial_mismatch()
        checks += 1
    return VerifiedStatement(rows, layout, opening, None, **scope.metrics(),
                             printed_balance_checks=checks, balance_bounds_unavailable=opening is None,
                             balances_are_printed=opening is not None,
                             document_period=period if period[0] else None)
