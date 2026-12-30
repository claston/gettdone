"""Dated, signed native ledger. Resolve ownership before checking balances."""
import re
from bisect import bisect_right
from contextlib import closing
from ctypes import byref, c_uint
from dataclasses import replace
from itertools import pairwise

from app.application.normalization.explicit_signed_money import parse_parenthesized_signed_money
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.bb_cash_controls import is_pending_deposit
from app.application.parsers.pdf.bb_signed_ocr import _COLUMNS, _block
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.native_table_source import read_native_table_source
from app.application.parsers.pdf.native_unicred_grid import _PDFIUM_LOCK
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, _row, day, fail

_PERIOD = re.compile(r"PERIODO:\s*(\d{2})\s+A\s+(\d{2}/\d{2}/\d{4})")
_ACCOUNT = re.compile(r"AGENCIA\s*:?\s*\d+(?:-[\dX])?\s+CONTA(?: CORRENTE)?\s*:?\s*\d+(?:\.\d+)*(?:-[\dX])?")
_SIGNED = re.compile(rf"({NUMBER})\s*\(([+-])\)")
_CONTROL = {"SALDOANTERIOR", "SALDODODIA", "SALDO"}
_UNCERTAIN = re.compile(
    r"\b(?:POSICAO|SUBTOTAL|LIMITE|AGENDAMENTO|AGENDAD[OA]S?|PENDENTES?|BLOQUEAD[OA]S?|"
    r"PREVIST[OA]S?|PROVISIONAD[OA]S?|SIMULAD[OA]S?|PROGRAMAD[OA]S?|"
    r"(?:EM|SOB) (?:\w+CAO|ANALISE|PROCESSAMENTO|TRANSITO|ABERTO|REVISAO|ESPERA|CURSO)|SUJEIT[OA] A|"
    r"RECUSAD[OA]|NEGAD[OA]|REJEITAD[OA]|CANCELAD[OA]|FALHOU|AGUARDANDO|"
    r"A (?:SER|\w+(?:AR|ER|IR))|"
    r"NAO \w+|SEM (?:EFETIVACAO|CONFIRMACAO|SUCESSO))\b|^(?:SALDO|TOTAL|DISPONIVEL|PREVISAO|RESUMO|FUTUR[OA]S?)\b|"
    r"^(?:PIX|COMPRAS?|DEPOSITOS?|LANCAMENTOS?|CREDITOS?|DEBITOS?|PAGAMENTOS?|TRANSFERENCIAS?|OPERACOES?) FUTUR[OA]S?\b"
)
_AMBIGUOUS = ("Não foi possível confirmar quais lançamentos e valores pertencem à conta. "
              "Confira as datas, os históricos e os valores no PDF.")


def _require(condition):
    if not condition:
        fail(_AMBIGUOUS)


def _check_layers(raw, pages):
    """A text layer alone cannot account for additional painted transactions."""
    import pypdfium2 as pdfium

    api = pdfium.raw
    artwork = None
    with _PDFIUM_LOCK, pdfium.PdfDocument(raw) as doc:
        for i, source in enumerate(pages):
            with closing(doc[i]) as page:
                _require(not page.get_rotation() and not api.FPDFPage_GetAnnotCount(page))
                height = page.get_height()
                # Header artwork must end above the period and account.
                header = next((height*(1-line.bbox["top"]) for line in source.lines
                               if _PERIOD.fullmatch(upper(line.text))), height)
                heading = next((height*(1-line.bbox["top"]) for line in source.lines
                                if upper(line.text) == "DIA"), height)
                x0, y0, x1, y1 = page.get_bbox()
                images = []
                for obj in page.get_objects(max_depth=16):
                    if obj.type == api.FPDF_PAGEOBJ_FORM:
                        _require(obj.level < 15)
                        continue  # children are visited recursively
                    bounds = obj.get_bounds()
                    parent = obj.container
                    while parent is not None:
                        bounds = parent.get_matrix().on_rect(*bounds)
                        parent = parent.container
                    left, bottom, right, top = bounds
                    if obj.type == api.FPDF_PAGEOBJ_IMAGE:
                        _require(bottom >= header and not obj.container and len(pages) > 1)
                        images.append((bounds, bytes(obj.get_data())))
                        continue
                    color = [c_uint() for _ in range(4)]
                    _require(api.FPDFPageObj_GetFillColor(obj, *map(byref, color)))
                    r, g, b, alpha = (component.value for component in color)
                    if obj.type == api.FPDF_PAGEOBJ_TEXT:
                        _require(x0 <= left < right <= x1 and y0 <= bottom < top <= y1 and not obj.container)
                        _require(api.FPDFClipPath_CountPaths(api.FPDFPageObj_GetClipPath(obj)) <= 0)
                        _require(api.FPDFTextObj_GetTextRenderMode(obj) == 0 and alpha == 255)
                        if bottom < header:
                            _require(min(r, g, b) < 245)
                    else:
                        _require(obj.type == api.FPDF_PAGEOBJ_PATH)
                        # Rules, a shaded section heading or a faint background mark.
                        _require((right-left > page.get_width()/2 and (top-bottom <= 2 or bottom >= heading))
                                 or alpha < 16 and obj.container)
                if artwork is None:
                    artwork = images
                _require(images == artwork)


