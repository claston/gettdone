"""Read native monthly Itaú columns and validate cash separately from automatic investments."""
import re
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.pdf_amount_tokens import parse_pdf_amount
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.layout_specific.shared import build_parsed_transaction
from app.application.parsers.pdf.models import _ParsedTransaction
from app.application.parsers.pdf.native_unicred_grid import _PDFIUM_LOCK, _find_boxes, _TextBox
from app.application.parsers.pdf.statement_blocks import document_period
from app.application.parsers.pdf.statement_review import document_period_unavailable
from app.application.source_regions import SourceRegion

LAYOUT = "itau_empresas_extrato_mensal_conta_corrente_aplicacoes_automaticas_v1"
PARSER = "layout_specific_itau_monthly_native"
_MONEY = re.compile(r"(?<![\d,.])[+\-]?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}-?(?![\d,.])")
_DATE = re.compile(r"(?<!\d)\d{2}/\d{2}(?:/\d{2,4})?(?!\d)")
_COUNTER = re.compile(r"(\d{3})\|(\d{3})(?!\d)")
_MESSAGE = "Não foi possível conferir todas as colunas, os saldos e as aplicações automáticas do extrato mensal Itaú."


def _fail():
    raise PdfFinancialValidationError(_MESSAGE)


def _money(text):
    return Decimal(str(parse_pdf_amount(text)))


def _boxes(textpage, characters, pattern):
    boxes = []
    for match in pattern.finditer(characters):
        rects = [textpage.get_charbox(index) for index in range(match.start(), match.end())]
        boxes.append(_TextBox(match[0], min(r[0] for r in rects), min(r[1] for r in rects),
                              max(r[2] for r in rects), max(r[3] for r in rects)))
    return boxes


def _columns(tp):
    labels = ("data", "descrição", "entradas R$", "saídas R$", "saldo")
    for day in _find_boxes(tp, labels[0]):
        result = [day]
        for label in labels[1:]:
            result.append(next((box for box in _find_boxes(tp, label)
                                if abs(box.bottom - day.bottom) < 3 and box.left > result[-1].left), None))
            if result[-1] is None:
                break
        if len(result) == 5 and result[-1] is not None:
            return result
    return None


def _summary(tp, money, columns):
    dates = sorted((box for box in _find_boxes(tp, "saldo em") if box.bottom > columns[0].top), key=lambda box: box.left)
    if len(dates) != 2:
        _fail()
    amounts, days = [], []
    for index, label in enumerate(dates):
        right = dates[index + 1].left - 2 if index == 0 else 10000
        nearby = [box for box in money if label.left - 5 <= box.left < right and -25 <= box.bottom - label.bottom <= 3]
        if not nearby:
            _fail()
        amounts.append(_money(min(nearby, key=lambda box: abs(box.bottom - label.bottom)).text))
        raw = tp.get_text_bounded(label.left - 1, label.bottom - 2, right, label.top + 2)
        match = re.search(r"\d{2}/\d{2}/\d{2,4}", raw)
        if match is None:
            _fail()
        try:
            days.append(datetime.strptime(match[0], "%d/%m/%y" if len(match[0]) == 8 else "%d/%m/%Y").date())
        except ValueError as exc:
            raise PdfFinancialValidationError(_MESSAGE) from exc
    labels = []
    for text in ("entradas (créditos)", "saídas (débitos)"):
        candidates = [box for box in _find_boxes(tp, text) if box.bottom > columns[0].top]
        if not candidates:
            _fail()
        labels.append(max(candidates, key=lambda box: box.bottom))
    totals = []
    for index, label in enumerate(labels):
        bottom = labels[index + 1].top if index == 0 else columns[0].top
        candidates = [box for box in money if box.left >= label.left - 2 and bottom < box.bottom <= label.top]
        if not candidates:
            _fail()
        totals.append(_money(min(candidates, key=lambda box: box.bottom).text))
    opening, ending = amounts
    incoming, outgoing = totals
    if days[0] >= days[1]:
        _fail()
    return days[0], days[1], opening, ending, incoming, outgoing


@dataclass
class NativeMonthlyLedger:
    rows: list[_ParsedTransaction]
    source_pages: tuple[str, ...]
    opening: Decimal
    closing: Decimal
    validation_failed: bool = False
    posting_currency: str | None = None
    period: tuple[str, str] | None = None


