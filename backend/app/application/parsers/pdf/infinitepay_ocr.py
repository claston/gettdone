"""Signed movement report, including rotated outlines and consecutive fragments."""

import re
from collections import defaultdict
from dataclasses import replace

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import counterparty_context
from app.application.parsers.pdf.row_geometry import bind_dates, nearest_row, row_slope, supported_slope
from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.parsers.posting_authority import PostingScope, section_effect, unsettled_posting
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
                if part and owner.setdefault(key, part) != part:
                    fail("O extrato contém contas diferentes. Confira a conta de cada lançamento.")
        else:
            continue
        metadata.add(item.id)
    return metadata, recipient


def _details(lines, times, metadata, sections, dates, time_x, value_x, table_top, footer, slope):
    """Bind each physical field once. A new date or section ends a wrapped line."""
    result = defaultdict(list)
    boundaries = [item.bbox["top"] for item in dates] + [y for y, _ in sections]
    for item in lines:
        x, y = item.bbox["left"], item.bbox["top"]
        if (item.id in metadata or not time_x + .045 < x < value_x - .05 or not table_top < y < footer
                or upper(item.text) in {"TIPO DE TRANSACAO", "NOME", "DETALHE"}):
            continue
        anchor = nearest_row(item, times, slope=slope, max_distance=.035)
        if anchor is None:
            fail("Não foi possível associar um detalhe à operação. Confira os horários e os nomes no extrato.")
        top = anchor.bbox["top"]
        if any(min(top, y) + .008 < cut < max(top, y) - .008 for cut in boundaries):
            fail("Um detalhe está entre grupos de lançamentos. Confira as datas e os horários no extrato.")
        result[anchor.id].append(item)
    return result


def _date(text):
    match = _DATE.fullmatch(upper(text))
    if not match:
        fail()
    return day(f"{match[1]}/{_MONTHS[match[2]]:02}/{match[3]}")


def parse_infinitepay(extraction):
    rows, current = [], None
    owner, headers = {}, []
    scope = PostingScope()
    has_recipient = False
    periods = set()
    for page in extraction.pages:
        for line in page.lines:
            matches = list(_DATE.finditer(upper(line.text)))
            if len(matches) == 2:
                periods.add(tuple(_date(match[0]) for match in matches))
    if len(periods) > 1:
        fail()
    bounds = next(iter(periods), None)
    if bounds and bounds[0] > bounds[1]:
        fail()
    for page in extraction.pages:
        original = {line.id: line for line in page.lines}
        labels = {upper(line.text): line for line in page.lines if line.bbox}
        if "HORA" not in labels or "VALOR (R$)" not in labels:
            fail()
        rotated = abs(labels["HORA"].bbox["top"] - labels["VALOR (R$)"].bbox["top"]) > 0.1
        lines = []
        for line in page.lines:
            if not line.bbox:
                if _MONEY.fullmatch(line.text.strip()):
                    fail()
                continue
            b = line.bbox
            box = {"left": 1 - b["top"] - b["height"], "top": b["left"], "width": b["height"], "height": b["width"]} if rotated else b
            lines.append(replace(line, bbox=box))
        labels = {upper(line.text): line for line in lines}
        time_x, value_x = labels["HORA"].bbox["left"], labels["VALOR (R$)"].bbox["left"]
        table_top = min(item.bbox["top"] for item in lines if upper(item.text) == "HORA")
        if not 0.03 < time_x < value_x - 0.2:
            fail()
        footer = min(
            (item.bbox["top"] for item in lines if "CENTRAL DE AJUDA" in upper(item.text) or "PAGINA " in upper(item.text)), default=1
        )
        times = sorted(
            [
                item
                for item in lines
                if re.fullmatch(r"\d{2}:\d{2}", item.text.strip()) and abs(item.bbox["left"] - time_x) < 0.04 and item.bbox["top"] < footer
            ],
            key=lambda item: item.bbox["top"],
        )
        dates = [item for item in lines if _DATE.fullmatch(upper(item.text)) and item.bbox["left"] < time_x - 0.02]
        if any(
            item.bbox["left"] < time_x - 0.02
            and table_top < item.bbox["top"] < footer
            and re.match(r"^\d{1,2}\s+[A-Z]{3}", upper(item.text))
            and _DATE.fullmatch(upper(item.text)) is None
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
        slope = row_slope([labels["HORA"], labels["VALOR (R$)"]])
        slope = supported_slope(times, financial, slope)
        dated = bind_dates(times, [item for item in dates if table_top < item.bbox["top"] < footer],
                           slope=slope, headings=True)
        metadata, recipient = _account_scope(lines, owner, table_top)
        has_recipient |= bool(recipient)
        headers.append("\n".join(line.text if line.id not in recipient else "" for line in page.lines))
        sections = sorted((line.bbox["top"], line.text) for line in lines
                          if line.bbox["left"] < time_x and line.bbox["top"] < footer
                          and section_effect(line.text) is not None)
        descriptions_by_time = _details(lines, times, metadata, sections, dates, time_x, value_x, table_top, footer, slope)
        section_index = 0
        date_source = None
        used = set()
        for anchor in times:
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", anchor.text.strip()):
                fail("Um horário InfinitePay está inválido. Confira a qualidade do documento.")
            top = anchor.bbox["top"]
            if anchor.id in dated:
                date_source = dated[anchor.id]
                current = _date(date_source.text)
            if current is None:
                fail()
            if bounds and not bounds[0] <= current <= bounds[1]:
                fail("Uma data InfinitePay está fora do período impresso. Confira o documento original.")
            matches = [item for item in financial if abs(item.bbox["top"] - top) < 0.008]
            if len(matches) != 1 or matches[0].id in used:
                fail()
            value = matches[0]
            signed = _MONEY.fullmatch(value.text.strip())
            if not signed:
                fail("O valor InfinitePay está sem sinal explícito. Não foi possível confirmar a direção do lançamento.")
            used.add(value.id)
            while section_index < len(sections) and sections[section_index][0] < top:
                scope.transition(sections[section_index][1])
                section_index += 1
            descriptions = sorted(descriptions_by_time[anchor.id], key=lambda item: (item.bbox["left"], item.bbox["top"]))
            if not descriptions or not any(abs(item.bbox["top"] - top) < 0.008 for item in descriptions):
                fail()
            # The Name column cannot supply the execution status.
            if "NOME" in labels and "DETALHE" in labels:
                start = labels["NOME"].bbox["left"] - .025
                end = labels["DETALHE"].bbox["left"] - .025
                predicate = " ".join(item.text for item in descriptions if not start <= item.bbox["left"] < end)
            else:
                predicate = " ".join(item.text for item in descriptions)
            if scope.excluded:
                scope.omit(predicate)
                continue
            if unsettled_posting(predicate):
                fail("Não foi possível confirmar a efetivação de uma operação. Confira o detalhe do lançamento no extrato.")
            witnesses = [original[item.id] for item in [anchor, value, *descriptions, *([date_source] if date_source else [])]]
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
        if sections:
            scope.transition(sections[-1][1])
    if not rows or any(a.transaction.date > b.transaction.date for a, b in zip(rows, rows[1:])):
        fail()
    return VerifiedStatement(rows, INFINITEPAY, None, None,
                             visual_text="\n".join(headers) if has_recipient else None,
                             visual_pages=tuple(headers) if has_recipient else (),
                             **scope.metrics(),
                             partial=validate_statement_completeness(["\n".join(line.text for line in page.lines)
                                                                      for page in extraction.pages]))
