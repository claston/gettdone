"""Explicit financial columns and daily controls, independent of history keywords."""

import re
from dataclasses import replace
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.native_table_source import split_native_columns
from app.application.parsers.pdf.row_geometry import nearest_row
from app.application.parsers.pdf.sicoob_cash_controls import is_blocked_cheque_history
from app.application.parsers.pdf.sicoob_sections import check_reference_witnesses, future_count, has_future_heading, reference
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.statement_row_context import (
    check_available_daily_intervals,
    chronological_rows,
    contextual_row_date,
    labelled_row_period,
    validate_idle_day_controls,
)
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, _row, fail, money

_AMOUNT = re.compile(rf"([+-]?)\s*(?:R\$\s*)?([+-]?)({NUMBER})\s*([CD])?", re.I)
_BALANCE_CONTROL = re.compile(r"^SALDO(?:$| (?:ANTERIOR|INICIAL|FINAL|ATUAL|DO DIA|DIA|DISPONIVEL|EM C/C)\b)")


def reviewed_cash_kind(text):
    text = upper(text)
    if "GERENCIADOR.CAIXA.GOV.BR/EMPRESA/DASHBOARD/EXTRATO/HISTORICO-ENRIQUECIDO" in text:
        return "caixa_enriched"
    if all(s in text for s in ("PAGME PAGAMENTOS", "CONTAPAG", "LANCAMENTO (R$)")):
        return "pagme"
    if "APLICATIVO SANTANDER EMPRESAS" in text and "VOCE ALCANCOU" not in text and "SALDO (R$)" in text:
        return "santander_app"
    if all(s in text for s in ("PLATAFORMA DE SERVICOS FINANCEIROS DO SICOOB", "COOPERATIVA:", "R$", "SALDO DO DIA")):
        return "sicoob_modern"
    return None


def supports_reviewed_cash_columns(source, kind):
    if kind != "sicoob_modern":
        return True
    from app.application.parsers.pdf.native_table_source import native_header_columns

    columns = native_header_columns(source.pages[0], ("DATA", "DOCUMENTO", "HISTORICO", "VALOR"))
    return bool(
        columns
        and columns["DATA"] < columns["DOCUMENTO"] < columns["HISTORICO"] < columns["VALOR"]
        and columns["DOCUMENTO"] < 0.18
        and 0.18 < columns["HISTORICO"] < 0.3
        and columns["VALOR"] > 0.8
    )


def _amount(cell):
    match = _AMOUNT.fullmatch(cell.text.strip())
    if not match or match[1] and match[2] or match[4] and (match[1] or match[2]):
        fail("Um valor da coluna financeira contém dígitos ou sinais ambíguos.")
    return money(match[3]) * (-1 if "-" in (match[1], match[2]) or upper(match[4] or "") == "D" else 1)


def _sicoob_marked_value(cell, markers):
    if not markers:
        return cell
    if len(markers) != 1 or not re.fullmatch(rf"(?:R\$\s*)?{NUMBER}", cell.text.strip()):
        fail("Uma linha Sicoob possui marcadores financeiros conflitantes.")
    return replace(cell, text=cell.text.strip()+markers[0].text)


