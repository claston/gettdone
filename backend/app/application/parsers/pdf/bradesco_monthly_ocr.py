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


def _body_slope(lines, headers):
    # Use independent control labels and numbered documents in printed order.
    # A skewed heading alone must not tilt an otherwise horizontal ledger.
    reference_x = headers["N.DOCTO"].bbox["left"]
    value_x = headers["VALOR"].bbox["left"]
    labels = [line for line in lines if upper(line.text) in ("SALDO EM", "SALDO ANTERIOR")
              or abs(line.bbox["left"] - reference_x) < .025 and re.fullmatch(r"\d{1,10}", line.text)]
    values = [line for line in lines if line.bbox["left"] >= value_x - .04 and VALUE.fullmatch(line.text)]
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
    for page in extraction.pages:
        number = page.page_number
        lines = sorted((line for line in page.lines if line.bbox), key=baseline)
        headers = {label: next((line for line in lines if upper(line.text) == label), None)
                   for label in ("DIA", "HISTORICO", "N.DOCTO", "VALOR")}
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
        preamble = [line.text for line in lines if ordinate(line) < ordinate(headers["DIA"])]
        for text in [" ".join(preamble), *preamble]:
            if identity := _statement_identity(text):
                branch, account, _ = identity.split("|")
                accounts.add(account)
                if branch:
                    branches.add(branch)
        if len(branches) > 1 or len(accounts) > 1:
            fail("Há contas diferentes no extrato. Confira a agência e a conta de cada página.")
        months = []
        for line in lines:
            match = re.fullmatch(r"([A-Z]+)/([0-9]{4})", upper(line.text))
            if match and match[1] in MONTHS:
                months.append((ordinate(line), MONTHS[match[1]], int(match[2])))
        if not months:
            fail()
        body = [line for line in lines if ordinate(line) > ordinate(headers["VALOR"]) + .5 * height]
        values = [line for line in body if line.bbox["left"] >= value_x - .04 and re.search(r"\d[,.]\d", line.text)]
        if any(not VALUE.fullmatch(line.text) or line.confidence is not None and line.confidence < 85 for line in values):
            fail("Um valor do extrato mensal Bradesco está ilegível. Envie uma cópia mais nítida.")
        if not values:
            fail()
        # A memo such as FOLHA 13 SALARIO must never truncate the ledger.
        footer_y = min((ordinate(line) for line in body if ordinate(line) > ordinate(values[-1])
                        and re.fullmatch(r"(?:PAGINA|FOLHA)\s*:?\s*\d+(?:(?:\s+DE\s+|\s*/\s*)\d+)?"
                                         r"|(?:CENTRAL DE ATENDIMENTO|SAC BRADESCO|OUVIDORIA BRADESCO)(?:[ :].*)?",
                                         upper(line.text))), default=2)
        body = [line for line in body if ordinate(line) < footer_y]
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
        if (any(not re.fullmatch(r"\d{1,2}", line.text) or line.confidence is not None and line.confidence < 85
                for line in dates) or any(not line.bbox and re.fullmatch(r"\d{1,2}", line.text) for line in page.lines)):
            fail("Um dia do extrato está ilegível. Confira a coluna de datas no original.")
        month_labels = [line for line in body if re.fullmatch(r"[A-Z]+/\d{4}", upper(line.text))]
        assigned = bind_dates([*values, *month_labels], dates, slope=slope, sparse=True)
        if any(line.id in assigned for line in month_labels):
            fail("Um dia está junto à mudança de mês. Confira as datas no extrato.")
        height = median(line.bbox["height"] for line in values)
        band = min(.68 * height, min(((ordinate(b) - ordinate(a)) / 2 for a, b in zip(values, values[1:])), default=height))
        for value_index, value in enumerate(values):
            y = ordinate(value)
            window = body[bisect_left(positions, y - band):bisect_right(positions, y + band)]
            nearby = [line for line in window if line.bbox["left"] >= date_edge and abs(ordinate(line) - y) < band]
            nearby.sort(key=lambda line: line.bbox["left"])
            printed = assigned.get(value.id)
            label = upper(" ".join(line.text for line in nearby if description_x - .02 <= line.bbox["left"] < value_x - .04))
            token = value.text
            if token.startswith("-") and token.endswith("-"):
                fail()
            amount = money(token.strip("-")) * (-1 if "-" in token else 1)
            if "SALDO ANTERIOR" in label:
                if opening is not None or rows or printed:
                    fail()
                opening = running = amount
                continue
            if label.startswith("SALDO EM"):
                date_cells = [line for line in nearby if re.fullmatch(r"\d{2}/\d{2}", line.text)]
                if (printed or len(date_cells) != 1 or current_date is None
                        or date_cells[0].text != current_date[8:10] + "/" + current_date[5:7]
                        or not rows):
                    fail("Os lançamentos do extrato mensal Bradesco não fecham com os saldos impressos.")
                if running != amount:
                    financial_mismatch("Os lançamentos do extrato mensal Bradesco não fecham com os saldos impressos.")
                rows[-1] = replace(rows[-1], running_balance=float(amount))
                # The next interval starts at this printed control. The shared
                # review policy retains the mismatch; never invent a movement.
                running = amount
                last_control = len(rows) - 1
                checks += 1
                current_date = date_source = None
                continue
            applicable = [month for month in months if month[0] < y]
            if not applicable or opening is None:
                fail()
            _, month, year = applicable[-1]
            if printed:
                current_date = day(f"{int(printed.text):02d}/{month:02d}/{year}")
                if rows and current_date < rows[-1].transaction.date:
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
                            and upper(line.text) not in headers
                            and (value_index + 1 < len(values)
                                 or not re.match(r"^(?:AGENCIA|CONTA|TITULAR|EMISSAO)\b(?! DE )", upper(line.text)))
                            and not re.fullmatch(r"\d{2}/\d{2}|[A-Za-z]+/\d{4}", line.text)]
            description = " ".join([description, *(line.text for line in continuation)])
            cells = [*nearby, *continuation, *([printed] if printed else [])]
            row = _row(number, value.line_index, current_date, description.strip(), amount, reference=references[0])
            row = replace(row, source_regions=evidence_regions(number, cells, words=page.words),
                          source_line_refs=tuple((cell.page_number, cell.line_index)
                                                 for cell in [*nearby, *continuation, date_source]))
            rows.append(row)
            running += amount
    if not rows or not checks or last_control != len(rows) - 1:
        fail()
    return VerifiedStatement(rows, BRADESCO_MONTHLY_OCR, opening, running,
                             printed_balance_checks=checks, candidate_rows=len(rows), balances_are_printed=True,
                             visual_text="\n".join(visual), visual_pages=tuple(visual))
