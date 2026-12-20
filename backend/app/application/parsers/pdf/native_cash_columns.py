"""Native Bradesco/Santander cash ledgers, delimited by their printed controls."""
import re
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal

from app.application.errors import OcrFinancialAmbiguityError
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.document_period import optional_document_period, unique_document_period
from app.application.parsers.pdf.layout_specific.santander_ocr import SANTANDER_OCR_LAYOUT, _period
from app.application.parsers.pdf.native_itau_monthly import _boxes
from app.application.parsers.pdf.native_unicred_grid import _PDFIUM_LOCK, _read_history, _TextBox
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.text_extraction import read_layout_native_pdf_page_texts
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, _row, fail, money
from app.application.pdf_document_segmentation import _statement_identity
from app.application.source_regions import SourceRegion

BRADESCO_UNIFIED = "bradesco_extrato_unificado_conta_corrente_native_v1"
BRADESCO_MOVEMENTS = "bradesco_extrato_movimentacao_periodo_native_v1"
BRADESCO_MONTHLY = "bradesco_net_empresa_extrato_mensal_por_periodo_v1"
_MONEY = re.compile(rf"(?<![\w.,])[+-]?{NUMBER}-?(?![\d,.])")
_DATE = re.compile(r"(?<!\d)\d{2}/\d{2}(?:/\d{2}(?:\d{2})?)?(?!\d)")
_MESSAGE = "Não foi possível conferir todas as colunas, os lançamentos e os totais da conta corrente. Envie o extrato original completo."


def _fail():
    fail(_MESSAGE)


def _kind(pages):
    text = upper("\n".join(pages))
    header = upper(pages[0]) if pages else ""
    compact = re.sub(r"\s+", "", text)
    if all(marker in compact for marker in ("EXTRATOMENSAL/PORPERIODO", "EXTRATODE:", "LANCAMENTO", "DCTO.", "SALDOANTERIOR")):
        return BRADESCO_MONTHLY
    if ("EXTRATO UNIFICADO - PESSOA JURIDICA" in header and "BRADESCO" in text
            and re.search(r"\bDOCTO\b", text)):
        return BRADESCO_UNIFIED
    if ("MOVIMENTACAO DO PERIODO - CONTA CORRENTE" in header
            and ("BRADESCO" in text or "RENTAB.INVEST FACILCRED" in text)):
        return BRADESCO_MOVEMENTS
    if ("EXTRATO CONSOLIDADO INTELIGENTE" in text and "SANTANDER" in text
            and "EXTRATO_PJ_A4_INTELIGENTE" in text and "SALDO DE CONTA CORRENTE EM" in text):
        return SANTANDER_OCR_LAYOUT
    if ("EXTRATO CONSOLIDADO" in text and "SANTANDER" in text
            and "EXTRATO_PJ_A4_BASICO" in text and "SALDO DISPONIVEL DE CONTA CORRENTE" in text):
        return SANTANDER_OCR_LAYOUT
    return None


def _columns(tp, text, santander, *, below=None):
    patterns = [r"\bData\b", r"Descri[cç][aã]o" if santander else r"Hist[oó]rico|Lan[cç]amento",
                r"Documento" if santander else r"Docto|Dcto\.",
                r"Cr[eé]ditos?", r"D[eé]bitos?", r"Saldo(?: \(R\$\))?"]
    choices = [_boxes(tp, text, re.compile(pattern, re.IGNORECASE)) for pattern in patterns]
    for anchor in choices[0]:
        if below is not None and anchor.top >= below:
            continue
        found = [anchor]
        for index, candidates in enumerate(choices[1:], 1):
            tolerance = 20 if santander and index in (3, 4) else 4
            near = [box for box in candidates if box.left > found[-1].right and abs(box.bottom-anchor.bottom) < tolerance]
            if not near:
                break
            found.append(min(near, key=lambda box: abs(box.bottom-anchor.bottom)))
        if len(found) == 6:
            return found
    return None


def _value(raw):
    return money(raw.strip("+-")) * (-1 if "-" in raw else 1)


