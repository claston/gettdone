
"""Interpret Nubank daily sections and printed controls for either PDF source."""
import re
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import groupby

from app.application.document_extraction_models import ExtractedLine
from app.application.errors import InvalidFileContentError, OcrFinancialAmbiguityError, PdfFinancialValidationError
from app.application.normalization.date import FULL_MONTH_PATTERN, MONTH_PATTERN, parse_statement_date
from app.application.normalization.money import money_float
from app.application.normalization.pdf_amount_tokens import find_amount_tokens
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.layout_specific.contract import LayoutSpecificParseContext, LayoutSpecificParseResult
from app.application.parsers.pdf.layout_specific.shared import build_parsed_transaction
from app.application.parsers.pdf.models import _PdfLine
from app.application.parsers.pdf.page_footers import page_footer_indexes
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.source_regions import evidence_regions

NUBANK_LAYOUT = "nubank_statement_ptbr"
_MONEY = re.compile(r"^[+\-−]?\s*(?:R\$\s*)?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}$")
_DATE = re.compile(r"^\d{1,2} [A-Z]{3}\s*\d{4}$")
_PERIOD = re.compile(rf"^(\d{{1,2}} DE (?:{FULL_MONTH_PATTERN}) DE \d{{4}}) A (\d{{1,2}} DE (?:{FULL_MONTH_PATTERN}) DE \d{{4}})$")
_SUMMARY = {"SALDO INICIAL", "SALDO FINAL DO PERIODO", "TOTAL DE ENTRADAS", "TOTAL DE SAIDAS"}
_NET_YIELD = "RENDIMENTO LIQUIDO"
_MESSAGE = "Não foi possível conferir todas as linhas, os totais e os saldos do extrato Nubank. Confira se o PDF está completo e legível."
_NATIVE_DATE = rf"(?:\d{{1,2}} (?:{MONTH_PATTERN})\.? ?(?:\d{{4}}|\d{{2}})|\d{{2}}/\d{{2}}/\d{{4}})"
_DAY_GROUP = re.compile(rf"^(?:({_NATIVE_DATE}) )?TOTAL DE (ENTRADAS|SAIDAS) (.+)$")
_BOUNDARY = re.compile(r"^(?:CONTA\b|AGENCIA\b.*\bCONTA\b|TITULAR\b|MOVIMENTACOES\b|SALDOS?\b|RESUMO\b|"
                       r"LANCAMENTOS\b|TRANSACOES\b|OPERACOES AGENDADAS\b|INVESTIMENTOS$|TOTAL DE\b|VALORES EM\b|NUBANK$|"
                       rf"\S{{1,2}} (?:{MONTH_PATTERN})\b|\d{{1,2}} [A-Z]{{3}} \d{{4}}\b|\d{{1,2}} DE |\d{{1,2}}/\d{{1,2}}\b)")
_PAGE = re.compile(r"PAGINA \d+ (?:DE|/) \d+")
_FOOTER = ("TEM ALGUMA DUVIDA?", "CASO A SOLUCAO", "EXTRATO GERADO DIA")


def has_nubank_daily_controls(text):
    normalized = normalize_upper_text(text)
    return all(label in normalized for label in (*_SUMMARY, "MOVIMENTACOES")) and (
        "SALDO DO DIA" in normalized or "VALORES EM R$" in normalized)


def _money(text):
    return Decimal(re.sub(r"\s+", "", text.replace("R$", "").replace("−", "-")).replace(".", "").replace(",", "."))


def _date(text):
    try:
        return parse_statement_date(re.sub(r"([A-Za-z]{3})(\d{4})$", r"\1 \2", text), fallback_year=None)
    except InvalidFileContentError as exc:
        raise PdfFinancialValidationError(_MESSAGE) from exc


def nubank_header_period(lines):
    periods = set()
    for line in lines:
        text = normalize_upper_text(line)
        if text == "MOVIMENTACOES":
            break
        if match := _PERIOD.fullmatch(text.removesuffix(" VALORES EM R$").rstrip()):
            periods.add((_date(match[1]), _date(match[2])))
    return next(iter(periods)) if len(periods) == 1 else None


