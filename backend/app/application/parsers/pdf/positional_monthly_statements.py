"""Monthly cash tables with explicit amount columns and printed date context."""

import calendar
import re
from dataclasses import replace
from datetime import date as calendar_date

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.followup_ocr import _headers, _source
from app.application.parsers.pdf.native_table_source import split_native_columns
from app.application.parsers.pdf.row_geometry import bind_dates, nearest_row
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.pdf_document_segmentation import _statement_identity

_SIGNED = re.compile(rf"([+-]?)({NUMBER})([+-]?)")
_LOT = re.compile(r"^(\d{6,8})\s+(\d{3}#?)\s+(\d{2}/\d{2}/(?:\d{4}|\d{2}))\s+(.+)$")
_MONTHS = "JANEIRO FEVEREIRO MARCO ABRIL MAIO JUNHO JULHO AGOSTO SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO".split()


def positional_kind(text):
    compact = re.sub(r"\s+", "", upper(text))
    if all(key in compact for key in ("LOTE", "ORI.", "DATA", "HISTORICO", "LANCAMENTO", "SALDOANTERIOR")):
        return "lot_origin"
    if all(
        marker in compact for marker in ("BANRISUL", "DIAHISTORICO", "DOCUMENTO", "MOVIMENTOSDACONTACORRENTE", "SALDOANTEM", "SALDONADATA")
    ):
        return "banrisul_month"
    return None


def _signed(cell):
    text = re.sub(r"\s+", "", cell.text).translate(str.maketrans({"−": "-", "—": "-", "–": "-"}))
    match = _SIGNED.fullmatch(text)
    if not match or match[1] and match[3]:
        fail("Um valor impresso está incompleto ou contém sinais conflitantes.")
    return money(match[2]) * (-1 if "-" in (match[1], match[3]) else 1)


def _is_money(cell):
    text = re.sub(r"\s+", "", cell.text).translate(str.maketrans({"−": "-", "—": "-", "–": "-"}))
    return bool(_SIGNED.fullmatch(text))


def parse_lot_origin(source):
    columns = _headers(source.pages[0], ("LOTE", "ORI.", "DATA", "HISTORICO", "DOC", "LANCAMENTO", "SALDO"))
    if not columns:
        fail("Não foi possível identificar as colunas de lote, origem e movimento.")
    first = source.pages[0]
    header_y = next(line.bbox["top"] for line in first.lines if upper(line.text) == "LOTE")
    emissions = [line for line in first.lines if line.bbox["top"] < header_y and re.fullmatch(DATE, line.text)]
    if len(emissions) != 1:
        fail("O ano dos movimentos abreviados não pode ser confirmado.")
    year = int(day(emissions[0].text)[:4])
    boundary = (columns["LANCAMENTO"] + columns["SALDO"]) / 2
    opening_cells = [line for line in first.lines if line.bbox["top"] < header_y and line.bbox["left"] >= boundary and _is_money(line)]
    if len(opening_cells) != 1:
        fail("O saldo anterior impresso não pode ser associado.")
    opening = running = _signed(opening_cells[0])
    rows, checks, final_control = [], 0, None
    for page in source.pages:
        stop = min(
            (line.bbox["top"] for line in page.lines if upper(line.text).startswith(("COMPOSICAO DO SALDO", "JUROS DE CHEQUE"))), default=1
        )
        anchors = [line for line in page.lines if line.bbox["top"] < stop and _LOT.fullmatch(line.text)]
        cash = [
            line
            for line in page.lines
            if (header_y if page is first else 0) < line.bbox["top"] < stop
            and line.bbox["left"] >= columns["LANCAMENTO"] - 0.04
            and _is_money(line)
        ]
        assigned = {line.id: nearest_row(line, anchors) for line in cash}
        used = set()
        for anchor in sorted(anchors, key=lambda line: line.bbox["top"]):
            match = _LOT.fullmatch(anchor.text)
            date_text = match[3]
            if len(date_text) == 8:
                candidate_year = year // 100 * 100 + int(date_text[-2:])
                if abs(candidate_year - year) > 1:
                    fail("O ano abreviado não confere com a emissão impressa.")
                date_text = date_text[:-2] + str(candidate_year)
            date = day(date_text)
            if rows and date < rows[-1].transaction.date:
                fail("A ordem das datas do extrato não pode ser confirmada.")
            values = [line for line in cash if assigned[line.id] is anchor]
            amounts = [line for line in values if line.bbox["left"] < boundary]
            balances = [line for line in values if line.bbox["left"] >= boundary]
            if len(amounts) != 1 or len(balances) > 1:
                fail("Um movimento está sem valor ou possui mais de um saldo associado.")
            amount = _signed(amounts[0])
            running += amount
            balance = _signed(balances[0]) if balances else None
            if balance is not None:
                if balance != running:
                    financial_mismatch()
                checks += 1
            description = match[4]
            reference = None
            words = [
                w
                for w in page.words
                if w.id in anchor.word_ids
                and w.bbox
                and columns["DOC"] - 0.025 <= w.bbox["left"] < columns["LANCAMENTO"] - 0.02
                and re.fullmatch(r"\d+", w.text)
            ]
            if len(words) > 1:
                fail("Uma referência de documento é ambígua.")
            if words:
                reference = words[0].text
                description = re.sub(r"\s+" + re.escape(reference) + r"$", "", description)
            rows.append(
                _source(_row(page.page_number, anchor.line_index, date, description, amount, balance, reference), page, [anchor, *values])
            )
            used.update(line.id for line in values)
            final_control = balance
        if used != {line.id for line in cash}:
            fail("Há um valor impresso sem movimento associado.")
    if not rows or final_control is None:
        fail("O último movimento está sem seu controle de saldo impresso.")
    return VerifiedStatement(
        rows, "lot_origin_monthly_cash_v1", opening, final_control, printed_balance_checks=checks, candidate_rows=len(rows)
    )


