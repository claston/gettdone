"""Signed movement report, including rotated outlines and consecutive fragments."""

import re
from dataclasses import replace

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import counterparty_context
from app.application.parsers.pdf.infinitepay_scope import (
    OWNER_ERROR,
    ROW,
    STATUS_ERROR,
    check_unpositioned,
    grid_scope,
    posting_effect,
)
from app.application.parsers.pdf.row_geometry import bind_dates, nearest_row, row_slope, supported_slope
from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
from app.application.parsers.pdf.statement_owner import StatementOwner
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.parsers.posting_authority import explicit_completion, unsettled_posting
from app.application.source_regions import evidence_regions
from app.application.sweep_statement_detection import INFINITEPAY

_MONTHS = dict(zip(("JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"), range(1, 13)))
_DATE = re.compile(r"(\d{2}) (JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ), (20\d{2})")
_MONEY = re.compile(rf"([+-])\s*({NUMBER})")


_ACCOUNT = re.compile(r"(?:AGENCIA\s*:?\s*([\d.-]+)\s*[|/-]?\s*)?CONTA(?: CORRENTE)?\s*:?\s*([\d.-]+)")


def _account_scope(lines, owner, table_top):
    """Keep recipient identifiers out of both the memo and the OFX header."""
    metadata, recipient = set(), set()
    for item in lines:
        label = upper(item.text)
        match = _ACCOUNT.search(label)
        if not match:
            continue
        preceding = [line for line in lines if 0 < item.bbox["top"] - line.bbox["top"] < .05
                     and abs(item.bbox["left"] - line.bbox["left"]) < .025]
        above = max(preceding, key=lambda line: line.bbox["top"], default=None)
        if counterparty_context(label) or ("TITULAR" not in label and above and counterparty_context(above.text)):
            recipient.add(item.id)
        elif "TITULAR" in label or item.bbox["top"] < table_top:
            for key, part in zip(("branch", "account"), match.groups(), strict=True):
                if part:
                    owner.observe("bank_branch" if key == "branch" else "account_number", part)
        else:
            continue
        metadata.add(item.id)
    return metadata, recipient


def _date(text):
    match = _DATE.fullmatch(upper(text))
    if not match:
        fail()
    return day(f"{match[1]}/{_MONTHS[match[2]]:02}/{match[3]}")


def _append_continuation(rows, page, cell):
    row = rows[-1]
    rows[-1] = replace(
        row, transaction=replace(row.transaction, description=f"{row.transaction.description} {cell.text}"),
        source_line_refs=(*row.source_line_refs, (page.page_number, cell.line_index)),
        source_regions=[*row.source_regions, *evidence_regions(page.page_number, [cell], words=page.words)],
    )


def _groups(lines, times, dates, boundaries, ignored, *, texts, time_x, value_x, name_x, table_top, footer, status_x, slope):
    """Partition once in physical order. An anchor owns its baseline and following wraps."""
    boundary, posting, detail, end = range(4)
    events = [(c.bbox["top"] - ROW, posting, c) for c in times]
    time_ids = {c.id for c in times}
    headings = [c.bbox["top"] for c in lines if texts[c.id] == "HORA"]
    for cell in lines:
        x, y = cell.bbox["left"], cell.bbox["top"]
        if cell.id in time_ids or not table_top + ROW <= y < footer:
            continue
        text = texts[cell.id]
        if text in {"TIPO DE TRANSACAO", "NOME", "DETALHE", "VALOR (R$)"} and any(abs(y - h) < ROW for h in headings):
            continue
        in_name = name_x is not None and abs(x - name_x) < .04
        if cell.id in dates or cell.id in boundaries or (
                not in_name and text in {"SALDO DO DIA", "SUBTOTAL", "TOTAL", "HORA"}):
            events.append((y - ROW, boundary, cell))
        elif cell.id not in ignored and (
            time_x + .045 < x < value_x - .05 or (status_x is not None and abs(x - status_x) < .04)
        ) and (in_name or text not in {"TIPO DE TRANSACAO", "NOME", "DETALHE", "VALOR (R$)"}):
            target = nearest_row(cell, times, slope=slope, max_distance=.035)
            if target is not None and y < target.bbox["top"] - ROW and not in_name:
                # A detached status between rows cannot reverse the effect of
                # either neighbour. Plain details follow the nearest baseline.
                if (status_x is not None and abs(x - status_x) < .04
                        or re.match(r"^(?:STATUS|SITUACAO)\b", text)):
                    fail(STATUS_ERROR)
                if any(y < cut.bbox["top"] <= target.bbox["top"] for cut in lines
                       if cut.id in boundaries or cut.id in dates or texts[cut.id] in {"HORA", "SALDO DO DIA"}):
                    fail(OWNER_ERROR)
                y = target.bbox["top"]
            events.append((y, detail, cell))
    events.append((footer, end, None))
    anchor, cells, date, prefix = None, [], None, []
    for _, kind, cell in sorted(events, key=lambda event: event[:2]):
        if kind == detail:
            if anchor is None:
                prefix.append(cell)
            else:
                if nearest_row(cell, times, slope=slope, max_distance=.035) != anchor:
                    fail(OWNER_ERROR)
                cells.append(cell)
            continue
        if anchor is not None:
            if kind == posting and name_x is not None:
                names = [c for c in cells if abs(c.bbox["left"] - name_x) < .04]
                if len(names) > 1 and not any(abs(c.bbox["left"] - name_x) < .04
                                             and abs(c.bbox["top"] - cell.bbox["top"]) < ROW for c in lines):
                    fail(OWNER_ERROR)
            if prefix:
                # A leading name requires a new date, one empty name slot, and no competing text.
                if (date is None or name_x is None or len(prefix) != 1
                        or abs(prefix[0].bbox["left"] - name_x) >= .04
                        or any(abs(c.bbox["left"] - name_x) < .04 for c in cells)):
                    fail(OWNER_ERROR)
                cells.insert(next((i for i, c in enumerate(cells) if c.bbox["left"] > name_x), len(cells)), prefix[0])
            yield anchor, sorted(cells, key=lambda c: (c.bbox["left"], c.bbox["top"]))
            anchor, cells, date, prefix = None, [], None, []
        if kind == end:
            if prefix:
                fail(OWNER_ERROR)
            return
        if kind == boundary:
            if prefix:
                fail(OWNER_ERROR)
            date = dates.get(cell.id)
            yield cell, None
        else:
            anchor = cell