def daily_statement_header(text):
    """Only a new ledger with its own daily anchor can open an independent block."""
    lines = [normalize_upper_text(line) for line in text.splitlines()]
    if "MOVIMENTACOES" not in lines:
        return None
    start = lines.index("MOVIMENTACOES")
    if not any((match := _DAY_GROUP.fullmatch(line)) and match[1] for line in lines[start + 1:]):
        return None
    return _daily_scope(lines[:start])


def _daily_scope(lines):
    period = nubank_header_period(lines)
    if not period or not any(line.endswith("VALORES EM R$") for line in lines):
        return None
    end = next(i for i, line in enumerate(lines) if _PERIOD.fullmatch(line.removesuffix(" VALORES EM R$")))
    return period, tuple(line for line in lines[:end] if line and not _PAGE.fullmatch(line))


def _summary(extraction):
    page = extraction.pages[0]
    texts = [line.text.strip() for line in sorted(page.lines, key=lambda line: line.line_index)]
    try:
        stop = next(index for index, text in enumerate(texts) if normalize_upper_text(text) == "MOVIMENTACOES")
    except StopIteration as exc:
        raise OcrFinancialAmbiguityError(_MESSAGE) from exc
    header_lines = sorted(page.lines, key=lambda line: line.line_index)[:stop]
    header_amounts = [line for line in header_lines if line.bbox and _MONEY.fullmatch(line.text.strip())]
    values = {key: set() for key in _SUMMARY}
    for label in header_lines:
        key = normalize_upper_text(label.text)
        if key not in _SUMMARY and key != _NET_YIELD:
            continue
        values.setdefault(key, set())
        if not label.bbox:
            continue
        same_row = [line for line in header_amounts
                    if line.bbox["left"] >= label.bbox["left"] + label.bbox["width"] - .02
                    and abs(line.bbox["top"] - label.bbox["top"]) < .005]
        below = [line for line in header_amounts
                 if abs(line.bbox["left"] - label.bbox["left"]) < .025
                 and .008 <= line.bbox["top"] - label.bbox["top"] < .04]
        candidates = same_row or below
        if len(candidates) == 1:
            values[key].add(_money(candidates[0].text.strip()))
    period = nubank_header_period(texts[:stop])
    if any(len(found) != 1 for found in values.values()) or period is None:
        raise PdfFinancialValidationError(_MESSAGE)
    opening = next(iter(values["SALDO INICIAL"]))
    closing = next(iter(values["SALDO FINAL DO PERIODO"]))
    inflows = abs(next(iter(values["TOTAL DE ENTRADAS"])))
    outflows = abs(next(iter(values["TOTAL DE SAIDAS"])))
    net_yield = next(iter(values[_NET_YIELD])) if _NET_YIELD in values else Decimal(0)
    return period, opening, closing, inflows, outflows, net_yield


@dataclass(frozen=True)
class _Line:
    page: int
    number: int
    item: ExtractedLine | _PdfLine


@dataclass(frozen=True)
class _Event:
    index: int
    kind: str
    label: _Line
    value: _Line | None = None