def parse_reviewed_cash(source, kind):
    if kind == "santander_app":
        from app.application.parsers.pdf.santander_compact import parse_compact_rows

        compact = parse_compact_rows(source)
        if compact is not None:
            return compact
    history_left, value_left, balance_left, date_right = {
        "caixa_enriched": (0.24, 0.61, 0.79, 0.12),
        "pagme": (0.36, 0.68, 0.81, 0.13),
        "santander_app": (0.14, 0.68, 0.84, 0.13),
        "sicoob_modern": (0.21, 0.80, None, 0.105),
    }[kind]
    cash_pages = source.pages
    if kind == "sicoob_modern" and has_future_heading(source.pages[-1]):
        cash_pages = source.pages[:-1]
    text = "\n".join(line.text for p in cash_pages for line in p.lines)
    years = set(re.findall(r"(?:0[1-9]|[12]\d|3[01])/\d{2}/(\d{4})", text))
    year = years.pop() if len(years) == 1 else None
    period = labelled_row_period(text) if kind == "sicoob_modern" else (None, None)
    if kind == "sicoob_modern":
        # A lone expiry/issue year cannot replace a missing statement period.
        # Full transaction dates remain readable without optional coverage.
        year = None
    opening_position, row_positions = None, []
    opening_date_token, opening_checks = None, 0
    rows, opening, controls, coverage = [], None, [], 0
    non_cash = scheduled = 0
    all_brl = kind == "sicoob_modern"
    ended = False
    for original in source.pages:
        if kind == "sicoob_modern" and has_future_heading(original):
            if not rows or ended or original is not source.pages[-1] or opening is None:
                fail("Não foi possível confirmar onde terminam os lançamentos da conta e começam os agendamentos.")
            scheduled = future_count(original)
            continue
        if ended:
            if kind == 'sicoob_modern':
                remainder = upper(' '.join(line.text for line in original.lines))
                if all(word in remainder for word in ('DATA', 'DOCUMENTO', 'HISTORICO', 'VALOR')):
                    fail('Há outra tabela Sicoob após o resumo; não é possível confirmar a cobertura de todos os lançamentos.')
                continue
            break
        boundaries = [date_right, history_left, value_left, *([balance_left] if balance_left else [])]
        page = split_native_columns(original, boundaries)
        headers = [
            line.bbox["top"]
            for line in page.lines
            if line.bbox and upper(line.text) in {"VALOR", "VALOR (R$)", "LANCAMENTO (R$)"} and line.bbox["left"] > value_left - 0.04
        ]
        low = min(headers) + 0.01 if headers else 0
        stops = [line.bbox["top"] for line in original.lines if line.bbox and (
            upper(line.text) in {"RESUMO", "TOTALIZADORES"}
            or kind == "santander_app" and upper(line.text).startswith(("ENTENDA A COMPOSICAO", "SALDO DE CONTAMAX")))]
        stop = min(stops, default=0.97)
        ended = bool(stops)
        body = [line for line in page.lines if line.bbox and low <= line.bbox["top"] < stop]
        # Printed opening often precedes the first table header.
        for label in page.lines:
            if "SALDO ANTERIOR" in upper(label.text):
                matches = [
                    line
                    for line in page.lines
                    if line.bbox
                    and line.bbox["left"] > value_left
                    and abs(line.bbox["top"] - label.bbox["top"]) < 0.006
                    and _AMOUNT.fullmatch(line.text.strip())
                ]
                if len(matches) == 1:
                    value = _amount(matches[0])
                    if opening is not None and opening != value:
                        fail("Há saldos anteriores conflitantes no mesmo extrato.")
                    opening = value
        anchors = sorted(
            [line for line in body if line.bbox["left"] < date_right and re.fullmatch(r"\d{2}/\d{2}(?:/\d{4})?", line.text)],
            key=lambda line: line.bbox["top"],
        )
        cash = [line for line in body if line.bbox['left'] >= value_left
                and (re.search(r'\d,\d', line.text) or kind == 'sicoob_modern' and 'R$' in line.text)]
        if kind == 'sicoob_modern':
            unreadable_dates = [line for line in body if line.bbox['left'] < date_right
                                and re.fullmatch(r'\S{2}/\S{2}(?:/\S{4})?', line.text) and line not in anchors]
            if unreadable_dates or any(nearest_row(line, anchors) is None for line in cash):
                fail('Há valores ou datas sem associação a um lançamento na tabela Sicoob; confira todas as páginas.')
        if not anchors:
            continue
        if kind == 'sicoob_modern' and rows:
            continuation = [line for line in body if history_left <= line.bbox['left'] < value_left
                            and line.bbox['top'] < anchors[0].bbox['top'] - .004]
            if continuation:
                previous = rows[-1]
                evidence = _source(previous, page, continuation)
                rows[-1] = replace(previous, transaction=replace(previous.transaction,
                    description=previous.transaction.description + ' ' + ' '.join(line.text for line in continuation)),
                    source_regions=(*previous.source_regions, *evidence.source_regions),
                    source_line_refs=(*previous.source_line_refs, *evidence.source_line_refs))
        references_on_page = []
        for index, anchor in enumerate(anchors):
            cells = [line for line in cash if nearest_row(line, anchors) is anchor]
            values = [line for line in cells if balance_left is None or line.bbox["left"] < balance_left]
            balances = [line for line in cells if balance_left is not None and line.bbox["left"] >= balance_left]
            if kind == "sicoob_modern":
                markers = [line for line in body if line.bbox["left"] >= value_left
                           and line.text in {"*", "C", "D"} and nearest_row(line, anchors) is anchor]
                cells.extend(markers)
                if len(values) == 1:
                    values = [_sicoob_marked_value(values[0], markers)]
            high = (anchor.bbox["top"] + anchors[index + 1].bbox["top"]) / 2 if index + 1 < len(anchors) else stop
            lower = (anchors[index - 1].bbox["top"] + anchor.bbox["top"]) / 2 if index else anchor.bbox["top"] - 0.015
            history = [line for line in body if history_left <= line.bbox["left"] < value_left and lower <= line.bbox["top"] < high]
            # Complements belong to the current physical row until the next date,
            # whereas Santander/Pagme wrapped text can start just above its date.
            if kind in {"caixa_enriched", "sicoob_modern"}:
                high = anchors[index + 1].bbox["top"] - 0.004 if index + 1 < len(anchors) else stop
                history = [
                    line
                    for line in body
                    if history_left <= line.bbox["left"] < value_left and anchor.bbox["top"] - 0.004 <= line.bbox["top"] < high
                ]
            description = " ".join(line.text for line in sorted(history, key=lambda line: (line.bbox["top"], line.bbox["left"])))
            label = upper(description)
            if label.startswith(("SALDO BLOQUEADO", "SALDO BLOQUEIO JUDICIAL")):
                # Blocked deposits are a separate balance, never available cash.
                continue
            # A history mentioning a balance can still be a movement. Require
            # independent value/balance cells; real control labels remain strict.
            balance_movement = (balance_left is not None and len(values) == len(balances) == 1
                                and not _BALANCE_CONTROL.match(label))
            if label.startswith("SALDO") and not balance_movement:
                control = balances if balance_left is not None else values
                if len(control) != 1 or balance_left is not None and values:
                    fail("Uma linha de saldo possui colunas financeiras ambíguas.")
                value = _amount(control[0])
                if "ANTERIOR" in label:
                    opening = value
                    opening_position = (page.page_number, index)
                    opening_date_token = anchor.text
                elif (kind == "sicoob_modern" and not rows and opening is not None
                      and label == "SALDO DO DIA" and anchor.text == opening_date_token):
                    # This is a second observation of the printed opening,
                    # often dated before the selected period. No movement year
                    # needs to be invented to compare the two cash controls.
                    if value != opening:
                        financial_mismatch()
                    opening_checks += 1
                else:
                    controls.append(
                        (
                            contextual_row_date(anchor.text, period, year)
                            if kind == "sicoob_modern" or year or len(anchor.text) == 10
                            else None,
                            value,
                        )
                    )
                continue
            if len(values) != 1 or balance_left is not None and len(balances) != 1 or not description:
                fail("Um movimento está sem sua descrição, valor ou saldo impresso.")
            date = contextual_row_date(anchor.text, period, year)
            if kind == "sicoob_modern":
                primary = upper(history[0].text) if history else ""
                pending = re.fullmatch(rf"(?:R\$\s*)?{NUMBER}\s*\*", values[0].text.strip())
                if pending and is_blocked_cheque_history(primary):
                    non_cash += 1
                    continue
                explicit = _AMOUNT.fullmatch(values[0].text.strip())
                if not explicit or not any(explicit[index] for index in (1, 2, 4)):
                    fail("Um movimento Sicoob está sem sinal financeiro explícito.")
                if is_blocked_cheque_history(primary):
                    explicit = _AMOUNT.fullmatch(values[0].text.strip())
                    if not explicit or not any(explicit[index] for index in (1, 2, 4)):
                        fail("Um depósito Sicoob está sem marcador financeiro explícito.")
            all_brl = all_brl and "R$" in values[0].text
            coverage += 1
            row_positions.append((page.page_number, index))
            references = [line for line in body if kind == 'sicoob_modern'
                          and date_right <= line.bbox['left'] < history_left
                          and abs(line.bbox['top'] - anchor.bbox['top']) < .004]
            document = reference(references, anchors, anchor)
            references_on_page.append(references)
            rows.append(
                _source(
                    _row(
                        page.page_number,
                        anchor.line_index,
                        date,
                        description,
                        _amount(values[0]),
                        _amount(balances[0]) if balances else None,
                        reference=document,
                    ),
                    page,
                    [anchor, *references, *history, *cells],
                )
            )
            if len(references) > 1:
                rows[-1] = replace(rows[-1], warnings=[*rows[-1].warnings, "manual_review_recommended"])
        check_reference_witnesses(references_on_page)
    if not rows:
        fail()
    if kind == "sicoob_modern":
        rows = chronological_rows(rows, opening_position=opening_position, first_row_position=row_positions[0])
    elif kind == "santander_app":
        rows.reverse()
    if any(a.transaction.date > b.transaction.date for a, b in zip(rows, rows[1:])):
        fail("A ordem de datas da tabela não pode ser confirmada.")
    inferred = opening is None
    if inferred and kind == 'sicoob_modern' and rows[0].running_balance is None:
        daily = {}
        for date, value in controls:
            daily.setdefault(date, []).append(value)
        rows, checks = check_available_daily_intervals(rows, daily)
        return VerifiedStatement(rows, f'{kind}_printed_cash_columns_v1', None, None,
            balance_bounds_unavailable=True, candidate_rows=coverage,
            printed_balance_checks=checks, non_cash_entries=non_cash)
    if inferred:
        if rows[0].running_balance is None:
            fail("O saldo anterior não pode ser identificado no documento.")
        opening = Decimal(str(rows[0].running_balance)) - Decimal(str(rows[0].transaction.amount))
    running, checks = opening, opening_checks
    daily = {}
    for date, value in controls:
        if kind == "sicoob_modern":
            daily.setdefault(date, []).append(value)
        else:
            daily[date] = [value]
    if kind == "sicoob_modern":
        checks += validate_idle_day_controls(rows, opening, daily)
    for index, row in enumerate(rows):
        running += Decimal(str(row.transaction.amount))
        if row.running_balance is not None:
            if running != Decimal(str(row.running_balance)):
                financial_mismatch()
            checks += 1
        end_day = index + 1 == len(rows) or rows[index + 1].transaction.date != row.transaction.date
        if end_day and row.transaction.date in daily:
            values = daily[row.transaction.date]
            if any(running != value for value in values):
                financial_mismatch()
            rows[index] = replace(row, running_balance=float(values[0]) if len(set(values)) == 1 else None)
            checks += len(values)
    # Opening comparisons and earlier checkpoints do not independently cover
    # the tail. Only a closing-day (or later idle-day) control can certify it.
    closing_control_available = kind != "sicoob_modern" or any(
        date >= rows[-1].transaction.date for date in daily
    )
    return VerifiedStatement(
        rows,
        f"{kind}_printed_cash_columns_v1",
        opening,
        running if closing_control_available else None,
        opening_inferred_from="posting" if inferred else None,
        candidate_rows=coverage,
        printed_balance_checks=checks,
        non_cash_entries=non_cash,
        scheduled_entries_excluded=scheduled,
        document_period=period if all(period) and all(period[0] <= row.transaction.date <= period[1] for row in rows) else None,
        posting_currency="BRL" if all_brl else None,
        balance_bounds_unavailable=not closing_control_available,
    )