def _cash_boxes(tp, text):
    values = _boxes(tp, text, _MONEY)
    signs = _boxes(tp, text, re.compile("-"))
    result = []
    for value in values:
        if "-" not in value.text:
            nearby = [sign for sign in signs if 0 <= sign.left - value.right <= 3
                      and abs((sign.top + sign.bottom - value.top - value.bottom) / 2) < 1.5]
            if len(nearby) > 1 or nearby and value.text.startswith("+"):
                _fail()
            if nearby:
                value = replace(value, text=value.text + "-", right=nearby[0].right,
                                top=max(value.top, nearby[0].top), bottom=min(value.bottom, nearby[0].bottom))
        result.append(value)
    return result


def _date(raw, year):
    try:
        if len(raw) == 5:
            return datetime.strptime(raw+f"/{year}", "%d/%m/%Y").date()
        return datetime.strptime(raw, "%d/%m/%Y" if len(raw) == 10 else "%d/%m/%y").date()
    except ValueError:
        _fail()


def _summary(text):
    text = re.sub(r"\bEM(?=\d{2}/\d{2})", "EM ", upper(text))
    try:
        start, end = _period(text)
    except OcrFinancialAmbiguityError:
        _fail()
    result = {}
    basic = "EXTRATO_PJ_A4_BASICO" in text
    for key, label in {
        "opening": "SALDO DE CONTA CORRENTE EM " + (start-timedelta(days=1)).strftime("%d/%m"),
        "closing": "SALDO DE CONTA CORRENTE EM " + end.strftime("%d/%m"),
        "credit": "TOTAL DE CREDITOS", "debit": "TOTAL DE DEBITOS",
    }.items():
        if basic and key in {"opening", "closing"}:
            label = label.replace("SALDO DE", "SALDO DISPONIVEL DE")
        values = {_value(m[1]) for m in re.finditer(re.escape(label)+rf"\s+([+-]?{NUMBER}-?)(?![\d,.])", upper(text))}
        if (basic or key == "debit") and not values:
            if label in text:
                _fail()
            result[key] = None
            continue
        if len(values) != 1:
            _fail()
        result[key] = values.pop()
    if not basic and result["debit"] is None:
        # The summary is read in visual order. Absence requires an empty band,
        # not just a failed literal match (a number alone is still evidence).
        band = re.search(rf"TOTAL DE CREDITOS\s+[+-]?{NUMBER}-?(.*?)SALDO DE CONTA CORRENTE EM "
                         + end.strftime("%d/%m"), text)
        if not band:
            _fail()
        residual = re.sub(r"\s*\(=\)\s*$", "", band[1]).strip()
        if residual:
            variant = re.fullmatch(rf"(?:\(-\)\s*)?TOTAL (?:DE )?DEBITOS?\s+({NUMBER})", residual)
            if not variant:
                _fail()
            result["debit"] = _value(variant[1])
    total_label = r"SALDO TOTAL DE CONTA CORRENTE(?: EM)?\s+" + end.strftime("%d/%m")
    cash_totals = {_value(m[1]) for m in re.finditer(total_label + rf"\s+([+-]?{NUMBER}-?)(?![\d,.])", upper(text))}
    if cash_totals:
        blocked = {_value(m[1]) for m in re.finditer(rf"SALDO BLOQUEIO DIA\s+([+-]?{NUMBER}-?)(?![\d,.])", upper(text))}
        if len(cash_totals) != 1 or len(blocked) > 1 or blocked and min(blocked) < 0:
            _fail()
        cash_closing = cash_totals.pop()
        if result["closing"] is not None and result["closing"] - (blocked.pop() if blocked else 0) != cash_closing:
            financial_mismatch(_MESSAGE)
        result["closing"] = cash_closing
    if (any(value is not None and value < 0 for value in (result["credit"], result["debit"]))
            or all(result[key] is not None for key in ("opening", "closing", "credit", "debit"))
            and result["opening"]+result["credit"]-result["debit"] != result["closing"]):
        financial_mismatch(_MESSAGE)
    return start, end, result