def _overprinted_contact_page(page, total, first):
    """A native last leaf may print the entire service footer twice in place."""
    if total < 2 or page.page_number != total:
        return False
    ordered = sorted(page.lines, key=lambda line: line.line_index)
    headings = [i for i, item in enumerate(ordered) if normalize_upper_text(item.text) == "VALORES EM R$"]
    if len(headings) != 1:
        return False
    reference = sorted(first.lines, key=lambda line: line.line_index)
    prefix = [normalize_upper_text(c.text) for c in ordered[:headings[0]+1]]
    if (len(prefix) < 2 or not any(_PERIOD.fullmatch(text) for text in prefix)
            or prefix != [normalize_upper_text(c.text) for c in reference[:len(prefix)]]):
        return False
    tail = ordered[headings[0]+1:]
    if len(tail) < 3 or not all(line.bbox for line in tail):
        return False
    compact = [re.sub(r"\s+", "", normalize_upper_text(line.text)) for line in tail]
    if not all(text and text[::2] == text[1::2] for text in compact):
        return False
    decoded = [text[::2] for text in compact]
    if (decoded[-1] != f"{total}DE{total}" or tail[-1].bbox["left"] < .75
            or abs(tail[-1].bbox["top"]-tail[-2].bbox["top"]) > .005
            or not decoded[-2].startswith("EXTRATOGERADODIA")
            or not decoded[0].startswith(("CASOASOLUCAO", "TEMALGUMADUVIDA?"))):
        return False
    if any(line.bbox["left"] >= .35 for line in tail[:-1]):
        return False
    if any(re.search(r"\d[,.]\d{2}|PIX|TRANSFERENCIA|SALDO|TOTALDE|PAGAMENTOEFETUADO", text)
           for text in decoded):
        return False
    return all(re.search("OUVIDORIA|ATENDIMENTO|DIASUTEIS|NUBANK|FERIADOS|DISPONIVEL", text)
               for text in decoded[:-2])


def _body(extraction):
    stream = []
    for ordinal, page in enumerate(extraction.pages):
        if (extraction.provider == "native_pdfium_text" and ordinal == len(extraction.pages)-1
                and _overprinted_contact_page(page, len(extraction.pages), extraction.pages[0])):
            continue
        active = False
        number = 1
        for item in sorted(page.lines, key=lambda line: line.line_index):
            source_number = number
            if not item.text:
                continue
            number += len(item.text.splitlines())
            text = normalize_upper_text(item.text)
            if (ordinal == 0 and text == "MOVIMENTACOES") or (ordinal > 0 and text == "VALORES EM R$"):
                active = True
                continue
            if text.startswith(_FOOTER):
                active = False
            if active:
                stream.append(_Line(page.page_number, source_number, item))
    if not stream:
        raise OcrFinancialAmbiguityError(_MESSAGE)
    return stream


def _events(stream, extraction, *, native):
    events = []
    values = set()
    day = None
    for index, source in enumerate(stream):
        item = source.item
        text = normalize_upper_text(item.text)
        if _DATE.fullmatch(text):
            # A repeated day is structural. Closing the preceding movement here
            # would orphan any continuation in the first detail cell below it.
            if native and index and stream[index - 1].page != source.page and _date(text) == day:
                values.add(index)
                continue
            day = _date(text)
            events.append(_Event(index, "date", source))
        if not _MONEY.fullmatch(item.text.strip()):
            if item.bbox and item.bbox["left"] >= .7:
                raise OcrFinancialAmbiguityError(_MESSAGE)
            continue
        if not item.bbox or item.bbox["left"] < .7:
            raise OcrFinancialAmbiguityError(_MESSAGE)
        labels = [(position, line) for position, line in enumerate(stream) if line.page == source.page
                  and line.item.bbox and .15 <= line.item.bbox["left"] < .35
                  and abs(line.item.bbox["top"] - item.bbox["top"]) <= .006]
        if len(labels) != 1:
            raise OcrFinancialAmbiguityError(_MESSAGE)
        position, label = labels[0]
        page = next(page for page in extraction.pages if page.page_number == source.page)
        if any(word.id in item.word_ids and word.text_type == "HANDWRITING" for word in page.words):
            raise OcrFinancialAmbiguityError(_MESSAGE)
        key = normalize_upper_text(label.item.text)
        kind = {"TOTAL DE ENTRADAS": "inflow", "TOTAL DE SAIDAS": "outflow", "SALDO DO DIA": "balance"}.get(key, "movement")
        events.append(_Event(position, kind, label, source))
        values.add(index)
    events.sort(key=lambda event: event.index)
    if len({event.index for event in events}) != len(events):
        raise OcrFinancialAmbiguityError(_MESSAGE)
    return events, values


