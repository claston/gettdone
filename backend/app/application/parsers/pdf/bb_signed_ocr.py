"""BB's five-column signed ledger, including vertically centered OCR cells."""

import re
from dataclasses import replace

from app.application.errors import OcrFinancialAmbiguityError
from app.application.normalization.explicit_signed_money import parse_parenthesized_signed_money
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.followup_ocr import _headers, _source
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import VerifiedStatement, _row, day, fail

LAYOUT = "banco_do_brasil_extrato_conta_corrente_lancamentos_v1"
MESSAGE = "Não foi possível separar uma data, um valor ou seu sinal no extrato Banco do Brasil. Confira o documento original."
_COLUMNS = ("DIA", "LOTE", "DOCUMENTO", "HISTORICO", "VALOR")
_DATE = re.compile(r"(\d{2}/\d{2}/(?:\d{4}|20\d))(?:\s+(SALDO\s*ANTERIOR))?")
_SIGN = re.compile(r"\(\s*[+-]\s*\)")
_DATED_AMOUNT = re.compile(r"^\s*\d{2}/\d{2}(?:/\d{2,4})?\s+.+\d[,.]\d{2}\b")


def _ledger_cells(page, columns):
    lines = sorted((line for line in page.lines if line.bbox), key=lambda line: (line.bbox["top"], line.bbox["left"]))
    # Never let a repeated header move the start below an earlier entry.
    first = next((line.bbox["top"] for line in lines if _DATE.fullmatch(upper(line.text))
                  or _SIGN.search(line.text)), 1)
    headers = [line for line in lines if upper(line.text) in _COLUMNS
               and abs(line.bbox["left"] - columns[upper(line.text)]) < .02]
    top = max((line.bbox["top"] for line in headers if line.bbox["top"] < first), default=0)
    lines = [line for line in lines if line not in headers and line.bbox["top"] > top + .005]
    value_left = (columns["HISTORICO"] + columns["VALOR"]) / 2
    dates = [line for line in lines if line.bbox["left"] < columns["LOTE"] - .02
             and _DATE.fullmatch(upper(line.text))]
    amounts = [line for line in lines if line.bbox["left"] >= value_left and re.search(r"\d[,.]\d", line.text)
               and (_SIGN.search(line.text) or not re.search(r"[A-Za-z]", line.text))]
    # An unplaced signed cell is financial evidence even without a legible date.
    signed = {line.id for line in page.lines if _SIGN.search(line.text) and re.search(r"\d[,.]\d", line.text)}
    if signed.difference(line.id for line in amounts) or any(_DATED_AMOUNT.match(line.text) for line in page.lines):
        raise OcrFinancialAmbiguityError(MESSAGE)
    if not dates and not signed and not (amounts and headers):
        return None  # Blank page or non-ledger material.
    if not dates or not amounts:
        raise OcrFinancialAmbiguityError(MESSAGE)
    return lines, dates, amounts, value_left, top


def _block(rows, opening, closing, closing_date, checks, mismatch):
    if not rows:
        fail(MESSAGE)
    if mismatch:
        rows[0] = replace(rows[0], warnings=list(dict.fromkeys([
            *rows[0].warnings, "manual_review_recommended", "financial_validation_failed",
        ])))
    bounds_unavailable = opening is None or closing is None
    if bounds_unavailable:
        rows[0] = replace(rows[0], warnings=list(dict.fromkeys([
            *rows[0].warnings, "manual_review_recommended", "balance_bounds_unavailable",
        ])))
    return VerifiedStatement(rows, LAYOUT, opening, closing, printed_balance_checks=checks,
                             balance_bounds_unavailable=bounds_unavailable, closing_date=closing_date,
                             validation_failed=mismatch)