def parse_santander_inactive_cash(pages):
    """Two cash boundary rows with no movements; investments stay outside this scope."""
    text = upper("\n".join(pages))
    if _kind(pages) != SANTANDER_OCR_LAYOUT:
        return None
    try:
        start, end = _period(text)
    except OcrFinancialAmbiguityError:
        return None
    section = re.search(
        r"CONTA CORRENTE\s+(?:MOVIMENTACAO\s+)?DATA DESCRICAO .*?SALDO \(R\$\)"
        r"(?:\s+CREDITOS DEBITOS)?\s+(.*?)\s+SALDOS POR PERIODO", text)
    if not section:
        return None
    previous = (start-timedelta(days=1)).strftime("%d/%m")
    final = end.strftime("%d/%m")
    body = section[1].split("SE SUA EMPRESA", 1)[0].rstrip(' \"“”\ufffd\x93')
    rows = re.fullmatch(rf"SALDO EM {previous}\s+([+-]?{NUMBER}-?)\s+SALDO EM {final}\s+([+-]?{NUMBER}-?)", body)
    if not rows or _value(rows[1]) != _value(rows[2]):
        return None
    balance = _value(rows[1])
    for date in (previous, final):
        matches = re.findall(rf"SALDO DE CONTA CORRENTE EM {date}\s+([+-]?{NUMBER}-?)", text)
        if len(matches) != 1 or _value(matches[0]) != balance:
            return None
    return VerifiedStatement([], SANTANDER_OCR_LAYOUT, balance, balance, printed_balance_checks=4,
                             closing_date=end.isoformat())


def _source_lines(tp, text):
    result, offset = [], 0
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        first = next((i for i, char in enumerate(line) if not char.isspace()), None)
        if first is not None:
            result.append((number, tp.get_charbox(offset+first)[1]))
        offset += len(line)
    return result


def _monthly_period_boxes(tp, text, columns):
    """PDF content-stream order may differ from the printed 'Entre ... e ...'."""
    dates = _boxes(tp, text, re.compile(r"\d{2}/\d{2}/\d{4}"))
    starts = _boxes(tp, text, re.compile(r"\bEntre\b", re.I))
    separators = _boxes(tp, text, re.compile(r"\be\b", re.I))
    periods = set()
    for label in starts:
        if label.bottom <= max(box.top for box in columns):
            continue
        aligned = sorted([box for box in dates if box.left > label.right and abs(box.bottom-label.bottom) < 3],
                         key=lambda box: box.left)
        if len(aligned) != 2:
            continue
        first, last = aligned
        if len([box for box in separators if first.right < box.left < last.left and abs(box.bottom-label.bottom) < 3]) == 1:
            periods.add((first.text, last.text))
    return periods


def _empty_monthly_query(tp, text, latest):
    """Only the printed band between the query and the recent ledger can attest inactivity."""
    headers = _boxes(tp, text, re.compile(r"Extrato\s+de\s*:", re.I))
    if len(headers) != 1 or headers[0].bottom <= latest.top:
        return False
    band = upper(tp.get_text_bounded(bottom=latest.top + 1, top=headers[0].bottom - 2))
    # PDF text objects can put the timestamp before the notice.
    band = re.sub(r"OS DADOS ACIMA TEM COMO BASE \d{2}/\d{2}/\d{4} AS \d{2}H\d{2}"
                  r" E ESTAO SUJEITOS A [A-Z]+\.?", "", band).strip()
    return bool(re.fullmatch(r"NAO HA LANCAMENTOS PARA ESTE TIPO DE EXTRATO\.?(?: \([A-Z.]+\d+\))?", band))


def _history_boundary(first, second):
    # _read_history selects character centres. Use the same coordinate
    # for both money rows so a wrapped line stays with the closest one.
    return (first.top + first.bottom + second.top + second.bottom) / 4


def _last_history_bottom(characters, history, reference, anchor):
    """Follow aligned continuation lines until a footer or a break in the text."""
    height = anchor.top - anchor.bottom
    previous = (anchor.top + anchor.bottom) / 2
    lines = []
    for char in sorted(characters, key=lambda c: -c.bottom):
        if char.text.isspace() or (char.top + char.bottom) / 2 >= previous - height / 2:
            continue
        if not lines or abs(lines[-1][0].bottom - char.bottom) > 2:
            lines.append([])
        lines[-1].append(char)
    for line in lines:
        center = (line[0].top + line[0].bottom) / 2
        if previous - center > 4 * height:
            break
        text = upper("".join(c.text for c in sorted(line, key=lambda c: c.left)))
        if text.startswith(("ATENDIMENTO", "CENTRALDE", "SAC", "OUVIDORIA", "FOLHA", "PAGINA",
                            "OSDADOSACIMA", "ACESSE", "CONHECA", "FALECONOSCO", "BRADESCO")):
            break
        if abs(min(c.left for c in line) - history.left) > height or max(c.right for c in line) >= reference.left:
            _fail()
        previous = center
    return max(0, previous - height / 2)