def _regions(sources, extraction):
    return [region for page in extraction.pages for region in evidence_regions(
        page.page_number, [line.item for line in sources if line.page == page.page_number], words=page.words)]


def _native_body(lines):
    """A repeated statement range is coverage, never a posting date."""
    pages = [list(page) for _, page in groupby(lines, key=lambda line: line.page_number)]
    first = [normalize_upper_text(line.text) for line in pages[0]]
    if "MOVIMENTACOES" not in first:
        return None
    start = first.index("MOVIMENTACOES")
    scope = _daily_scope(first[:start])
    if not scope:
        return None
    period, header = scope
    body = pages[0][start + 1:]
    for page in pages[1:]:
        if _PAGE.fullmatch(normalize_upper_text(page[0].text)):
            page = page[1:]
        prefix = [normalize_upper_text(line.text) for line in page]
        ranges = [i for i, text in enumerate(prefix) if _PERIOD.fullmatch(text.removesuffix(" VALORES EM R$"))]
        if ranges:
            if (len(ranges) != 1 or nubank_header_period(prefix) != period
                    or tuple(prefix[:ranges[0]]) not in (header, ())):
                raise PdfFinancialValidationError(_MESSAGE)
            page = page[ranges[0] + 1:]
        elif "VALORES EM R$" in prefix:
            before = tuple(prefix[:prefix.index("VALORES EM R$")])
            if before not in ((), header, ("NUBANK",)):
                raise PdfFinancialValidationError(_MESSAGE)
            page = page[len(before):]
        if page and normalize_upper_text(page[0].text) == "VALORES EM R$":
            page = page[1:]
        body.extend(page)
    return period, body


def _text_events(lines):
    """Read complete native rows. Text after a row belongs to it until the next event."""
    stream, events = [], []
    footers = page_footer_indexes(lines)
    day = None
    skip = -1
    for index, line in enumerate(lines):
        text = normalize_upper_text(line.text)
        if index == skip or index in footers or text.startswith(_FOOTER):
            continue
        if re.fullmatch(rf"\d{{1,2}} (?:{MONTH_PATTERN})", text):
            year = lines[index + 1] if index + 1 < len(lines) else None
            if not year or year.page_number != line.page_number or not re.fullmatch(r"\d{4}", year.text):
                raise PdfFinancialValidationError(_MESSAGE)
            text += " " + year.text
            skip = index + 1

        def source(value):
            return _Line(line.page_number, line.line_number, replace(line, text=value))

        group = _DAY_GROUP.fullmatch(text)
        if re.fullmatch(_NATIVE_DATE, text) or (group and group[1]):
            label = source(re.sub(r"([A-Z]{3})\.? ?(?=\d)", r"\1 ", group[1] if group else text))
            new_day = _date(label.item.text)
            if new_day != day or stream[-1].page == line.page_number:
                events.append(_Event(len(stream), "date", label))
                stream.append(label)
            day = new_day
            if not group:
                continue
        if group and _MONEY.fullmatch(group[3]):
            kind = "inflow" if group[2] == "ENTRADAS" else "outflow"
            label = source(text)
            events.append(_Event(len(stream), kind, label, source(group[3])))
        elif text.startswith("SALDO DO DIA ") and _MONEY.fullmatch(text.removeprefix("SALDO DO DIA ")):
            label = source("SALDO DO DIA")
            events.append(_Event(len(stream), "balance", label, source(text.removeprefix("SALDO DO DIA "))))
        elif (events and events[-1].kind == "movement" and (
                re.fullmatch(r"AGENCIA: \d+ CONTA: [\d.-]+", text)
                or (re.fullmatch(r"CONTA: [\d.-]+", text) and normalize_upper_text(lines[index - 1].text).startswith("AGENCIA:")))):
            label = source(line.text)
        elif _BOUNDARY.match(text) or "TOTAL DE ENTRADAS" in text or "TOTAL DE SAIDAS" in text:
            raise PdfFinancialValidationError(_MESSAGE)
        elif tokens := find_amount_tokens(line.text):
            token = tokens[0]
            memo = line.text[:token.start].strip()
            value = token.value
            # A labelled numeric reference can resemble a spaced thousands group.
            if re.search(r"\b(?:REF\.?|REFERENCIA)$", normalize_upper_text(memo)) and re.match(r"^\d{1,3} ", value):
                reference, value = value.split(" ", 1)
                memo += " " + reference
            amount = re.sub(r"\s+", "", value.replace("R$", ""))
            if len(tokens) != 1 or line.text[token.end:].strip() or not memo or not _MONEY.fullmatch(amount):
                raise PdfFinancialValidationError(_MESSAGE)
            label = source(memo)
            events.append(_Event(len(stream), "movement", label, source(amount)))
        else:
            if not events or events[-1].kind != "movement" or re.search(r"\d,\d", text):
                raise PdfFinancialValidationError(_MESSAGE)
            label = source(line.text)
        stream.append(label)
    return stream, events, set()


