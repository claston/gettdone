"""Bradesco monthly OCR: day/description/document/value and daily controls."""

import re
from bisect import bisect_left, bisect_right
from dataclasses import replace
from statistics import median

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.row_geometry import baseline, bind_dates, row_slope, supported_slope
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.pdf_document_segmentation import _statement_identity
from app.application.source_regions import evidence_regions
from app.application.structured_statement_detection import BRADESCO_MONTHLY_OCR

MONTHS = dict(zip(("JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO",
                   "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"), range(1, 13)))
VALUE = re.compile(rf"-?{NUMBER}-?")
COLUMNS = ("DIA", "HISTORICO", "N.DOCTO", "VALOR")
MONTH = re.compile(r"([A-Z]+)/(\d{4})")
COUNTER = re.compile(r"(?:PAGINA|FOLHA)\s*:?\s*(\d+)(?:\s+DE\s+|\s*/\s*)(\d+)")


def _heading(line):
    return upper(line.text).replace("N. DOCTO", "N.DOCTO")


def _in_value_column(line, value_x):
    # Long amounts can start to the left of the title, but still overlap it.
    left = line.bbox["left"]
    return left >= value_x - .04 or (left + line.bbox.get("width", 0) >= value_x and bool(VALUE.fullmatch(line.text)))


def _counter(lines, ordinate, height, last_value):
    for marker in reversed(lines):
        if not re.match(r"^(?:PAGINA|FOLHA)\b", upper(marker.text)):
            continue
        band = sorted((cell for cell in lines if abs(ordinate(cell) - ordinate(marker)) < height
                       and cell.bbox["left"] >= marker.bbox["left"]), key=lambda cell: cell.bbox["left"])
        match = COUNTER.fullmatch(upper(" ".join(cell.text for cell in band)))
        if match:
            bottom = ordinate(marker) - height if ordinate(marker) > last_value else 2
            return tuple(map(int, match.groups())), bottom
    return None, 2


def _weak(cells, words, exclude=None):
    return any(w.confidence is not None and w.confidence < 85 for cell in cells
               for w in [cell, *(words[key] for key in cell.word_ids if key in words and key != exclude)])


def _reading_order(cells, ordinate, band):
    """Read each visual line left to right, retaining the order of successive lines."""
    ordered = []
    start = 0
    while start < len(cells):
        stop = start + 1
        while stop < len(cells) and ordinate(cells[stop]) - ordinate(cells[start]) < band:
            stop += 1
        ordered.extend(sorted(cells[start:stop], key=lambda cell: cell.bbox["left"]))
        start = stop
    return ordered


def _check_amount_cells(body, values, value_edge, ordinate):
    # Textract can report a second box over the very same trailing stroke.
    # A detached sign or an unreadable amount must never become a positive
    # posting or a continuation of the preceding memo.
    claimed = {v.id for v in values}
    for cell in body:
        if cell.id in claimed or cell.bbox["left"] < value_edge:
            continue
        if cell.text == "-":
            matches = [v for v in values if v.text.endswith("-")
                       and abs(ordinate(v) - ordinate(cell)) < v.bbox["height"] / 2
                       and v.bbox["left"] <= cell.bbox["left"] < v.bbox["left"] + v.bbox.get("width", 0)]
            if len(matches) == 1:
                continue
        if _heading(cell) == "VALOR" or re.fullmatch(r"\d{2}/\d{2}", cell.text):
            continue
        fail("Não foi possível confirmar o valor ou o sinal de um lançamento. Confira a coluna de valores.")


def _text_warnings(description, documents, continuation, words, reference):
    reference_word = None
    if not documents:
        last = description[-1]
        linked = [words[key] for key in last.word_ids if key in words]
        if linked and linked[-1].text == reference:
            reference_word = linked[-1]
    warnings = []
    if _weak([*description, *continuation], words, reference_word.id if reference_word else None):
        warnings.append("ocr_description_confidence_unconfirmed")
    if _weak(documents, words) or (reference_word and reference_word.confidence is not None and reference_word.confidence < 85):
        warnings.append("ocr_reference_confidence_unconfirmed")
    return warnings