def _brl_columns(tp, columns, santander):
    _, _, reference, credit, debit, balance = columns
    # Restrict the unit to the posting headers, never the available balance.
    label = upper(tp.get_text_bounded(reference.right, min(credit.bottom, debit.bottom) - 2,
                                      balance.left - 1, max(credit.top, reference.top) + 2))
    if santander:
        return bool(re.search(r"\bMOVIMENTOS\s*\(R\$\)", label))
    return all(re.search(word + r"S?\s*\(R\$\)", label) for word in ("CREDITO", "DEBITO"))


def parse_native_cash_columns(raw, page_texts, *, inherited_kind=None, _section=None):
    kind = _kind(page_texts) or inherited_kind
    if kind is None:
        return None
    if kind == BRADESCO_MONTHLY and _section is None:
        text = upper("\n".join(page_texts))
        latest = text.split("ULTIMOS LANCAMENTOS", 1)
        if len(latest) == 2 and "SALDO ANTERIOR" in latest[1]:
            primary = parse_native_cash_columns(raw, page_texts, inherited_kind=inherited_kind, _section="main")
            if primary is None:
                # Sequential text PDFs are handled by the text reader, which
                # already preserves independently balanced sections.
                return None
            statement, pages = primary
            recent = parse_native_cash_columns(raw, page_texts, inherited_kind=inherited_kind,
                                               _section="latest" if statement.rows else "recent_only")
            if recent is None:
                _fail()
            other, _ = recent
            if not statement.rows:
                if other.partial:
                    _fail()
                return recent
            return replace(statement, blocks=[(statement, None), (other, None)]), pages
    inactive = parse_santander_inactive_cash(page_texts)
    if inactive is not None:
        return inactive, tuple(page_texts)
    import pypdfium2 as pdfium

    santander = kind == SANTANDER_OCR_LAYOUT
    start = end = None
    controls = None
    credit_only = read_posting_unit = False
    if santander:
        summary_text = "\n".join(read_layout_native_pdf_page_texts(raw))
        start, end, controls = _summary(summary_text)
        intelligent = "EXTRATO_PJ_A4_BASICO" not in upper(summary_text)
        credit_only = intelligent and controls["debit"] is None
        # Preserve the original OFX currency scope independently of whether
        # a non-standard subtotal was recovered for validation.
        read_posting_unit = intelligent and "TOTAL DE DEBITOS" not in upper(summary_text)
    elif kind != BRADESCO_MONTHLY:
        period = re.search(r"PERIODO\s+(\d{2}/\d{2}/\d{4})\s+A\s+(\d{2}/\d{2}/\d{4})", upper("\n".join(page_texts)))
        start, end = optional_document_period(period, parse_date=lambda value: _date(value, None))
    rows, source_pages, accounts = [], [], set()
    opening = opening_date = printed_closing = printed_totals = current = None
    finished = False
    checks = 0
    cash_positions = {}
    debit_after_position = False
    previous_columns = None
    brl_headers = []
    latest_started = False
    recent_section = _section in {"latest", "recent_only"}
    with _PDFIUM_LOCK, pdfium.PdfDocument(raw) as document:
        for page_index in range(len(document)):
            with closing(document[page_index]) as page, closing(page.get_textpage()) as tp:
                text = "".join(chr(pdfium.raw.FPDFText_GetUnicode(tp, i)) for i in range(tp.count_chars()))
                source_pages.append(text)
                normalized = upper(text)
                if kind == BRADESCO_MONTHLY or santander:
                    identity = _statement_identity(text) or _statement_identity(page_texts[page_index])
                    if identity:
                        agency, account, _ = identity.split("|")
                        accounts.add((agency, account.replace(".", "")))
                if kind != BRADESCO_MONTHLY:
                    # Explicit labels can occur after the grid in PDF stream order.
                    accounts.update((agency, account.replace(".", "") if santander else account)
                                    for agency, account in re.findall(
                                        r"AGENCIA:\s*(\d{3,5})\s+CONTA:\s*([\d.-]+)", normalized))
                if len(accounts) > 1:
                    _fail()
                latest_boxes = _boxes(tp, text, re.compile(r"[ÚUuú]ltimos\s+Lan[cç]amentos", re.I)) if kind == BRADESCO_MONTHLY else []
                latest_top = max((box.top for box in latest_boxes), default=None)
                if (_section == "main" and page_index == 0 and len(latest_boxes) == 1
                        and _empty_monthly_query(tp, text, latest_boxes[0])):
                    return VerifiedStatement([], kind, None, None), tuple(source_pages)
                if recent_section and not latest_started:
                    if latest_top is None:
                        continue
                    latest_started = True
                columns = _columns(tp, text, santander, below=latest_top if recent_section else None)
                investments = (_boxes(tp, text, re.compile(r"Saldos\s+Invest\s+F[aá]cil\b", re.I))
                               if recent_section else [])
                investment_top = max((box.top for box in investments), default=0)
                if finished and not santander:
                    if recent_section:
                        if latest_boxes or "SALDO ANTERIOR" in normalized:
                            _fail()
                        # Reuse column positions, never a day from before Total.
                        _, _, ref, _, debit, balance = columns or previous_columns
                        if not any(box.bottom > investment_top and ref.right < box.left
                                   and (box.left+box.right)/2 < (debit.right+balance.left)/2
                                   for box in _cash_boxes(tp, text)):
                            if columns or not investments and _DATE.search(text) and _MONEY.search(text):
                                _fail()
                            continue
                    elif columns is not None and kind != BRADESCO_MONTHLY:
                        _fail()
                    else:
                        continue
                cutoff = max((box.top for box in latest_boxes), default=0) if not recent_section and not inherited_kind else 0
                if recent_section:
                    cutoff = investment_top
                continued_cash = santander and columns is None and previous_columns is not None
                if santander and (columns or continued_cash):
                    # A position ends the date group, not the search for cash.
                    # Only the horizontal bands carry across a page turn.
                    ceiling = page.get_height() if continued_cash else columns[0].bottom
                    sections = _boxes(tp, text, re.compile(
                        r"Saldos\s+por\s+Per[ií]odo|Investimentos\s+ContaMax\b|Santander\s+CDB\b", re.I))
                    limits = [box.top for box in sections if box.top < ceiling
                              and box.left < (columns or previous_columns)[1].left - 2]
                    # Percentage tables have their own columns, often indented.
                    limits.extend(box.top for box in _boxes(tp, text, re.compile(
                        r"Refer[eê]ncia\s+%\s*M[eê]s\s+%\s*Ano", re.I)) if box.top < ceiling)
                    cutoff = max(limits, default=0)
                if cutoff and columns is not None and columns[0].top < cutoff:
                    columns = None
                continued_monthly = columns is None and kind == BRADESCO_MONTHLY and previous_columns is not None
                if continued_monthly or continued_cash:
                    columns = previous_columns
                if columns is None:
                    if opening is not None:
                        _fail()
                    continue
                previous_columns = columns
                if page.get_rotation():
                    _fail()
                date_col, history, reference, credit, debit, balance = columns
                if not continued_monthly and not continued_cash and (read_posting_unit or _section == "recent_only"):
                    brl_headers.append(_brl_columns(tp, columns, santander))
                if kind == BRADESCO_MONTHLY and opening is None:
                    # A sequential text PDF may print the same header without
                    # placing its values in those columns. Preserve the existing
                    # text reader, including independently balanced sections.
                    openings = _boxes(tp, text, re.compile(r"SALDO\s+ANTERIOR", re.I))
                    first_opening = max(openings, key=lambda box: box.bottom) if openings else None
                    opening_values = [box for box in _boxes(tp, text, _MONEY)
                                      if first_opening and abs(box.bottom-first_opening.bottom) < 3]
                    if not any((box.left+box.right)/2 >= (debit.right+balance.left)/2 for box in opening_values):
                        return None
                    periods = set(re.findall(r"ENTRE\s+(\d{2}/\d{2}/\d{4})\s+E\s+(\d{2}/\d{2}/\d{4})", normalized))
                    if not periods:
                        periods = set(re.findall(r"ENTRE\s+(\d{2}/\d{2}/\d{4})\s+E\s+(\d{2}/\d{2}/\d{4})",
                                                 upper("\n".join(page_texts))))
                    if not periods:
                        periods = _monthly_period_boxes(tp, text, columns)
                    start, end = unique_document_period(periods, parse_date=lambda value: _date(value, None))
                characters = [_TextBox(char, *tp.get_charbox(i, loose=True)) for i, char in enumerate(text)
                              if char not in {"\r", "\n", "\x00"}]

                def bounded(left, bottom, right, top):
                    return " ".join(_read_history(characters, left, bottom, right, top).split())

                header_bottom = (page.get_height() if continued_monthly or continued_cash
                                 else min(box.bottom for box in columns))
                if continued_monthly:
                    # Repeated identity text above a top-of-page Folha counter
                    # is not part of a continued ledger's document column.
                    counters = [box for box in _boxes(tp, text, re.compile(r"\bFolha\s+\d+\s*/\s*\d+\b", re.I))
                                if box.bottom > page.get_height() * .75]
                    if len(counters) > 1:
                        _fail()
                    if counters:
                        header_bottom = min(header_bottom, counters[0].bottom)
                history_left = date_col.right+5
                boundary = (credit.right+debit.left)/2, (debit.right+balance.left)/2
                values = [box for box in _cash_boxes(tp, text)
                          if box.left > reference.right+3 and box.top < header_bottom-1 and box.bottom > cutoff]
                dates = [box for box in _boxes(tp, text, _DATE)
                         if box.left < date_col.right+5 and box.right < reference.left-5 and box.top < header_bottom-1
                         and box.bottom > cutoff]
                if dates:
                    history_left = max(history_left, max(box.right for box in dates)+3)
                groups = []
                for box in sorted(values, key=lambda item: -item.bottom):
                    if groups and abs(groups[-1][0].bottom-box.bottom) < 2:
                        groups[-1].append(box)
                    else:
                        groups.append([box])
                references = [box for box in _boxes(tp, text, re.compile(r"(?<!\w)\d{1,12}(?!\w)"))
                              if reference.left-8 <= box.left and box.right < credit.left-3
                              and box.top < header_bottom-1 and box.bottom > cutoff]
                if continued_cash and not dates and not references and not re.search(
                        r"\bSALDO EM\s*\d{2}/\d{2}", normalized) and not any(
                        (box.left + box.right) / 2 < boundary[1] for box in values):
                    # No posting band, document, day or dated cash control.
                    continue
                if santander:
                    # A date with a history but no amount is not a continuation
                    # of the preceding memo. Descriptive dates lie outside Data.
                    for day in dates:
                        if not any(abs(day.bottom-group[0].bottom) < 3 for group in groups):
                            _fail()
                used_references = set()
                lines = _source_lines(tp, text)
                width, height = page.get_size()
                terminal_y = cutoff
                debit_rows = []
                for index, cells in enumerate(groups):
                    anchor = cells[0]
                    label = upper(bounded(date_col.left-3, anchor.bottom-1, reference.left-3, anchor.top+1))
                    if santander:
                        label = re.sub(r"\bEM(?=\d{2}/\d{2})", "EM ", label)
                    amounts = {}
                    for box in cells:
                        center = (box.left+box.right)/2
                        role = "credit" if center < boundary[0] else "debit" if center < boundary[1] else "balance"
                        if role in amounts:
                            _fail()
                        amounts[role] = _value(box.text)
                    available_dates = [box for box in dates if box.bottom >= anchor.bottom-2]
                    if available_dates:
                        date = min(available_dates, key=lambda box: box.bottom).text
                        year = end.year if end else current.year if current else None
                        if len(date) == 5 and year is None:
                            _fail()
                        if end and len(date) == 5 and int(date[3:5]) > end.month:
                            year -= 1
                        current = _date(date, year)
                    opening_label = ("SALDO ANTERIOR" in label
                                     or santander and label == "SALDO EM " + (start-timedelta(days=1)).strftime("%d/%m"))
                    if opening_label:
                        if opening is not None or set(amounts) != {"balance"}:
                            _fail()
                        opening = amounts["balance"]
                        if santander and controls["opening"] is not None and opening != controls["opening"]:
                            financial_mismatch(_MESSAGE)
                        if not santander and current is None and kind != BRADESCO_MONTHLY:
                            _fail()
                        opening_date = start-timedelta(days=1) if santander else current
                        dates = [box for box in dates if box.bottom < anchor.bottom-2]
                        current = None
                        if start and opening_date is not None and opening_date >= start and not recent_section:
                            _fail()
                        continue
                    terminal = (label == "SALDO EM " + end.strftime("%d/%m") if santander
                                else label in {"TOTAL", "TOTAL DA MOVIMENTACAO"})
                    if terminal:
                        expected_roles = {"balance"} if santander else {"credit", "debit", "balance"}
                        if set(amounts) != expected_roles:
                            _fail()
                        printed_closing = amounts["balance"]
                        if santander:
                            printed_totals = ((controls["credit"], controls["debit"])
                                              if controls["credit"] is not None and controls["debit"] is not None else None)
                        else:
                            printed_totals = (amounts["credit"], abs(amounts["debit"]))
                        finished = True
                        terminal_y = anchor.bottom
                        if santander or recent_section:
                            if len(rows) in cash_positions and cash_positions[len(rows)] != printed_closing:
                                financial_mismatch(_MESSAGE)
                            cash_positions[len(rows)] = printed_closing
                            current = None
                            dates = [box for box in dates if box.bottom < anchor.bottom-2]
                            continue
                        break
                    if opening is None:
                        _fail()
                    if santander and finished:
                        if credit_only and "debit" in amounts:
                            debit_after_position = True
                            debit_rows.append(anchor)
                    if set(amounts) == {"balance"}:
                        if not rows or label:
                            _fail()
                        previous = rows[-1]
                        if previous.running_balance is not None and Decimal(str(previous.running_balance)) != amounts["balance"]:
                            _fail()
                        source = min(lines, key=lambda value: abs(value[1]-anchor.bottom))[0]
                        region = SourceRegion(page_index+1, anchor.left/width, (height-anchor.top-1)/height,
                                              (anchor.right-anchor.left)/width, (anchor.top-anchor.bottom+2)/height)
                        rows[-1] = replace(previous, running_balance=float(amounts["balance"]),
                            source_regions=[*previous.source_regions, region],
                            source_line_refs=(*previous.source_line_refs, (page_index+1, source)))
                        continue
                    if len(set(amounts) & {"credit", "debit"}) != 1 or current is None:
                        _fail()
                    if (opening_date is not None and current < opening_date
                            or rows and current.isoformat() < rows[-1].transaction.date):
                        _fail()
                    if start and not start <= current <= end:
                        if kind == BRADESCO_MONTHLY:
                            financial_mismatch(_MESSAGE)
                        else:
                            _fail()
                    if _section == "recent_only":
                        top = _history_boundary(groups[index-1][0], anchor) if index else header_bottom-1
                        bottom = (_history_boundary(anchor, groups[index+1][0]) if index+1 < len(groups)
                                  else _last_history_bottom(characters, history, reference, anchor))
                    elif kind == BRADESCO_MONTHLY:
                        # Preserve the source regions of existing monthly statements.
                        top = (groups[index-1][0].bottom+anchor.bottom)/2 if index else header_bottom-1
                        bottom = (groups[index+1][0].bottom+anchor.bottom)/2 if index+1 < len(groups) else max(0, anchor.bottom-12)
                    else:
                        top = anchor.top+1
                        bottom = groups[index+1][0].top+1 if index+1 < len(groups) else max(0, anchor.bottom-12)
                    description = bounded(history_left, bottom, reference.left-3, top)
                    same_line = bounded(history_left, anchor.bottom-1, reference.left-3, anchor.top+1)
                    if not description or "SALDO" in upper(description[:6]):
                        _fail()
                    refs = [box for box in references if abs(box.bottom-anchor.bottom) < 3]
                    if len(refs) > 1:
                        _fail()
                    if not same_line and (kind != BRADESCO_MONTHLY or len(refs) != 1):
                        _fail()
                    used_references.update(id(box) for box in refs)
                    if "credit" in amounts and amounts["credit"] < 0:
                        _fail()
                    if any(box.text.startswith("+") and (box.left+box.right)/2 >= boundary[0] for box in cells):
                        _fail()
                    amount = amounts["credit"] if "credit" in amounts else -abs(amounts["debit"])
                    source = min(lines, key=lambda value: abs(value[1]-anchor.bottom))[0]
                    region = SourceRegion(page_index+1, history_left/width, max(0, height-top-2)/height,
                        (max(box.right for box in cells)-history_left)/width, (top+2-bottom)/height)
                    row = _row(page_index+1, source, current.isoformat(), description, amount, amounts.get("balance"),
                               refs[0].text if refs else None)
                    rows.append(replace(row, source_regions=[region]))
                if credit_only:
                    # Unparsed glyphs in the debit column cannot prove absence.
                    # Exclude only observed debits and the explanatory footnote.
                    footnotes = _boxes(tp, text, re.compile(r"Se sua empresa", re.I))
                    floor = max((b.top for b in footnotes if cutoff < b.top < terminal_y), default=cutoff)
                    if continued_cash and groups:
                        header_bottom = groups[0][0].top + 2
                    for char in characters:
                        y = (char.bottom+char.top)/2
                        if (floor < y < header_bottom-1 and boundary[0] <= (char.left+char.right)/2 < boundary[1]
                                and not char.text.isspace() and not any(b.bottom-2 <= y <= b.top+2 for b in debit_rows)):
                            _fail()
                if any(id(box) not in used_references and (santander or recent_section or box.bottom > terminal_y)
                       for box in references):
                    _fail()
    if not rows or opening is None:
        _fail()
    if not finished:
        if kind != BRADESCO_MONTHLY:
            _fail()
        # A readable truncated ledger has no proven global closing. Preserve
        # every observed movement with partial-file review, without inventing
        # a final control or silently ignoring a later page.
        return VerifiedStatement(rows, kind, opening, None, partial=True,
            candidate_rows=len(rows), balance_bounds_unavailable=True), tuple(source_pages)
    running = opening
    for index, row in enumerate(rows, 1):
        running += Decimal(str(row.transaction.amount))
        if index in cash_positions and cash_positions[index] != running:
            financial_mismatch(_MESSAGE)
        if row.running_balance is not None:
            if Decimal(str(row.running_balance)) != running:
                financial_mismatch(_MESSAGE)
            checks += 1
    totals = (sum((Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount > 0), Decimal(0)),
              sum((-Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount < 0), Decimal(0)))
    if credit_only:
        if any(row.transaction.amount <= 0 for row in rows) and not debit_after_position:
            _fail()
        if debit_after_position or totals[0] != controls["credit"]:
            financial_mismatch(_MESSAGE)
    if printed_totals is not None and totals != printed_totals:
        rows[0] = replace(rows[0], warnings=[*rows[0].warnings, "printed_totals_differ_from_extracted_movements"])
    if (running != printed_closing or printed_totals is not None and totals != printed_totals
            or santander and controls["closing"] is not None and running != controls["closing"]):
        financial_mismatch(_MESSAGE)
    # A local total before the last posting cannot certify a global closing.
    residual = recent_section and max(cash_positions, default=0) < len(rows)
    if residual:
        financial_mismatch(_MESSAGE)
    return VerifiedStatement(rows, kind, opening, None if residual else running,
                             balance_bounds_unavailable=residual, printed_balance_checks=checks, candidate_rows=len(rows),
                             posting_currency="BRL" if brl_headers and all(brl_headers) else None,
                             document_period=(start.isoformat(), end.isoformat()) if start and end else None,
                             closing_date=end.isoformat() if santander and running == printed_closing else None), tuple(source_pages)