def parse_banrisul_month(source):
    text = upper("\n".join(line.text for page in source.pages for line in page.lines))
    if positional_kind(text) != "banrisul_month":
        return None

    def period(line):
        match = re.match(r"^[+\s]*(?:PERIODO\s*:?\s*|MOVIMENTOS\s+)([A-Z]+)\s*/\s*(\d{4})", upper(line.text))
        if not match:
            if re.match(r"^[+\s]*MOVIMENTOS\s+(?!DA\b|FUTUROS\b)", upper(line.text)):
                fail("O mês e o ano dos dias abreviados não podem ser confirmados.")
            return None
        matches = [i + 1 for i, name in enumerate(_MONTHS) if match[1] in {name, name[:3]}]
        if len(matches) != 1:
            fail("O mês e o ano dos dias abreviados não podem ser confirmados.")
        return matches[0], int(match[2])

    seeds = [(page, line) for page in source.pages for line in page.lines if re.fullmatch(rf"SALDO ANT EM\s+{DATE}", upper(line.text))]
    if not seeds:
        fail("O saldo de abertura mensal não pode ser identificado.")
    seed_page, seed = seeds[0]
    history_x = seed.bbox["left"]
    doc_headers = [cell for page in source.pages for cell in (*page.lines, *page.words) if upper(cell.text) == "DOCUMENTO" and cell.bbox]
    doc_x = doc_headers[0].bbox["left"] if doc_headers else None
    if doc_x is None or doc_x <= history_x:
        fail("A coluna de documentos não pode ser identificada.")
    # The native content stream can merge the printed day and history. Split
    # their original WORD boxes, retaining each physical source location.
    source = replace(source, pages=[split_native_columns(page, [history_x-.015, doc_x-.035],
        include=lambda line: bool(re.match(r"^\d{2}\s+", line.text))) for page in source.pages])
    rows, running, opening, closing, checks = [], None, None, None, 0
    current_day = current_period = period_source = None
    blocks, block_start, block_checks, scheduled = [], 0, 0, 0
    source_pages = {page.page_number: page for page in source.pages}

    def finish_block():
        nonlocal block_start, block_checks
        if len(rows) == block_start:
            return
        if closing is None or current_period is None:
            fail("O fechamento do extrato mensal não pode ser confirmado.")
        month, year = current_period
        rows[-1] = replace(rows[-1], running_balance=float(closing))
        bounds = (calendar_date(year, month, 1).isoformat(),
                  calendar_date(year, month, calendar.monthrange(year, month)[1]).isoformat())
        blocks.append((VerifiedStatement(rows[block_start:], "banrisul_monthly_cash_columns_v1", opening, closing,
                                        printed_balance_checks=checks-block_checks), bounds))
        block_start, block_checks = len(rows), checks

    future = False
    pending_day = None
    branches, accounts = set(), set()
    for page in source.pages:
        if page.page_number < seed_page.page_number:
            continue
        top = seed.bbox["top"] - 0.01 if page.page_number == seed_page.page_number else 0
        future_headers = [line.bbox["top"] for line in page.lines if "MOVIMENTOS FUTUROS DA CONTA CORRENTE" in upper(line.text)]
        future_top = 0 if future else min(future_headers, default=1)
        future = future or bool(future_headers)
        scheduled += sum(1 for line in page.lines if line.bbox and line.bbox["top"] > future_top
                         and abs(line.bbox["left"] - doc_x) < .035 and re.fullmatch(r"[A-Z0-9]{4,20}", upper(line.text))
                         and upper(line.text) != "DOCUMENTO")
        stop = min(future_top, min((line.bbox["top"] for line in page.lines if "EMITIDO AS" in upper(line.text)), default=1))
        body = [line for line in page.lines if line.bbox and top <= line.bbox["top"] < stop]
        docs = [
            line
            for line in body
            if abs(line.bbox["left"] - doc_x) < 0.035 and re.fullmatch(r"[A-Z0-9]{4,20}", upper(line.text))
            and upper(line.text) != "DOCUMENTO"
        ]
        controls = [line for line in body if upper(line.text) == "SALDO NA DATA"
                    or re.fullmatch(rf"SALDO ANT EM\s+{DATE}", upper(line.text))]
        anchors = sorted([*docs, *controls], key=lambda line: line.bbox["top"])
        header_end = anchors[0].bbox["top"] if anchors else stop
        # A period can start the page or a new block after a control.
        # Within an open history it may just be the subject of a fee.
        periods = []
        for line in page.lines:
            if not line.bbox or line.bbox["top"] >= stop:
                continue
            if upper(line.text).startswith("PERIODO"):
                previous = next((item for item in reversed(anchors) if item.bbox["top"] <= line.bbox["top"]), None)
                if previous in docs:
                    continue
            if period(line):
                periods.append(line)
        preamble = [line.text for line in sorted((line for line in page.lines if line.bbox and line.bbox["top"] < header_end),
                                                 key=lambda line: (line.bbox["top"], line.bbox["left"]))]
        for text in [" ".join(preamble), *preamble]:
            if identity := _statement_identity(text):
                branch, account, _ = identity.split("|")
                accounts.add(account)
                if branch:
                    branches.add(branch)
        if len(branches) > 1 or len(accounts) > 1:
            fail("Há contas diferentes no extrato. Confira a agência e a conta de cada página.")
        cash = [line for line in body if line.bbox["left"] > doc_x + 0.08 and _is_money(line)]
        # Anything financial-looking in the value column must be accounted for,
        # including malformed digits/signs which cannot be silently omitted.
        invalid = [
            line for line in body if line.bbox["left"] > doc_x + 0.08 and re.search(r"\d[,\d.]*,", line.text) and not _is_money(line)
        ]
        if invalid:
            fail("Há um valor mensal com dígitos ou sinal ilegíveis.")
        assigned = {line.id: nearest_row(line, anchors) for line in cash}
        # A split page counter can occupy the day column. Only a printed
        # two-digit day can be detached from its corresponding posting.
        pagination = [line for line in body if re.fullmatch(r"(?:PAG(?:INA)?\.?|FOLHA)\s*:?|(?:DE|/)\s*\d+", upper(line.text))]
        days = []
        for line in body:
            if line.bbox["left"] >= history_x - .015 or line in periods:
                continue
            aligned = any(abs(line.bbox["top"] - doc.bbox["top"]) <= 1.25 * doc.bbox["height"] for doc in docs)
            if not aligned and any(abs(line.bbox["top"] - label.bbox["top"]) < .7 * label.bbox["height"] for label in pagination):
                continue
            if re.fullmatch(r"\d{2}", line.text):
                days.append(line)
            elif aligned and re.fullmatch(r"\d", line.text):
                days.append(replace(line, text=line.text.zfill(2)))
            elif aligned:
                fail("Um dia está ilegível. Confira a data ao lado do lançamento.")
        days.sort(key=lambda line: line.bbox["top"])
        used = set()
        # A group can start at the bottom of a page, with its entire first
        # posting on the next one. Keep the actual cell until it is consumed.
        previous_day, pending_day = pending_day, None
        last = max([*anchors, *periods], key=lambda line: line.bbox["top"], default=None)
        if (days and last and (last in periods or last in controls) and stop == 1
                and days[-1].bbox["top"] - last.bbox["top"] > 1.25 * max(last.bbox["height"], days[-1].bbox["height"])):
            pending_day = days.pop()
        dated = bind_dates([*anchors, *periods], days)
        if any(line.id in dated for line in periods):
            fail("Um dia está junto à mudança de mês. Confira as datas no extrato.")
        events = sorted([(line, 0) for line in periods] + [(line, 1) for line in anchors],
                        key=lambda event: (event[0].bbox["top"], event[1]))
        if previous_day:
            if (previous_day.page_number + 1 != page.page_number or not anchors or anchors[0] not in docs
                    or any(period(line) != current_period for line in periods if line.bbox["top"] <= anchors[0].bbox["top"])):
                fail("Não foi possível confirmar a continuação do dia na página seguinte. Confira o período do extrato.")
            first = anchors[0]
            if first.id in dated and dated[first.id].text != previous_day.text:
                fail("Há dias diferentes para o mesmo lançamento entre duas páginas. Confira a data no extrato.")
            dated.setdefault(first.id, previous_day)
        for anchor, event_type in events:
            if event_type == 0:
                new_period = period(anchor)
                if current_period and new_period != current_period:
                    finish_block()
                    previous_month, previous_year = current_period
                    consecutive = new_period == (previous_month % 12 + 1, previous_year + int(previous_month == 12))
                    opening = running = closing if consecutive else None
                    closing = None
                    current_day = None
                current_period, period_source = new_period, anchor
                continue
            printed = dated.get(anchor.id)
            if printed and anchor in controls:
                fail("Um dia está associado a um saldo. Confira as datas dos lançamentos.")
            values = [line for line in cash if assigned[line.id] is anchor]
            if len(values) != 1:
                fail("Um lançamento ou saldo mensal está sem valor inequívoco.")
            value = _signed(values[0])
            used.add(values[0].id)
            if re.fullmatch(rf"SALDO ANT EM\s+{DATE}", upper(anchor.text)):
                first_opening = not rows
                finish_block()
                opening = running = value
                closing = None
                current_day = None
                if not first_opening:
                    current_period = period_source = None
                continue
            if upper(anchor.text) == "SALDO NA DATA":
                if running is not None and value != running:
                    financial_mismatch()
                closing = running = value
                checks += 1
                current_day = None
                continue
            if printed:
                current_day = printed
            if current_day is None or current_period is None:
                fail("Um movimento está sem o dia impresso de referência.")
            month, year = current_period
            date = day(f"{current_day.text}/{month:02d}/{year}")
            if len(rows) > block_start and date < rows[-1].transaction.date:
                fail("A sequência de dias do extrato mensal não confere.")
            high = min((line.bbox["top"]-.006 for line in [*anchors, *periods]
                        if line.bbox["top"] > anchor.bbox["top"]+.006), default=stop)
            history = [
                line
                for line in body
                if history_x - 0.025 <= line.bbox["left"] < doc_x - 0.03
                and anchor.bbox["top"] - 0.006 <= line.bbox["top"] < high
                and line not in periods
            ]
            if not history:
                fail("O histórico de um movimento mensal não pode ser associado.")
            description = " ".join(line.text for line in sorted(history, key=lambda line: line.bbox["top"]))
            if running is not None:
                running += value
            row = _row(page.page_number, anchor.line_index, date, description, value, None, anchor.text)
            # Keep existing movement highlights stable. Date context only adds
            # provenance when it comes from another original page.
            context = [current_day, *([period_source] if period_source else [])]
            cells = [anchor, *history, *values, *(cell for cell in context if cell.page_number != page.page_number)]
            regions, references = [], []
            for page_number in dict.fromkeys(cell.page_number for cell in cells):
                evidence = _source(row, source_pages[page_number], [cell for cell in cells if cell.page_number == page_number])
                regions.extend(evidence.source_regions)
                references.extend(evidence.source_line_refs)
            rows.append(replace(row, source_regions=regions, source_line_refs=tuple(dict.fromkeys(references))))
            closing = None
        if used != {line.id for line in cash}:
            fail("Há um valor mensal sem movimento ou controle associado.")
    if pending_day or not rows or closing is None:
        fail("O fechamento do extrato mensal não pode ser confirmado.")
    finish_block()
    blocks[-1][0].scheduled_entries_excluded = scheduled
    # The last "saldo na data" controls only the observed final day. A month
    # heading in a current-month extract does not establish future coverage.
    last, bounds = blocks[-1]
    blocks[-1] = last, (bounds[0], rows[-1].transaction.date)
    if len(blocks) == 1:
        return blocks[0][0]
    return VerifiedStatement(rows, "banrisul_monthly_cash_columns_v1", None, None, blocks=blocks)