def _center(line):
    return line.bbox["top"] + line.bbox["height"]/2


def _cells(lines, header, *, future=False):
    xs = [c.bbox["left"] for c in header]
    _require(all(b-a > .04 for a, b in pairwise(xs)))
    values = [line for line in lines if _SIGNED.fullmatch(line.text) or re.fullmatch(rf"{NUMBER}\s*\*", line.text)]
    _require(values)
    centers = [_center(v) for v in values]
    edges = [(a+b)/2 for a, b in pairwise(centers)]
    groups = [[] for _ in values]
    for line in lines:
        groups[bisect_right(edges, _center(line))].append(line)
    for value, cells in zip(values, groups, strict=True):
        y, h = _center(value), value.bbox["height"]
        _require(value.bbox["left"] > (xs[3]+xs[4])/2)
        columns = [[], [], [], []]
        for line in cells:
            if line is value:
                continue
            matches = [j for j, x in enumerate(xs[:4]) if abs(line.bbox["left"]-x) < .02]
            _require(len(matches) == 1 and not _SIGNED.search(line.text))
            col = matches[0]
            _require(col == 3 or abs(_center(line)-y) < h*.25)
            columns[col].append(line)
        dates, lots, refs, history = columns
        _require(len(dates) == 1 and re.fullmatch(DATE, dates[0].text) and len(lots) <= 1 and len(refs) <= 1)
        _require(all(re.fullmatch(r"\d+(?:\.\d+)*", item.text) for item in lots + refs))
        _require(history and abs(_center(history[0])+_center(history[-1])-2*y) < h*.35)
        _require(all(.6*h < _center(b)-_center(a) < 1.8*h for a, b in pairwise(history)))
        label = " ".join(line.text for line in history)
        compact = upper(label).replace(" ", "")
        if value.text.endswith("*"):
            _require(is_pending_deposit(label + " " + value.text))
        elif compact in _CONTROL:
            _require(not refs)
        else:
            words = re.sub("[^A-Z0-9]+", " ", upper(label)).strip()
            _require((refs or lots) and re.search("[A-Z]", words))
            if not future:
                _require(not _UNCERTAIN.search(words))
            _require(not compact.startswith(("SALDO", "TOTAL", "LIMITE", "POSICAO")))
        yield dates[0], value, label, refs[0].text if refs else None, cells


def _columns(page):
    for i, line in enumerate(page.lines):
        if upper(line.text) == "DIA":
            candidate = page.lines[i:i+5]
            if tuple(upper(c.text) for c in candidate) == _COLUMNS:
                return candidate
    return None


def _scope(prefix):
    result = {}
    for line in prefix:
        text = upper(line.text)
        if text in {"BANCO DO BRASIL", "EXTRATO DE CONTA CORRENTE", "LANCAMENTOS"}:
            continue
        if _PERIOD.fullmatch(text):
            key = "period"
        elif _ACCOUNT.fullmatch(text):
            key = "account"
        else:
            _require(text.startswith("CLIENTE") and not _SIGNED.search(text))
            key = "owner"
        _require(key not in result)
        result[key] = text
    return result