def _parse(extraction, *, native=False, text_body=None):
    if extraction is not None:
        period, opening, closing, inflows, outflows, net_yield = _summary(extraction)
    else:
        period = text_body[0]
        opening = None
        net_yield = Decimal(0)
    if text_body is None:
        stream = _body(extraction)
        events, values = _events(stream, extraction, native=native)
    else:
        stream, events, values = _text_events(text_body[1])
    positioned = text_body is None
    rows = []
    day = None
    section = None
    expected = actual = Decimal(0)
    balance = opening
    daily_net = Decimal(0)
    closed_day = True
    section_source = None
    first_failed = None
    printed_balances = 0
    unallocated_yield = net_yield

    def mismatch(page=None):
        nonlocal first_failed
        if first_failed is None and day is not None and page is not None:
            first_failed = (day, page)
        financial_mismatch(_MESSAGE)

    def check_section():
        if section is not None and actual != expected:
            mismatch(section_source[0].page)

    def compare_balance(delta, page=None):
        nonlocal unallocated_yield
        if not min(Decimal(0), unallocated_yield) <= delta <= max(Decimal(0), unallocated_yield):
            mismatch(page)
            return
        # An explicit period yield can explain changes between printed daily
        # balances. Keep it in the summary, with no fabricated movement or date.
        unallocated_yield -= delta

    if extraction is not None and opening + inflows - outflows + net_yield != closing:
        mismatch()

    for offset, event in enumerate(events):
        if event.kind == "date":
            new_day = _date(event.label.item.text)
            check_section()
            if (positioned and not closed_day) or not period[0] <= new_day <= period[1] or (day and new_day <= day):
                raise PdfFinancialValidationError(_MESSAGE)
            if not closed_day:
                balance = None
            day, section, closed_day = new_day, None, False
            daily_net = Decimal(0)
            continue
        if day is None or closed_day:
            raise PdfFinancialValidationError(_MESSAGE)
        token = event.value.item.text.strip()
        amount = _money(token)
        if event.kind in {"inflow", "outflow"}:
            if text_body and ((event.kind == "inflow" and amount < 0) or (event.kind == "outflow" and token.startswith("+"))):
                raise PdfFinancialValidationError(_MESSAGE)
            check_section()
            section, expected, actual = event.kind, abs(amount), Decimal(0)
            section_source = (event.label, event.value)
        elif event.kind == "balance":
            check_section()
            if not rows or rows[-1].transaction.date != day:
                raise PdfFinancialValidationError(_MESSAGE)
            if balance is not None:
                compare_balance(amount - balance - daily_net, event.label.page)
            printed_balances += 1
            row = rows[-1]
            sources = (event.label, event.value)
            rows[-1] = replace(row, running_balance=float(amount),
                source_regions=[*row.source_regions, *_regions(sources, extraction)] if positioned else row.source_regions,
                source_line_refs=(*row.source_line_refs, *dict.fromkeys((line.page, line.number) for line in sources)))
            balance, section, closed_day = amount, None, True
        else:
            if (not positioned and rows and rows[-1].source_page != event.label.page and section
                    and section_source[0].page != event.label.page and actual >= expected):
                raise PdfFinancialValidationError(_MESSAGE)
            if (section is None or amount < 0 and section == "inflow"
                    or section == "outflow" and token.startswith("+")):
                raise PdfFinancialValidationError(_MESSAGE)
            signed = abs(amount) if section == "inflow" else -abs(amount)
            actual += abs(signed)
            daily_net += signed
            stop = events[offset + 1].index if offset + 1 < len(events) else len(stream)
            sources = [source for position, source in enumerate(stream[event.index:stop], start=event.index) if position not in values]
            sources.append(event.value)
            description = " ".join(line.item.text.strip() for line in sources[:-1])
            witnesses = [*sources, *section_source]
            rows.append(build_parsed_transaction(date=day, description=description, amount=money_float(signed),
                source_page=event.label.page, source_line=event.label.number, has_explicit_amount_sign=True,
                source_regions=_regions(witnesses, extraction) if positioned else [],
                source_line_refs=tuple(dict.fromkeys((line.page, line.number) for line in witnesses))))
    check_section()
    if not rows or (positioned and not closed_day) or rows[-1].transaction.date != day:
        raise PdfFinancialValidationError(_MESSAGE)
    if extraction is None:
        return rows, dict(statement_period_start=period[0], statement_period_end=period[1], financial_controls_validated=0)
    if positioned and closing - balance != unallocated_yield:
        mismatch()
    if (sum((Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount > 0), Decimal(0)) != inflows
            or -sum((Decimal(str(row.transaction.amount)) for row in rows if row.transaction.amount < 0), Decimal(0)) != outflows):
        mismatch()
    metrics = dict(printed_opening_balance=float(opening), printed_closing_balance=float(closing),
                   ledger_date=period[1], ledger_amount=str(closing),
                   printed_net_yield=float(net_yield), printed_balance_checks=printed_balances + 1,
                   statement_period_start=period[0], statement_period_end=period[1],
                   financial_controls_validated=1, balance_validation_status="validated")
    if positioned:
        metrics.update(document_start=period[0], document_end=period[1])
        if all(any(normalize_upper_text(line.text) == "VALORES EM R$" for line in page.lines)
               for page in extraction.pages):
            metrics["posting_currency"] = "BRL"
    if first_failed:
        metrics.update(first_failed_control_date=first_failed[0], first_failed_control_page=first_failed[1])
    return rows, metrics