def parse_bb_signed_ocr(extraction):
    joined = upper(" ".join(line.text for page in extraction.pages for line in page.lines))
    if "EXTRATO DE CONTA CORRENTE" not in joined or not re.search(r"\([+-]\)", joined):
        return None
    columns = _headers(extraction.pages[0], _COLUMNS)
    if not columns:
        return None
    years = set(re.findall(r"\b\d{2}/\d{2}/(20\d{2})\b", joined))
    opening = running = closing = current = None
    closing_date = None
    checks = 0
    mismatch = False
    blocks = []
    rows = []
    base = columns
    for page in extraction.pages:
        columns = _headers(page, _COLUMNS) or base
        ledger = _ledger_cells(page, columns)
        if ledger is None:
            continue
        lines, dates, amounts, value_left, top = ledger
        used_dates = set()
        for index, value in enumerate(amounts):
            amount = parse_parenthesized_signed_money(value.text)
            if amount is None:
                # Keep every financial candidate in its physical row. An
                # unreadable token must not disappear and merge two dates.
                raise OcrFinancialAmbiguityError(MESSAGE)
            y = value.bbox["top"]
            lower = (amounts[index - 1].bbox["top"] + y) / 2 if index else top + .005
            upper_y = (amounts[index + 1].bbox["top"] + y) / 2 if index + 1 < len(amounts) else min(1, y + .025)
            cells = [line for line in lines if lower <= line.bbox["top"] < upper_y]
            anchors = [line for line in dates if line in cells]
            if len(anchors) != 1:
                raise OcrFinancialAmbiguityError(MESSAGE)
            anchor = anchors[0]
            used_dates.add(anchor.id)
            history = [line for line in cells if columns["HISTORICO"] - .02 <= line.bbox["left"] < value_left]
            date_text, inline = _DATE.fullmatch(upper(anchor.text)).groups()
            label = " ".join(line.text.strip() for line in history)
            if inline:
                label = f"{inline} {label}".strip()
            compact = upper(label).replace(" ", "")
            if any(word.id in value.word_ids and word.text_type == "HANDWRITING" for word in page.words):
                raise OcrFinancialAmbiguityError(MESSAGE)
            is_control = "SALDOANTERIOR" in compact or "SALDODODIA" in compact or compact in {"SALDO", "SALDOATUAL"}
            original_date = date_text
            if re.fullmatch(r"\d{2}/\d{2}/20\d", date_text):
                if len(years) != 1 or not next(iter(years)).startswith(date_text[-3:]):
                    raise OcrFinancialAmbiguityError(MESSAGE)
                date_text = date_text[:6] + next(iter(years))
            if date_text == "00/00/0000":
                if not is_control or current is None:
                    fail(MESSAGE)
            else:
                current = day(date_text)
            if "SALDOANTERIOR" in compact:
                if rows:
                    blocks.append((_block(rows, opening, closing, closing_date, checks, mismatch), None))
                    rows, checks, mismatch = [], 0, False
                    closing = closing_date = None
                elif opening is not None:
                    fail(MESSAGE)
                opening = running = amount
                continue
            if is_control:
                if not rows:
                    fail(MESSAGE)
                if running is not None:
                    if running != amount:
                        financial_mismatch()
                        mismatch = True
                    checks += 1
                else:
                    # The first printed checkpoint anchors subsequent movements;
                    # it cannot validate or reconstruct an absent opening balance.
                    running = amount
                rows[-1] = replace(rows[-1], running_balance=float(amount),
                    source_line_refs=(*rows[-1].source_line_refs, (page.page_number, value.line_index)))
                if compact in {"SALDO", "SALDOATUAL"}:
                    closing = amount
                    closing_date = current if date_text == original_date and date_text != "00/00/0000" else None
                continue
            # Without a new opening the prior close is only a checkpoint.
            closing = closing_date = None
            if not label or rows and current < rows[-1].transaction.date:
                fail(MESSAGE)
            references = [line.text.strip() for line in cells
                          if columns["DOCUMENTO"] - .02 <= line.bbox["left"] < columns["HISTORICO"] - .02
                          and re.fullmatch(r"[\d.]+", line.text.strip())]
            if len(references) > 1:
                raise OcrFinancialAmbiguityError(MESSAGE)
            if running is not None:
                running += amount
            rows.append(_source(_row(page.page_number, anchor.line_index, current, label, amount,
                                     reference=references[0] if references else None), page, cells))
            if date_text != original_date:
                rows[-1] = replace(rows[-1], warnings=["manual_review_recommended", "ocr_date_year_completed"])
        if any(line.id not in used_dates for line in dates):
            raise OcrFinancialAmbiguityError(MESSAGE)
    last = _block(rows, opening, closing, closing_date, checks, mismatch)
    if not blocks:
        return last
    blocks.append((last, None))
    return VerifiedStatement([], LAYOUT, None, None, blocks=blocks)