def parse_native_itau_monthly(raw: bytes, page_texts: list[str]) -> NativeMonthlyLedger | None:
    normalized = normalize_upper_text(page_texts[0]) if page_texts else ""
    if "CONTA CORRENTE E APLICACOES AUTOMATICAS" not in normalized or not _COUNTER.search(normalized):
        return None
    import pypdfium2 as pdfium

    rows, source_pages, investment_checks = [], [], []
    accounts = set()
    summary = None
    current_day = None
    printed_closing = None
    automatic_totals = None
    finished = False
    previous_columns = None
    cash_checks = []
    consolidated_checks = []
    scope_conflict = False
    with _PDFIUM_LOCK, pdfium.PdfDocument(raw) as document:
        for page_index in range(len(document)):
            with closing(document[page_index]) as page, closing(page.get_textpage()) as tp:
                if page.get_rotation():
                    _fail()
                characters = "".join(chr(pdfium.raw.FPDFText_GetUnicode(tp, index)) for index in range(tp.count_chars()))
                source_pages.append(characters)
                accounts.update(re.findall(r"\bAG\s*(\d{3,5})\s*CC\s*([\d-]+)", normalize_upper_text(characters)))
                if len(accounts) > 1:
                    _fail()
                columns = _columns(tp)
                continued = columns is None and previous_columns is not None
                if continued:
                    columns = previous_columns
                if columns is None:
                    # Some monthly editions put the consolidated cover before
                    # the cash table. Its category totals are not movements.
                    if (page_index == 0 and "SALDO CONSOLIDADO" in normalize_upper_text(characters)
                            and "CONTA CORRENTE | MOVIMENTACAO" not in normalize_upper_text(characters)
                            and not re.search(r"(?m)^\s*\d{2}/\d{2}\s+", characters)):
                        continue
                    _fail()
                previous_columns = columns
                money = _boxes(tp, characters, _MONEY)
                if summary is None:
                    summary = _summary(tp, money, columns)
                day_col, history, credit, debit, balance = columns
                boundaries = (credit.right + debit.left) / 2, (debit.right + balance.left) / 2
                ceiling = page.get_height() if continued else day_col.bottom
                # A heading has its own line. The automatic totalizer may be
                # indented as far as the history column, unlike appendix titles.
                def headings(pattern, right):
                    return [b for b in _boxes(tp, characters, re.compile(pattern, re.I))
                            if b.left < right and b.top < ceiling
                            and not any(abs(v.bottom-b.bottom) < 3 and v.left >= credit.left-2 for v in money)]

                totalizers = headings(r"totalizador de aplicações automáticas", history.left + 2)
                appendices = headings(r"Conta Corrente\s*\|\s*(?:D[eé]bitos autom[aá]ticos|Aplica[cç][oõ]es autom[aá]ticas)"
                                      r"|(?:\d+\.\s*)?Investimentos(?:\s*\||[ \t]*(?=\r|\n|$))", history.left - 2)
                limits = [box.top for box in totalizers + appendices]
                if totalizers:
                    label = max(totalizers, key=lambda box: box.bottom)
                    totals = sorted((box for box in money if label.bottom - 35 < box.bottom < label.bottom),
                                    key=lambda box: box.left)
                    if len(totals) != 2:
                        _fail()
                    automatic_totals = tuple(abs(_money(box.text)) for box in totals)
                end = max(limits) if limits else 0
                dates = [box for box in _boxes(tp, characters, _DATE)
                         if day_col.left - 2 <= box.left and box.right < history.left and end < box.bottom
                         and box.top < ceiling]
                values = [box for box in money if box.left >= credit.left - 2 and end < box.bottom < ceiling - 2]
                if continued and not dates and not values:
                    continue
                source_lines = []
                offset = 0
                for number, line in enumerate(characters.splitlines(keepends=True), 1):
                    first_char = next((index for index, char in enumerate(line) if not char.isspace()), None)
                    if first_char is not None:
                        left, bottom, _, top = tp.get_charbox(offset + first_char)
                        source_lines.append((number, " ".join(line.split()), bottom, left, top))
                    offset += len(line)
                groups = []
                for box in sorted(values, key=lambda box: -box.bottom):
                    if groups and abs(groups[-1][0].bottom - box.bottom) < 2:
                        groups[-1].append(box)
                    else:
                        groups.append([box])
                # Match wrapped lines once, in physical order, even if the PDF
                # content stream writes them before the corresponding amount.
                memo_lines = sorted((line for line in source_lines if abs(line[3]-history.left) < 3),
                                    key=lambda line: line[2])
                residual_dates = dates if continued or finished else None
                for index, cells in enumerate(groups):
                    anchor = cells[0]
                    description = " ".join(tp.get_text_bounded(history.left - 1, anchor.bottom - 2,
                        credit.left - 2, anchor.top + 2).split())
                    label = normalize_upper_text(description)
                    amounts = {}
                    for box in cells:
                        center = (box.left + box.right) / 2
                        role = "credit" if center < boundaries[0] else "debit" if center < boundaries[1] else "balance"
                        if role in amounts:
                            _fail()
                        amounts[role] = _money(box.text)
                    position = set(amounts) == {"balance"}
                    if position and label.startswith("SALDO ANTERIOR"):
                        if not rows and amounts["balance"] != summary[2]:
                            _fail()
                        position_days = [box.text for box in dates if abs(box.bottom-anchor.bottom) < 3]
                        if not rows and position_days and position_days != [summary[0].strftime("%d/%m")]:
                            scope_conflict = True
                        if rows:
                            consolidated_checks.append((len(rows), amounts["balance"]))
                            scope_conflict = True
                        # The position's date cannot date an undated first posting.
                        current_day = None
                        dates = [box for box in dates if box.bottom < anchor.bottom - 2]
                        continue
                    if position and label.startswith(("SALDO APLIC AUT MAIS", "POUP AUT - APLICACOES A PARTIR DE")):
                        investment_checks.append((len(rows), amounts.get("balance")))
                        continue
                    if position and label.startswith(("(-) SALDO A LIBERAR", "SALDO FINAL DISPONIVEL", "SALDO FINAL DEVEDOR")):
                        continue
                    if position and label.startswith("SALDO EM C/C"):
                        printed_closing = amounts["balance"]
                        cash_checks.append((len(rows), printed_closing))
                        continue
                    if position and label == "SALDO FINAL":
                        consolidated_checks.append((len(rows), amounts["balance"]))
                        finished = True
                        current_day = None
                        dates = [box for box in dates if box.bottom < anchor.bottom - 2]
                        if residual_dates is None:
                            residual_dates = dates
                        continue
                    if not label or len(set(amounts) & {"credit", "debit"}) != 1:
                        _fail()
                    eligible = [box for box in dates if box.bottom >= anchor.bottom - 2]
                    if eligible:
                        raw_day = min(eligible, key=lambda box: box.bottom).text
                        try:
                            month = int(raw_day.split("/")[1])
                            year = summary[1].year - (month > summary[1].month)
                            current_day = datetime.strptime(raw_day + f"/{year}", "%d/%m/%Y").date()
                        except ValueError as exc:
                            raise PdfFinancialValidationError(_MESSAGE) from exc
                    if current_day is None or not summary[0] <= current_day <= summary[1]:
                        _fail()
                    if "credit" in amounts and amounts["credit"] < 0:
                        _fail()
                    amount = amounts["credit"] if "credit" in amounts else -abs(amounts["debit"])
                    source = next((i for i, line, bottom, _, _ in source_lines
                                   if description in line and abs(bottom - anchor.bottom) < 3), None)
                    refs = [(page_index + 1, source)] if source else []
                    floor = groups[index+1][0].top if index+1 < len(groups) else end
                    memo_bottom = anchor.bottom
                    while memo_lines and memo_lines[-1][2] > floor:
                        number, line, bottom, _, top = memo_lines.pop()
                        if bottom >= anchor.bottom-3:
                            continue
                        if memo_bottom-top >= anchor.top-anchor.bottom:
                            break
                        description += " " + line
                        refs.append((page_index + 1, number))
                        memo_bottom = bottom
                    width, height = page.get_size()
                    region = SourceRegion(page_index + 1, history.left / width, (height - anchor.top - 2) / height,
                                          (max(box.right for box in cells) - history.left) / width,
                                          (anchor.top - memo_bottom + 4) / height)
                    rows.append(build_parsed_transaction(date=current_day.isoformat(), description=description,
                        amount=float(amount), running_balance=float(amounts["balance"]) if "balance" in amounts else None,
                        source_page=page_index + 1, source_line=source, has_explicit_amount_sign=True,
                        source_regions=[region], source_line_refs=tuple(refs)))
                # A date after an apparent closing cannot disappear when its
                # posting amount is missing. Opening/closing dates were consumed.
                for day in residual_dates or ():
                    if not any(abs(day.bottom-g[0].bottom) < 3 for g in groups):
                        _fail()
    if not rows or not finished or printed_closing is None:
        _fail()
    first = next((index for index, row in enumerate(rows) if row.running_balance is not None), None)
    if first is None:
        _fail()
    opening = Decimal(str(rows[first].running_balance)) - sum((Decimal(str(row.transaction.amount)) for row in rows[:first + 1]))
    validation_failed = summary[2] + summary[4] - summary[5] != summary[3]
    if automatic_totals is None:
        # Cash-only editions omit the automatic-investment section entirely.
        # Its absence is valid only when no such movement/position is inferred.
        if opening != summary[2] or any(normalize_upper_text(row.transaction.description).startswith(
                ("APL APLIC AUT MAIS", "RES APLIC AUT MAIS")) for row in rows):
            validation_failed = True
        automatic_totals = (Decimal(0), Decimal(0))
    cash, investment = opening, summary[2] - opening
    incoming = outgoing = Decimal(0)
    automatic_in = automatic_out = Decimal(0)
    checks = {}
    for index, value in investment_checks:
        if index in checks and checks[index] != value:
            validation_failed = True
        checks[index] = value
    if 0 in checks and checks[0] != investment:
        validation_failed = True
    cash_by_row = [cash]
    consolidated_by_row = [cash + investment]
    for index, row in enumerate(rows, 1):
        amount = Decimal(str(row.transaction.amount))
        cash += amount
        label = normalize_upper_text(row.transaction.description)
        automatic = label.startswith(("APL APLIC AUT MAIS", "RES APLIC AUT MAIS"))
        if automatic:
            investment -= amount
            automatic_in += max(amount, Decimal(0))
            automatic_out += max(-amount, Decimal(0))
        else:
            incoming += max(amount, Decimal(0))
            outgoing += max(-amount, Decimal(0))
        cash_by_row.append(cash)
        consolidated_by_row.append(cash + investment)
        if row.running_balance is not None and Decimal(str(row.running_balance)) != cash:
            validation_failed = True
        if index in checks and checks[index] != investment:
            validation_failed = True
    if (any(cash_by_row[i] != value for i, value in cash_checks)
            or any(consolidated_by_row[i] != value for i, value in consolidated_checks)):
        validation_failed = True
    if cash_checks[-1][0] < len(rows):
        # A previous position cannot stand in for the last posting.
        if rows[-1].running_balance is None:
            _fail()
        printed_closing = Decimal(str(rows[-1].running_balance))
    if (cash != printed_closing or investment + cash != summary[3]
            or (incoming, outgoing) != summary[4:] or (automatic_in, automatic_out) != automatic_totals):
        validation_failed = True
    ledger = NativeMonthlyLedger(rows, tuple(source_pages), opening, printed_closing, validation_failed)
    months = {m[1] for text in source_pages if (m := re.match(
        r"^EXTRATO MENSAL (?:ITAU )?AG \d{3,5} CC [\d-]+ ([A-Z]{3} 20\d{2}) \d{3}\|\d{3}\b",
        normalize_upper_text(text)))}
    if len(months) > 1:
        _fail()
    period = document_period(months.pop()) if months else None
    if scope_conflict or period and not period[0] <= summary[1].isoformat() <= period[1]:
        document_period_unavailable()
        period = None
    if rows[0].transaction.date == summary[0].isoformat():
        # Only the newly supported inclusive ledger gets new identity facts.
        # _columns verified R$ on both posting columns. A period requires a
        # monthly title, independently of the dates on the two positions.
        ledger.posting_currency = "BRL"
        ledger.period = period
    return ledger