@dataclass(frozen=True, slots=True)
class NubankDailyLayoutParser:
    layout_names: frozenset[str] = frozenset({NUBANK_LAYOUT})

    def parse(self, *, layout_name: str, lines: list[_PdfLine], context: LayoutSpecificParseContext) -> LayoutSpecificParseResult | None:
        texts = [normalize_upper_text(line.text) for line in lines]
        if "MOVIMENTACOES" not in texts:
            return None
        body = None
        if context.is_native_text and any(_DAY_GROUP.fullmatch(text) for text in texts[texts.index("MOVIMENTACOES") + 1:]):
            body = _native_body(lines)
        header = set()
        if context.source_extraction:
            for line in sorted(context.source_extraction.pages[0].lines, key=lambda item: item.line_index):
                text = normalize_upper_text(line.text.strip())
                if text == "MOVIMENTACOES":
                    break
                header.add(text)
        if body and (not _SUMMARY <= header or not any(text.startswith("SALDO DO DIA") for text in texts)):
            summary = context.source_extraction if _SUMMARY <= header else None
            rows, metrics = _parse(summary, text_body=body)
            return LayoutSpecificParseResult(rows, "layout_specific_nubank_native", "nubank_daily_sections", metrics)
        if not _SUMMARY <= header:
            return None
        rows, metrics = _parse(context.source_extraction, native=bool(body))
        parser = "layout_specific_nubank_native" if context.is_native_text else "layout_specific_nubank_ocr"
        return LayoutSpecificParseResult(rows, parser, "nubank_daily_sections_and_printed_totals", metrics)