def _ledger(lines, header, end):
    """The whole appendix must still belong to the future section."""
    for i, line in enumerate(lines):
        label = upper(line.text)
        if label in {"INFORMACOES ADICIONAIS", "LANCAMENTOS FUTUROS"}:
            tail = lines[i+1:]
            if tail:
                _require(label == "LANCAMENTOS FUTUROS")
                for anchor, value, memo, _, cells in _cells(tail, header, future=True):
                    _require(day(anchor.text) > end and _SIGNED.fullmatch(value.text))
                    _require(upper(memo).replace(" ", "") not in _CONTROL)
                    _require(all(abs(_center(c)-_center(value)) < value.bbox["height"]*.25 for c in cells))
            return lines[:i], tail, True
    return lines, [], False


def parse_native_signed(raw, horizontal):
    if not _PERIOD.search(upper(horizontal[0])):
        return None
    source = read_native_table_source(raw)
    base = _columns(source.pages[0])
    if not base:
        return None  # Linear statements have a separate grammar.
    identity = _scope(source.pages[0].lines[:base[0].line_index-1])
    _require("period" in identity and "account" in identity)
    period = _PERIOD.fullmatch(identity["period"])
    start, end = day(period[1]+period[2][2:]), day(period[2])
    _require(start <= end)
    opening = running = closing = previous = closing_date = None
    checks = differences = blocked = 0
    outside = False
    rows = []
    for page, text in zip(source.pages, horizontal, strict=True):
        header = _columns(page)
        if header:
            prefix = page.lines[:header[0].line_index-1]
            body = page.lines[header[-1].line_index:]
        elif closing is not None:
            prefix, body = page.lines, []
        else:
            prefix, body = [], page.lines
        scope = _scope(prefix)
        _require(scope.items() <= identity.items())
        if not body:
            _require(not header and closing is not None and not _SIGNED.search(text) and scope == identity)
            continue
        _require(closing is None)
        lines, tail, footer = _ledger(body, header or base, end)
        printed = []
        for anchor, value, label, ref, cells in _cells(lines, header or base):
            current = day(anchor.text)
            amount = parse_parenthesized_signed_money(value.text)
            if amount is None:
                _require(closing is None)
                blocked += 1
                continue
            printed.append(_SIGNED.fullmatch(value.text).groups())
            role = upper(label).replace(" ", "")
            _require(closing is None and (previous is None or previous <= current))
            previous = current
            if role == "SALDOANTERIOR" or role == "SALDODODIA" and current < start:
                _require(opening is None and not rows and current <= start)
                opening = running = amount
                continue
            outside |= not start <= current <= end
            if role in _CONTROL:
                _require(rows)
                if running is not None:
                    checks += 1
                    if running != amount:
                        financial_mismatch()
                        differences += 1
                running = amount  # re-anchor even after a discrepancy
                if role == "SALDO":
                    closing, closing_date = amount, current
                if current == rows[-1].transaction.date and rows[-1].running_balance is None:
                    rows[-1] = replace(rows[-1], running_balance=float(amount),
                        source_line_refs=(*rows[-1].source_line_refs, (page.page_number, value.line_index)))
                continue
            if running is not None:
                running += amount
            rows.append(_source(_row(page.page_number, anchor.line_index, current, label, amount,
                                     reference=ref), page, cells))
        _require(not footer or closing is not None)
        _require(printed + _SIGNED.findall(" ".join(c.text for c in tail)) == _SIGNED.findall(text))
    _check_layers(raw, source.pages)
    result = _block(rows, opening, closing, closing_date, checks, bool(differences))
    complete = closing_date == end and not outside
    return replace(result, document_period=(start, end), partial=not complete, balances_are_printed=complete,
                   non_cash_entries=blocked,
                   balance_bounds_unavailable=not complete or opening is None), source, differences