def parse_infinitepay(extraction, *, verify_cash_grid=False):
    rows, current = [], None
    account = StatementOwner()
    headers = []
    has_recipient = False
    section, can_continue, excluded = None, False, []
    periods = set()
    normalized = [{c.id: upper(c.text) for c in page.lines} for page in extraction.pages]
    for texts in normalized:
        for text in texts.values():
            matches = list(_DATE.finditer(text))
            if len(matches) == 2:
                periods.add(tuple(_date(match[0]) for match in matches))
    if len(periods) > 1:
        fail()
    bounds = next(iter(periods), None)
    if bounds and bounds[0] > bounds[1]:
        fail()
    for page, texts in zip(extraction.pages, normalized, strict=True):
        original = {line.id: line for line in page.lines}
        labels = {texts[line.id]: line for line in page.lines if line.bbox}
        if "HORA" not in labels or "VALOR (R$)" not in labels:
            fail()
        rotated = abs(labels["HORA"].bbox["top"] - labels["VALOR (R$)"].bbox["top"]) > 0.1
        lines = []
        for line in page.lines:
            if not line.bbox:
                check_unpositioned(texts[line.id])
                if _MONEY.fullmatch(line.text.strip()):
                    fail()
                continue
            b = line.bbox
            box = {"left": 1 - b["top"] - b["height"], "top": b["left"], "width": b["height"], "height": b["width"]} if rotated else b
            lines.append(replace(line, bbox=box) if rotated else line)
        lines.sort(key=lambda c: (c.bbox["top"], c.bbox["left"]))
        labels = {texts[line.id]: line for line in reversed(lines)}
        time_x, value_x = labels["HORA"].bbox["left"], labels["VALOR (R$)"].bbox["left"]
        table_top = min(item.bbox["top"] for item in lines if texts[item.id] == "HORA")
        if not 0.03 < time_x < value_x - 0.2:
            fail()
        footer = min(
            (item.bbox["top"] for item in lines if "CENTRAL DE AJUDA" in texts[item.id] and item.bbox["left"] < time_x
             or re.match(r"^PAGINA \d+\b", texts[item.id])), default=1
        )
        times = [c for c in lines if re.fullmatch(r"\d{2}:\d{2}", texts[c.id])
                 and abs(c.bbox["left"] - time_x) < .04 and c.bbox["top"] < footer]
        dates = {item.id: item for item in lines if _DATE.fullmatch(texts[item.id]) and item.bbox["left"] < time_x - 0.02}
        if any(
            item.bbox["left"] < time_x - 0.02
            and table_top < item.bbox["top"] < footer
            and re.match(r"^\d{1,2}\s+[A-Z]{3}", texts[item.id])
            and _DATE.fullmatch(texts[item.id]) is None
            for item in lines
        ):
            fail("Uma data InfinitePay está ilegível. Não foi possível confirmar a data dos lançamentos desse grupo.")
        financial = [
            item
            for item in lines
            if item.bbox["left"] >= value_x - 0.05 and item.bbox["top"] < footer and re.fullmatch(rf"[+-]?\s*{NUMBER}", item.text.strip())
        ]
        if len(times) != len(financial):
            fail("Um valor InfinitePay está sem horário associado. Envie o trecho completo e legível.")
        slope = supported_slope(times, financial, row_slope([labels["HORA"], labels["VALOR (R$)"]]))
        dated = bind_dates(times, [item for item in dates.values() if table_top < item.bbox["top"] < footer],
                           slope=slope, headings=True)
        metadata, recipient = _account_scope(lines, account, table_top)
        has_recipient |= bool(recipient)
        headers.append("\n".join(line.text if line.id not in recipient else "" for line in page.lines))
        status_x, boundaries, ignored, declared = grid_scope([c for c in lines if c.id not in recipient], texts, time_x, account)
        ignored.update(metadata)
        if section is False and declared is None and times:
            # A fresh table may continue the excluded section or start a new one.
            if not any(c.id in boundaries and boundaries[c.id] is not None
                       and c.bbox["top"] < times[0].bbox["top"] for c in lines):
                fail(STATUS_ERROR)
        section = declared
        name_x = labels["NOME"].bbox["left"] if "NOME" in labels else None
        type_x = labels["TIPO DE TRANSACAO"].bbox["left"] if "TIPO DE TRANSACAO" in labels else None
        if can_continue:
            first = min((c.bbox["top"] for c in lines if c.bbox["top"] > table_top and (
                c.id in dates or c.id in boundaries or texts[c.id] in {"SALDO DO DIA", "SUBTOTAL", "TOTAL"}
            )), default=footer)
            if times:
                first = min(first, times[0].bbox["top"])
            for cell in lines:
                if (table_top < cell.bbox["top"] < first - ROW
                        and re.match(r"^CONTINUACAO:\s*\S", texts[cell.id])):
                    _append_continuation(rows, page, original[cell.id])
                    ignored.add(cell.id)
        used = set()
        date_cell = None
        for anchor, cells in _groups(lines, times, dates, boundaries, ignored, texts=texts, time_x=time_x, value_x=value_x,
                                     name_x=name_x, table_top=table_top, footer=footer, status_x=status_x, slope=slope):
            if cells is None:
                can_continue = False
                if anchor.id in dates:
                    date_cell = anchor
                    current = None
                elif anchor.id in boundaries:
                    section = boundaries[anchor.id]
                    if section is None:
                        current, date_cell = None, None
                continue
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", anchor.text.strip()):
                fail("Um horário InfinitePay está inválido. Confira a qualidade do documento.")
            top = anchor.bbox["top"]
            if anchor.id in dated:
                date_cell = dated[anchor.id]
                current = _date(date_cell.text)
            if current is None:
                fail()
            if bounds and not bounds[0] <= current <= bounds[1]:
                fail("Uma data InfinitePay está fora do período impresso. Confira o documento original.")
            matches = [item for item in financial if abs(item.bbox["top"] - top) < ROW]
            if len(matches) != 1 or matches[0].id in used:
                fail()
            value = matches[0]
            signed = _MONEY.fullmatch(value.text.strip())
            if not signed:
                fail("O valor InfinitePay está sem sinal explícito. Não foi possível confirmar a direção do lançamento.")
            used.add(value.id)
            settled, descriptions, status = posting_effect(
                cells, status_x=status_x, type_x=type_x, name_x=name_x, section=section, top=top,
            )
            predicate = " ".join(c.text for c in descriptions if name_x is None or abs(c.bbox["left"] - name_x) >= .04)
            if not settled and explicit_completion(predicate):
                fail(STATUS_ERROR)
            # A labelled return on a signed cash grid has to pass the
            # independent type, detail and direction check in _check_posting.
            returned = verify_cash_grid and upper(predicate) == "PIX DEVOLVIDO"
            order_note = re.fullmatch(r"\w+ PEDIDO (?:CANCELAD[OA]|RECUSAD[OA])", upper(predicate))
            if settled and unsettled_posting(predicate) and not (returned or order_note):
                fail(STATUS_ERROR)
            can_continue = settled
            if not settled:
                excluded.append(current)
                continue
            if not descriptions or not any(abs(item.bbox["top"] - top) < ROW for item in descriptions):
                fail(OWNER_ERROR)
            witnesses = [original[item.id] for item in [anchor, value, *descriptions, *status]]
            if date_cell:
                witnesses.append(original[date_cell.id])
            if any(word.text_type == "HANDWRITING" and word.id in value.word_ids for word in page.words):
                fail()
            amount = money(signed[2]) * (-1 if signed[1] == "-" else 1)
            row = _row(page.page_number, anchor.line_index, current, " ".join(item.text for item in descriptions), amount)
            rows.append(
                replace(
                    row,
                    source_regions=evidence_regions(page.page_number, witnesses, words=page.words),
                    source_line_refs=tuple((page.page_number, item.line_index) for item in witnesses),
                )
            )
        if len(used) != len(financial):
            fail()
    if not rows and excluded:
        fail(STATUS_ERROR)
    if not rows or any(a.transaction.date > b.transaction.date for a, b in zip(rows, rows[1:])):
        fail()
    return VerifiedStatement(rows, INFINITEPAY, None, None,
                             visual_text="\n".join(headers) if has_recipient else None,
                             visual_pages=tuple(headers) if has_recipient else (),
                             unposted_count=len(excluded), statement_owner=account, unsettled_dates=tuple(excluded),
                             partial=validate_statement_completeness(["\n".join(line.text for line in page.lines)
                                                                      for page in extraction.pages]))