def _extend(row, cells, page, words):
    text = " ".join([row.transaction.description, *(c.text for c in cells)])
    warnings = ["ocr_description_confidence_unconfirmed"] if _weak(cells, words) else []
    return replace(row, transaction=replace(row.transaction, description=text),
                   warnings=list(dict.fromkeys([*row.warnings, *warnings])),
                   source_regions=[*row.source_regions, *evidence_regions(page.page_number, cells, words=page.words)],
                   source_line_refs=(*row.source_line_refs, *((page.page_number, c.line_index) for c in cells)))


def _body_slope(lines, headers):
    # Use independent control labels and numbered documents in printed order.
    # A skewed heading alone must not tilt an otherwise horizontal ledger.
    reference_x = headers["N.DOCTO"].bbox["left"]
    value_x = headers["VALOR"].bbox["left"]
    labels = [line for line in lines if upper(line.text) in ("SALDO EM", "SALDO ANTERIOR")
              or abs(line.bbox["left"] - reference_x) < .025 and re.fullmatch(r"\d{1,10}", line.text)]
    values = [line for line in lines if _in_value_column(line, value_x) and VALUE.fullmatch(line.text)]
    if len(labels) < len(values):
        merged = [line for line in lines if headers["HISTORICO"].bbox["left"] - .02 <= line.bbox["left"] < reference_x - .025
                  and re.fullmatch(r".+?\s+\d{1,10}", line.text)]
        if len(labels) + len(merged) == len(values):
            labels = sorted([*labels, *merged], key=baseline)
    if len(labels) == len(values) and len(values) >= 3:
        # Compare top, centre and bottom across both short and long spans.
        # The wrong edge implies different tilts for controls and documents.
        pairs = [(b.bbox["left"] - a.bbox["left"], b.bbox["top"] - a.bbox["top"],
                  b.bbox["height"] - a.bbox["height"]) for a, b in zip(labels, values)
                 if b.bbox["left"] - a.bbox["left"] > .05]
        if len(pairs) >= 3:
            candidates = []
            for edge in (0, .5, 1):
                tilt = median((dy + edge * dh) / dx for dx, dy, dh in pairs)
                if abs(tilt) < .08:
                    residual = sum(min(.01, abs(dy + edge * dh - dx * tilt)) for dx, dy, dh in pairs)
                    candidates.append((round(residual, 9), abs(tilt), tilt))
            if candidates:
                return min(candidates)[2]
    return supported_slope(values, labels, row_slope(list(headers.values())))


def parse_bradesco_monthly(extraction):
    rows, opening, running, current_date = [], None, None, None
    checks, last_control = 0, -1
    date_source = None
    visual, branches, accounts = [], set(), set()
    previous_headers = previous_month = previous_counter = opening_date = None
    differences = 0
    gap = False
    for physical, page in enumerate(extraction.pages, 1):
        number = page.page_number
        lines = sorted((line for line in page.lines if line.bbox), key=baseline)
        words = {w.id: w for w in page.words}
        headers = {label: next((line for line in lines if _heading(line) == label), None) for label in COLUMNS}
        local = any(headers.values())
        if not local and previous_headers:
            headers = previous_headers
        if not all(headers.values()):
            fail("Há uma página ilegível no extrato mensal Bradesco. Envie uma cópia nítida de todas as páginas.")
        date_x, description_x, document_x, value_x = [headers[label].bbox["left"] for label in headers]
        if not date_x < description_x < document_x < value_x:
            fail()
        slope = _body_slope(lines, headers)
        height = median(line.bbox["height"] for line in headers.values())

        # Validate once, then reuse the physical coordinate in row windows.
        coordinates = {line.id: baseline(line, slope) for line in lines}

        def ordinate(line):
            return coordinates[line.id]

        lines.sort(key=lambda line: (ordinate(line), line.bbox["left"]))
        visual.append("\n".join(line.text for line in lines))
        threshold = ordinate(headers["VALOR"]) + .5 * height if local else 2
        preamble = [line.text for line in lines if ordinate(line) < threshold]
        identities = [line for line in lines if re.match(r"^(?:AGENCIA|AG\.?|CONTA|C/C|CC)\b", upper(line.text))
                      and _statement_identity(line.text)]
        for text in [" ".join(preamble), *preamble, *(line.text for line in identities)]:
            if identity := _statement_identity(text):
                branch, account, _ = identity.split("|")
                accounts.add(account)
                if branch:
                    branches.add(branch)
        if len(branches) > 1 or len(accounts) > 1:
            fail("Há contas diferentes no extrato. Confira a agência e a conta de cada página.")
        months = []
        for line in lines:
            match = MONTH.fullmatch(upper(line.text))
            if match and match[1] in MONTHS:
                if _weak([line], words):
                    fail("Confira o mês e o ano da tabela no extrato.")
                months.append((ordinate(line), MONTHS[match[1]], int(match[2])))
        value_edge = (document_x + value_x) / 2
        values = [line for line in lines if (_in_value_column(line, value_x) or line.bbox["left"] > value_edge)
                  and VALUE.fullmatch(line.text)]
        if not values:
            fail()
        counter, bottom = _counter(lines, ordinate, height, ordinate(values[-1]))
        continued = not local or any(ordinate(v) < threshold for v in values)
        if continued:
            # The month at mid-sheet applies only below its own header.
            # Require independent evidence of adjacent sheets before carrying it.
            titles = [cell for cell in lines if upper(cell.text) == "EXTRATO MENSAL"]
            if (not previous_month or len(titles) != 1 or number != physical
                    or previous_counter != (physical - 1, len(extraction.pages))
                    or counter != (physical, len(extraction.pages))
                    or not any(upper(cell.text) == "BRADESCO" and ordinate(cell) < ordinate(values[0]) for cell in lines)
                    or ordinate(titles[0]) >= ordinate(values[0])):
                fail("Não foi possível confirmar a sequência das páginas. Confira o período e a conta no extrato.")
            threshold = ordinate(titles[0]) + .5 * height
            months.insert(0, (-1, *previous_month))
        if not months:
            fail()
        for _, month, year in months:
            if previous_month and year * 12 + month - previous_month[1] * 12 - previous_month[0] > 1:
                gap = True
            previous_month = month, year
        previous_headers, previous_counter = headers, counter
        body = [line for line in lines if ordinate(line) > threshold and line not in identities]
        if any(ordinate(v) <= threshold or ordinate(v) >= bottom for v in values):
            fail()
        for title in (cell for cell in lines if _heading(cell) == "DIA"
                      and abs(cell.bbox["left"] - date_x) < (description_x - date_x) / 2):
            start = max((ordinate(v) for v in values if ordinate(v) < ordinate(title)), default=0)
            # Before any month, only an undated opening can pass the row
            # checks below. Its position needs no calendar interpretation.
            if physical == 1 and not start and ordinate(title) < months[0][0]:
                continue
            if len({(m, y) for pos, m, y in months if start < pos < ordinate(title)}) != 1:
                fail("Não foi possível confirmar o mês da nova tabela. Confira o período no extrato.")
        if _weak(values, words):
            fail("Um valor do extrato mensal Bradesco está ilegível. Envie uma cópia mais nítida.")
        # A memo such as FOLHA 13 SALARIO must never truncate the ledger.
        footer_y = min((ordinate(line) for line in body if ordinate(line) > ordinate(values[-1])
                        and re.fullmatch(r"(?:PAGINA|FOLHA)\s*:?\s*\d+(?:(?:\s+DE\s+|\s*/\s*)\d+)?"
                                         r"|(?:CENTRAL DE ATENDIMENTO|SAC BRADESCO|OUVIDORIA BRADESCO)(?:[ :].*)?",
                                         upper(line.text))), default=2)
        footer_y = min(footer_y, bottom)
        body = [line for line in body if ordinate(line) < footer_y]
        _check_amount_cells(body, values, value_edge, ordinate)
        positions = [ordinate(line) for line in body]
        date_edge = (date_x + description_x) / 2
        date_start = date_x - (description_x - date_x) / 2
        dates = [line for line in body if line.bbox["left"] < date_edge and upper(line.text) != "DIA"
                 and (line.bbox["left"] >= date_start or line.bbox["left"] + line.bbox.get("width", 0) >= date_x)
                 and not re.fullmatch(r"[A-Z]+/\d{4}", upper(line.text))]
        if any((date_edge <= line.bbox["left"] < description_x
                or line.bbox["left"] < date_start < line.bbox["left"] + line.bbox.get("width", 0) < date_x)
               and re.fullmatch(r"\d{1,2}", line.text) for line in body):
            fail("Um dia está entre as colunas de data e histórico. Confira o extrato.")
        if (any(not re.fullmatch(r"\d{1,2}", line.text) for line in dates) or _weak(dates, words)
                or any(not line.bbox and re.fullmatch(r"\d{1,2}", line.text) for line in page.lines)):
            fail("Um dia do extrato está ilegível. Confira a coluna de datas no original.")
        month_labels = [line for line in body if MONTH.fullmatch(upper(line.text))]
        if any(MONTH.fullmatch(upper(line.text))[1] not in MONTHS for line in month_labels):
            fail()
        assigned = bind_dates([*values, *month_labels], dates, slope=slope, sparse=True)
        if any(line.id in assigned for line in month_labels):
            fail("Um dia está junto à mudança de mês. Confira as datas no extrato.")
        height = median(line.bbox["height"] for line in values)
        band = min(.68 * height, min(((ordinate(b) - ordinate(a)) / 2 for a, b in zip(values, values[1:])), default=height))
        # Check the reference column independently of monetary recognition,
        # including rows above the first calendar heading on later sheets.
        anchors = [ordinate(v) for v in values]
        for cell in lines:
            if (abs(cell.bbox["left"] - document_x) >= .025 or not re.fullmatch(r"\d{3,10}", cell.text)
                    or ordinate(cell) >= footer_y or physical == 1 and ordinate(cell) <= threshold):
                continue
            index = bisect_left(anchors, ordinate(cell))
            if not any(abs(y - ordinate(cell)) < band for y in anchors[max(0, index - 1):index + 1]):
                fail("Há um número de documento sem valor associado. Confira os lançamentos no extrato.")
        if continued:
            prefix = [line for line in body if ordinate(line) < ordinate(values[0]) - band
                      and description_x - .02 <= line.bbox["left"] < value_x - .04
                      and not re.match(r"^(?:AGENCIA|CONTA|TITULAR|EMISSAO)\b(?! DE )", upper(line.text))]
            if prefix:
                if not current_date or not rows or any(ordinate(values[0]) - ordinate(c) > 6 * height
                                                       or MONTH.fullmatch(upper(c.text)) for c in prefix):
                    fail()
                rows[-1] = _extend(rows[-1], _reading_order(prefix, ordinate, band), page, words)
        for value_index, value in enumerate(values):
            y = ordinate(value)
            window = body[bisect_left(positions, y - band):bisect_right(positions, y + band)]
            nearby = [line for line in window if line.bbox["left"] >= date_edge and abs(ordinate(line) - y) < band]
            nearby.sort(key=lambda line: line.bbox["left"])
            printed = assigned.get(value.id)
            label = upper(" ".join(line.text for line in nearby if line is not value
                                   and description_x - .02 <= line.bbox["left"] < value_x - .04))
            token = value.text
            if token.startswith("-") and token.endswith("-"):
                fail()
            amount = money(token.strip("-")) * (-1 if "-" in token else 1)
            applicable = [month for month in months if month[0] < y]
            if label == "SALDO ANTERIOR":
                if opening is not None or rows or (printed and not applicable):
                    fail()
                if printed:
                    _, month, year = applicable[-1]
                    opening_date = day(f"{int(printed.text):02d}/{month:02d}/{year}")
                opening = running = amount
                continue
            if not applicable:
                fail()
            _, month, year = applicable[-1]
            if label.startswith("SALDO EM"):
                control = re.fullmatch(r"SALDO EM (\d{2}/\d{2})", label)
                if (printed or not control or current_date is None
                        or control[1] != current_date[8:10] + "/" + current_date[5:7]
                        or current_date[:7] != f"{year:04d}-{month:02d}"
                        or not rows):
                    fail("Os lançamentos do extrato mensal Bradesco não fecham com os saldos impressos.")
                if running != amount:
                    financial_mismatch("Os lançamentos do extrato mensal Bradesco não fecham com os saldos impressos.")
                    differences += 1
                rows[-1] = replace(rows[-1], running_balance=float(amount))
                # The next interval starts at this printed control. The shared
                # review policy retains the mismatch; never invent a movement.
                running = amount
                last_control = len(rows) - 1
                checks += 1
                current_date = date_source = None
                continue
            if opening is None:
                fail()
            if printed:
                current_date = day(f"{int(printed.text):02d}/{month:02d}/{year}")
                if (rows and current_date < rows[-1].transaction.date) or (opening_date and current_date < opening_date):
                    fail()
                date_source = printed
            if not current_date or current_date[:7] != f"{year:04d}-{month:02d}":
                fail("Falta o dia de um lançamento. Confira a data após o último saldo ou a mudança de mês.")
            documents = [line for line in nearby if abs(line.bbox["left"] - document_x) < .025
                          and re.fullmatch(r"\d{1,10}", line.text)]
            description_cells = [line for line in nearby if description_x - .02 <= line.bbox["left"] < document_x - .025]
            # For a detached day the document and the first memo line must
            # independently corroborate the baseline of the isolated amount.
            if printed and abs(ordinate(printed) - y) > 1.25 * height:
                if not documents or not description_cells or any(abs(ordinate(line) - y) > .35 * height
                                                                 for line in (documents[0], description_cells[0])):
                    fail("Não foi possível confirmar o dia pelo documento e pelo histórico. Confira a linha no extrato.")
            references = [line.text for line in documents]
            description = " ".join(line.text for line in description_cells)
            if not references:
                combined = re.fullmatch(r"(.+?)\s+(\d{1,10})", description)
                if combined:
                    description, reference = combined.groups()
                    references = [reference]
            if len(references) != 1 or not description:
                fail("Um valor do extrato mensal Bradesco não tem documento e data associados.")
            next_y = ordinate(values[value_index + 1]) if value_index + 1 < len(values) else min(footer_y, y + 6 * height)
            between = body[bisect_left(positions, y + band):bisect_left(positions, next_y - band)]
            continuation = [line for line in between if description_x - .02 <= line.bbox["left"] < value_x - .04
                            and _heading(line) not in headers
                            and (value_index + 1 < len(values)
                                 or not re.match(r"^(?:AGENCIA|CONTA|TITULAR|EMISSAO)\b(?! DE )", upper(line.text)))
                            and not MONTH.fullmatch(upper(line.text))]
            continuation = _reading_order(continuation, ordinate, band)
            description = " ".join([description, *(line.text for line in continuation)])
            cells = [*nearby, *continuation, *([printed] if printed else [])]
            row = _row(number, value.line_index, current_date, description.strip(), amount, reference=references[0])
            warnings = _text_warnings(description_cells, documents, continuation, words, references[0])
            row = replace(row, warnings=warnings, source_regions=evidence_regions(number, cells, words=page.words),
                          source_line_refs=tuple((cell.page_number, cell.line_index)
                                                 for cell in [*nearby, *continuation, date_source]))
            rows.append(row)
            running += amount
    if not rows or not checks or last_control != len(rows) - 1:
        fail()
    return VerifiedStatement(rows, BRADESCO_MONTHLY_OCR, opening, running, partial=gap,
                             printed_interval_discrepancies=differences, validation_failed=bool(differences),
                             printed_balance_checks=checks, candidate_rows=len(rows), balances_are_printed=True,
                             visual_text="\n".join(visual), visual_pages=tuple(visual))
