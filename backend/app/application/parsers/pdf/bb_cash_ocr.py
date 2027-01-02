"""Banco do Brasil cash columns from the auto-service print template."""

import calendar
import re
from dataclasses import replace
from decimal import Decimal
from statistics import median

from app.application.monetary_trace import observe
from app.application.normalization.ocr_numeric_separators import normalize_ocr_numeric_separators
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.bb_cash_controls import is_pending_deposit
from app.application.parsers.pdf.bb_native_appendix import cash_schedule, check_cash_scope
from app.application.parsers.pdf.cash_section import unposted_status
from app.application.parsers.pdf.followup_ocr import _headers, _source
from app.application.parsers.pdf.page_financial_fragments import preceding_page_amounts
from app.application.parsers.pdf.row_geometry import local_row_slopes, nearest_row, row_slope
from app.application.parsers.pdf.statement_completeness import validate_statement_completeness
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money, optional_control_day

LAYOUT = "banco_do_brasil_autoatendimento_cd_ocr_v1"
_PREFIX = r"(?:[+\-−]\s*)?"
_MONEY = re.compile(rf"{_PREFIX}({NUMBER}|\d+\.\d{{2}})\s*(?:[Il|1]\s*(?=[CD]|$))?([CD]|(?<=\s)0)?(?:\s+&)?", re.IGNORECASE)
_PENDING_AMOUNT = re.compile(rf"{NUMBER}\s*\*")


def _directional_value(cell, magnitude, direction):
    debit = direction.upper() == "D"
    prefix = cell.text.strip()[0]
    if prefix in {"+", "-", "−"} and (prefix in {"-", "−"}) != debit:
        fail("O sinal e a indicação de crédito ou débito deste valor divergem. Confira o valor no documento original.")
    return magnitude * (-1 if debit else 1)


def _duplicated_sign_stroke(page, cell):
    """A low-confidence trailing 1 overlaps an independently printed C/D word.

    This does not authorize rounding a three-decimal amount. The reader also
    requires an independent printed running balance before accepting a row.
    """
    words = [word for word in page.words if word.id in cell.word_ids]
    if len(words) != 2 or any(not word.bbox or word.text_type != "PRINTED" for word in words):
        return False
    numbers = [word for word in words if re.fullmatch(rf"{NUMBER}1", word.text)]
    signs = [word for word in words if word.text.upper() in {"C", "D"}]
    if len(numbers) != 1 or len(signs) != 1:
        return False
    number, sign = numbers[0], signs[0]
    return (number.confidence is not None and number.confidence < 85
            and sign.confidence is not None and sign.confidence >= 90
            and cell.text.replace(" ", "").upper() == number.text + sign.text.upper()
            and abs(number.bbox["top"] - sign.bbox["top"]) < .006
            and 0 < number.bbox["left"] + number.bbox["width"] - sign.bbox["left"] <= .006)


def _columns(page):
    keys = ("HISTORICO", "DOCUMENTO", "VALOR R$", "SALDO")
    columns = _headers(page, keys)
    if columns:
        return columns
    from app.application.parsers.pdf.native_table_source import native_header_columns

    optional = native_header_columns(page, ("HISTORICO", "VALOR R$", "SALDO"))
    if optional and not any(upper(item.text) == "DOCUMENTO" for item in [*page.lines, *page.words]):
        return optional
    others = _headers(page, keys[1:])
    if not others:
        # Native exports can join several headings into one LINE; WORD
        # positions still identify each printed column on the same baseline.
        documents = [word for word in page.words if word.bbox and upper(word.text) == "DOCUMENTO"]
        if len(documents) != 1:
            return None
        baseline = documents[0].bbox["top"]
        result = {}
        for key in keys:
            candidates = [word for word in page.words if word.bbox and upper(word.text) == key.split()[0]
                          and abs(word.bbox["top"] - baseline) < .006]
            if len(candidates) != 1:
                return None
            result[key] = candidates[0].bbox["left"]
        if list(result.values()) != sorted(result.values()):
            return None
        return result
    headers = [line for line in page.lines if line.bbox and upper(line.text) == "DOCUMENTO"]
    candidates = [word for word in page.words if word.bbox and upper(word.text) == "HISTORICO"
                  and len(headers) == 1 and abs(word.bbox["top"] - headers[0].bbox["top"]) < .006
                  and word.bbox["left"] < others["DOCUMENTO"]]
    if len(candidates) == 1:
        return {**others, "HISTORICO": candidates[0].bbox["left"]}
    return None


def _brl_posting_header(page, first_date):
    """Require Valor R$ in the same printed header as the posting columns."""
    anchors = [word for word in page.words if word.bbox and upper(word.text) == "HISTORICO"
               and word.bbox["top"] < first_date]
    # An earlier limits table can have the same headings in a different unit.
    for anchor in sorted(anchors, key=lambda word: word.bbox["top"], reverse=True):
        words = sorted((word for word in page.words if word.bbox and
                        abs(word.bbox["top"] - anchor.bbox["top"]) < max(.002, anchor.bbox["height"] * .4)),
                       key=lambda word: word.bbox["left"])
        labels = [upper(word.text) for word in words]
        if "VALOR" in labels and "SALDO" in labels:
            value = labels.index("VALOR")
            return (labels.count("VALOR") == 1 and labels.index("HISTORICO") < value
                    and labels[value+1:labels.index("SALDO")] == ["R$"])
    return False


def _column_lines(page, columns):
    """Separate merged column cells using their words, retaining source line IDs."""
    result = []
    for line in page.lines:
        if not line.bbox:
            continue
        words = sorted([word for word in page.words if word.id in line.word_ids and word.bbox],
                       key=lambda word: word.bbox["left"])
        if words and (line.bbox["left"] >= columns["DOCUMENTO"] - .07
                      or any(word.bbox["left"] >= columns["VALOR R$"] - .035 for word in words)):
            groups = {}
            previous_word = previous_column = None
            for word in words:
                x = word.bbox["left"]
                column = ("balance" if x >= columns["SALDO"] - .03 else "amount" if x >= columns["VALOR R$"] - .035
                          else "document" if x >= columns["DOCUMENTO"] - .07 else "history")
                # Financial values are right aligned; their left edge moves
                # with the number of digits and can precede the balance heading.
                if _MONEY.fullmatch(word.text.strip()) and x >= columns["VALOR R$"] - .035:
                    column = "balance" if x + word.bbox["width"] >= columns["SALDO"] - .005 else "amount"
                if (word.text.upper() in {"C", "D"} and previous_word is not None
                        and _MONEY.fullmatch(previous_word.text.strip())
                        and abs(word.bbox["top"] - previous_word.bbox["top"]) < .006
                        and -.006 <= x - (previous_word.bbox["left"] + previous_word.bbox["width"]) < .025):
                    column = previous_column
                if (word.text == "*" and previous_column == "amount" and previous_word is not None
                        and re.fullmatch(NUMBER, previous_word.text.strip())
                        and abs(word.bbox["top"] - previous_word.bbox["top"]) < .006
                        and 0 <= x - (previous_word.bbox["left"] + previous_word.bbox["width"]) < .025):
                    column = "amount"
                groups.setdefault(column, []).append(word)
                previous_word, previous_column = word, column
            if len(groups) > 1:
                for role, group in groups.items():
                    if group[0].bbox["left"] < columns["HISTORICO"] - .02:
                        group = [word for word in group if word.bbox["left"] >= columns["HISTORICO"] - .02]
                    if not group:
                        continue
                    left = min(word.bbox["left"] for word in group)
                    right = max(word.bbox["left"] + word.bbox["width"] for word in group)
                    result.append(replace(line, id=line.id + ":" + role, text=" ".join(word.text for word in group),
                                          bbox={**line.bbox, "left": left, "width": right-left},
                                          word_ids=tuple(word.id for word in group)))
                continue
        if line.bbox["left"] < columns["HISTORICO"] - .02 < line.bbox["left"] + line.bbox["width"]:
            words = [word for word in words if columns["HISTORICO"] - .02 <= word.bbox["left"] < columns["DOCUMENTO"] - .07]
            if words:
                left = min(word.bbox["left"] for word in words)
                right = max(word.bbox["left"] + word.bbox["width"] for word in words)
                line = replace(line, text=" ".join(word.text for word in words), bbox={**line.bbox, "left": left, "width": right-left})
        result.append(line)
    normalized = []
    for line in result:
        pair = re.fullmatch(rf"({_PREFIX}{NUMBER}\s*[CD*])\s+({_PREFIX}{NUMBER}\s*[CD]?)", line.text.strip(), re.I)
        if pair is None:
            # OCR can join the amount and balance into one WORD without a
            # separator. Only two complete, explicitly signed tokens spanning
            # both columns are recoverable; keep their shared original region.
            pair = re.fullmatch(rf"({_PREFIX}{NUMBER}\s*[CD])\s*({_PREFIX}{NUMBER}\s*[CD])", line.text.strip(), re.I)
            if pair and (
                line.bbox["left"] < columns["VALOR R$"] - .035
                or line.bbox["left"] + line.bbox["width"] < columns["SALDO"] - .005
                or any(word.id in line.word_ids and word.text_type == "HANDWRITING" for word in page.words)
            ):
                fail("Não foi possível separar o valor e o saldo impressos nesta linha.")
        if pair:
            if (line.bbox["left"] > columns["VALOR R$"] + .06
                    or line.bbox["left"] + line.bbox["width"] < columns["SALDO"] - .03):
                fail("A célula BB mesclada não cobre as duas colunas financeiras.")
            normalized.extend(replace(line, id=line.id + ":" + role, text=value)
                              for role, value in (("amount", pair[1]), ("balance", pair[2])))
        else:
            normalized.append(line)
    return _attach_pending_markers(normalized, columns)


def _attach_pending_markers(lines, columns):
    """A detached printed star belongs only to one adjacent unsigned amount.

    This restores geometry, not financial meaning: the row must still have an
    explicit blocked-deposit description before it may be excluded from cash.
    """
    attached, markers = {}, set()
    for marker in lines:
        if marker.text.strip() != "*" or marker.bbox["left"] < columns["VALOR R$"] - .035:
            continue
        candidates = [cell for cell in lines if re.fullmatch(NUMBER, cell.text.strip())
                      and cell.bbox["left"] >= columns["VALOR R$"] - .035
                      and (cell.id.endswith(":amount")
                           or cell.bbox["left"] + cell.bbox["width"] < columns["SALDO"] - .005)
                      and abs(marker.bbox["top"] - cell.bbox["top"]) < .006
                      and 0 <= marker.bbox["left"] - (cell.bbox["left"] + cell.bbox["width"]) < .025]
        if not candidates:
            continue
        if len(candidates) != 1 or candidates[0].id in attached:
            fail("O asterisco BB não pode ser associado a um único valor de depósito.")
        cell = candidates[0]
        right = marker.bbox["left"] + marker.bbox["width"]
        attached[cell.id] = replace(cell, text=cell.text + " *",
            bbox={**cell.bbox, "width": right - cell.bbox["left"]},
            word_ids=(*cell.word_ids, *marker.word_ids))
        markers.add(marker.id)
    return [attached.get(line.id, line) for line in lines if line.id not in markers]


def is_bb_cash_ocr(text):
    normalized = upper(text)
    return (
        "CLIENTE CONTA ATUAL" in normalized.replace(" - ", " ")
        and "BALANCETE" in normalized
        and "AG. ORIGEM" in normalized
        and "VALOR R$" in normalized
        and "SALDO" in normalized
    )


def labelled_header(extraction):
    """The auto-service header pairs labels and values across separate OCR lines."""
    if not extraction or not extraction.pages or extraction.provider != "aws_textract":
        return {}
    lines = [item for item in extraction.pages[0].lines if item.bbox]
    headings = [item.bbox["top"] for item in lines if upper(item.text) == "DOCUMENTO"]
    if len(headings) != 1:
        return {}
    fields = []
    for role in ("AGENCIA", "CONTA CORRENTE", "PERIODO DO EXTRATO"):
        labels = [line for page in extraction.pages for line in page.lines
                  if line.bbox and line.bbox["left"] < .2 and upper(line.text) == role]
        if role == "PERIODO DO EXTRATO" and not labels:
            starts = [line for line in lines if upper(line.text) == "PERIODO DO" and line.bbox["left"] < .2]
            if len(starts) != 1:
                return {}
            start = starts[0].bbox
            ends = [line for line in lines if upper(line.text) == "EXTRATO"
                    and abs(line.bbox["left"]-start["left"]) < .005
                    and .004 < line.bbox["top"]-start["top"] < .018 and line.bbox["top"] < headings[0]]
            if len(ends) != 1:
                return {}
            labels = [replace(starts[0], bbox={**start, "top": (start["top"]+ends[0].bbox["top"])/2})]
        if len(labels) != 1 or labels[0].page_number != 1 or labels[0].bbox["top"] >= headings[0]:
            return {}
        label = labels[0].bbox
        aligned = [item for item in lines if abs(item.bbox["top"]-label["top"]) < .004
                   and item.bbox["left"] > label["left"]+label["width"]]
        if role == "CONTA CORRENTE" and len(aligned) == 2:
            value, holder = sorted(aligned, key=lambda c: c.bbox["left"])
            if (re.fullmatch(r"\d{1,12}-[\dX]", upper(value.text))
                    and re.fullmatch(r"[A-Z][A-Z .&'-]+", upper(holder.text))
                    and upper(holder.text) not in {"CONTA CORRENTE", "AGENCIA", "CONTA", "EXTRATO"}
                    and holder.bbox["left"] > value.bbox["left"]+value.bbox["width"]):
                aligned = [value]
        if len(aligned) != 1:
            return {}
        fields.append((label["top"], aligned[0].bbox["left"], upper(aligned[0].text)))
    if not (fields[0][0] < fields[1][0] < fields[2][0]) or max(x for _, x, _ in fields)-min(x for _, x, _ in fields) > .01:
        return {}
    branch, account, period = (text for _, _, text in fields)
    facts = {}
    # OCR may join the first letter of the name to a numeric check digit.
    # An adjacent X could be part of a name. Require a boundary in that case.
    match = re.fullmatch(r"(\d{1,12}(?:\.\d{3})*-(?:\d|X(?=\s|$)))(?:\s*[A-Z]{2}.*)?", account)
    if re.fullmatch(r"\d{3,6}-[\dX]", branch) and match and not re.search(r"[*•]", account):
        facts.update(bank_branch=branch, account_number=match[1])
    month = re.fullmatch(r"(0?[1-9]|1[0-2])(?:\s*/\s*|\s+)((?:19|20)\d{2})", period)
    if month:
        m, y = int(month[1]), int(month[2])
        facts["period"] = (f"{y}-{m:02d}-01", f"{y}-{m:02d}-{calendar.monthrange(y, m)[1]}")
    return facts


def _limit_summary(lines):
    """A credit-cost schedule has prices and a due date outside the book column."""
    labels = [upper(line.text) for line in lines]
    return (any(re.search(r"\bLIMITE\b", label) for label in labels)
            and any(re.search(r"\b(?:CET|CUSTO EFETIVO TOTAL)\b", label) for label in labels)
            and not any(re.match(rf"(?:{DATE}\s+|\d{{3}}\s+[A-Z])", label)
                        or "SALDO ANTERIOR" in label or "BALANCETE" in label for label in labels))


def _repeated_history_heading(item, lines, columns):
    # A lone "Histórico" can be a real continuation. Require the complete
    # heading on the same baseline, aligned with the previously bound grid.
    if upper(item.text) != "HISTORICO" or abs(item.bbox["left"] - columns["HISTORICO"]) > .015:
        return False
    return all(any(upper(other.text) == key
                   and abs(other.bbox["top"] - item.bbox["top"]) < .005
                   and abs(other.bbox["left"] - columns[key]) < .015 for other in lines)
               for key in ("DOCUMENTO", "VALOR R$", "SALDO"))


def _browser_title(line, lines, first):
    if upper(line.text) != "BANCO DO BRASIL" or not .4 < line.bbox["left"] < .65:
        return False
    stamp = re.compile(rf"{DATE},\s*\d{{2}}:\d{{2}}(?::\d{{2}})?")
    times = [c for c in lines if c.bbox and c.bbox["left"] < .12 and stamp.fullmatch(c.text)
             and abs(c.bbox["top"]-line.bbox["top"]) < .005]
    return (len(times) == 1 and any(c.bbox and c.text == times[0].text and c.bbox["top"] < .12 for c in first.lines)
            and any(c.bbox and upper(c.text) == "BANCO DO BRASIL" and c.bbox["top"] < .12
                    and abs(c.bbox["left"]-line.bbox["left"]) < .015 for c in first.lines))


def _adjacent_movement_dates(first, lines):
    """Narrow browser prints may put both printed dates left of the old cut."""
    dated = [c for c in lines if re.fullmatch(DATE, c.text)]
    book = [c for c in dated if c.bbox["left"] < .13]
    # A malformed or merged date is evidence of a populated movement
    # column. It must never be treated as an empty cell by the fallback.
    for cell in lines:
        if not .13 <= cell.bbox["left"] < .29 or re.fullmatch(DATE, cell.text):
            continue
        if (re.search(r"^[\dOIl?X]{1,2}\s*(?:/|[.-]\s*[\dOIl?X]{1,2}\s*[.-])", cell.text.strip(), re.I)
                and any(.035 < cell.bbox["left"] - c.bbox["left"]
                        and abs(cell.bbox["top"] - c.bbox["top"]) < .008 for c in book)):
            fail("A data de movimento está incompleta ou misturada a outro campo. Confira as datas no extrato.")
    near = [c for c in dated if .13 <= c.bbox["left"] <= .17]
    if not near or not any(c.bbox["left"] < .13 for c in dated):
        return {}
    if max(c.bbox["left"] for c in near) - min(c.bbox["left"] for c in dated) <= .02:
        return {}
    columns = [[c for c in first.lines if c.bbox and upper(c.text) == label] for label in ("BALANCETE", "MOVIMENTO")]
    if not all(len(column) == 1 for column in columns):
        fail()
    left, right = (column[0].bbox for column in columns)
    starts = [c.bbox["top"] for c in first.lines if c.bbox and re.fullmatch(DATE, c.text) and c.bbox["left"] < .13]
    if (not starts or abs(left["top"]-right["top"]) > .008 or right["left"]-left["left"] < .045
            or max(left["top"], right["top"]) >= min(starts)):
        fail()
    bound = {}
    for cell in near:
        peers = [c for c in book if abs(c.bbox["top"]-cell.bbox["top"]) < .004]
        if len(peers) != 1 or peers[0].id in bound:
            fail()
        anchor = peers[0]
        if (abs(anchor.bbox["left"]-left["left"]) > .025 or abs(cell.bbox["left"]-right["left"]) > .025
                or cell.bbox["left"]-anchor.bbox["left"] < .05
                or any(.17 < c.bbox["left"] < .29 and abs(c.bbox["top"]-anchor.bbox["top"]) < .008 for c in dated)):
            fail()
        bound[anchor.id] = cell
    return bound


def parse_bb_cash_ocr(extraction, *, printed=None):
    closing_date = None
    columns = _columns(extraction.pages[0])
    if not columns:
        fail()
    has_document = "DOCUMENTO" in columns
    if not has_document:
        # A zero-width reference area lets history extend to the amount column.
        columns["DOCUMENTO"] = columns["VALOR R$"] + .04
    base_columns = columns
    base_slope = row_slope([item for item in extraction.pages[0].lines if item.bbox and upper(item.text) in columns])
    first_date_x = None
    first_history_x = None
    frames = []
    page_slopes = {}
    separator_repairs = set()
    joined_movement_dates = {}
    narrow_dates = {}
    grouped_decimals = set()
    future_dates = ()
    for page in extraction.pages:
        lines = [line for line in page.lines if line.bbox]
        if extraction.provider == "native_pdfium_text":
            lines, future_dates = cash_schedule(lines)
            if future_dates and page is not extraction.pages[-1]:
                fail()
            if future_dates and not lines and frames:
                continue
        # The book date precedes the optional movement date. Native text and
        # OCR may join both printed date cells into one LINE; keep its evidence
        # and use the first date as the ledger anchor, never the nearest amount.
        dates = []
        separate = _adjacent_movement_dates(extraction.pages[0], lines) if has_document else {}
        narrow_dates.update({(page.page_number, k): c for k, c in separate.items()})
        movement_ids = {cell.id for cell in separate.values()}
        for item in lines:
            if item.id in movement_ids:
                continue
            match = re.fullmatch(rf'({DATE})(?:\s+({DATE}))?', item.text)
            if item.bbox['left'] < .17 and match:
                dates.append(replace(item, text=match[1]))
                if match[2]:
                    joined_movement_dates[page.page_number, item.id] = match[2]
        dates.sort(key=lambda item: item.bbox['top'])
        if extraction.provider == "native_pdfium_text" and dates:
            # A different grid after the first book date needs its own section
            # authority. Its amounts cannot inherit posted cash semantics.
            for title in lines:
                if upper(title.text) not in {"DATA", "DIA"} or title.bbox["top"] <= dates[0].bbox["top"]:
                    continue
                labels = {upper(c.text) for c in lines
                          if abs(c.bbox["top"] - title.bbox["top"]) < title.bbox["height"] * .4}
                if "HISTORICO" in labels and labels.intersection({"VALOR", "VALOR R$"}):
                    fail()
        if not dates:
            # An insert can be blank or institutional. A financial cell
            # without its book date still goes through the ambiguity guard.
            if not any(_MONEY.fullmatch(item.text.strip()) or _PENDING_AMOUNT.fullmatch(item.text.strip())
                       or re.match(rf"\s*{DATE}\s+.*{NUMBER}", item.text) for item in page.lines) or (
                    frames and _limit_summary(page.lines)):
                continue
            fail()
        date_x = median(item.bbox["left"] for item in dates)
        if first_date_x is None:
            first_date_x = date_x
        offset = date_x - first_date_x
        if abs(offset) > 0.08 or any(abs(item.bbox["left"] - date_x) > 0.02 for item in dates):
            fail()
        columns = {key: value + offset for key, value in base_columns.items()}
        if not has_document:
            histories = [item.bbox["left"] for item in lines if re.match(r"^\d{3}\s+[A-Za-zÀ-ÿ]", item.text)
                         and .2 < item.bbox["left"] < .6]
            if not histories:
                fail("A coluna de histórico Banco do Brasil está ausente.")
            history_x = median(histories)
            if first_history_x is None:
                first_history_x = history_x
            scale = (history_x-date_x)/(first_history_x-first_date_x)
            if not .8 <= scale <= 1.2:
                fail("As colunas do extrato Banco do Brasil não mantêm uma escala identificável.")
            columns = {key: date_x+(value-first_date_x)*scale for key, value in base_columns.items()}
        lines = _column_lines(replace(page, lines=lines), columns)
        if printed is not None:
            lines = printed.apply(page.page_number, lines)
        if extraction.provider == "aws_textract":
            repaired = []
            for item in lines:
                if (narrow_dates and item.bbox["left"] >= columns["VALOR R$"]-.035
                        and item.bbox["left"]+item.bbox["width"] < columns["SALDO"]-.005):
                    dotted = re.fullmatch(r"(\d{1,3}(?:\.\d{3})+)\.(\d{2})\s*([CD])", item.text, re.I)
                    if dotted:
                        grouped_decimals.add((page.page_number, item.id))
                        item = replace(item, text=f"{dotted[1]},{dotted[2]} {dotted[3]}")
                    if dotted or re.fullmatch(r"\d+\.\d{2}\s*[CD]", item.text, re.I):
                        separator_repairs.add((page.page_number, item.id))
                split_decimal = re.fullmatch(r"(\d+)\s+(\d{2})\s+([CD])", item.text, re.I)
                if split_decimal and item.bbox["left"] >= columns["VALOR R$"]-.035:
                    separator_repairs.add((page.page_number, item.id))
                    item = replace(item, text=f"{split_decimal[1]},{split_decimal[2]} {split_decimal[3]}")
                repaired.append(item)
            lines = repaired
            lines = [replace(item, text=normalize_ocr_numeric_separators(item.text, allow_repeated_cd_sign=True))
                     if item.bbox["left"] >= columns["VALOR R$"]-.035 else item for item in lines]
            lines = [replace(item, text=re.sub(r"^(\d{1,3}(?:,\d{3})+)\.(\d{2})(\s*[CD])$",
                     lambda match: match[1].replace(",", ".")+","+match[2]+match[3], item.text))
                     if item.bbox["left"] >= columns["VALOR R$"]-.035 else item for item in lines]
        headings = [item for item in lines if upper(item.text) in columns]
        slope = row_slope(headings) if len(headings) >= 2 else base_slope
        if not has_document:
            descriptions = [item for item in lines if columns["HISTORICO"]-.02 <= item.bbox["left"] < columns["VALOR R$"]-.035
                            and re.match(r"^\d{3}\s+[A-Za-zÀ-ÿ]", item.text)]
            slopes = local_row_slopes(dates, descriptions, fallback=slope)
            page_slopes[page.page_number] = slopes
            lines = [replace(item, text=re.sub(r"^(\d{1,3}(?:\.\d{3})+)\.(\d{2})(\s*[CD])$", r"\1,\2\3", item.text))
                     if item.bbox["left"] >= columns["VALOR R$"]-.035 else item for item in lines]
        financial_left = columns["DOCUMENTO"] + .05 if has_document else columns["VALOR R$"]-.035
        financial = [item for item in lines if item.bbox["left"] > financial_left
                     and (_MONEY.fullmatch(item.text.strip()) or _PENDING_AMOUNT.fullmatch(item.text.strip()))]
        frames.append((page, columns, dates, lines, slope, financial))
    amount_cells = [(page.page_number + item.bbox["top"], page, item)
                    for page, columns, _, _, _, financial in frames for item in financial
                    if item.id.endswith(":amount") or not item.id.endswith(":balance")
                    and item.bbox["left"] + item.bbox["width"] < columns["SALDO"] - .005]
    fragments = preceding_page_amounts(
        [(page.page_number + item.bbox["top"], page, item) for page, _, dates, _, _, _ in frames for item in dates],
        amount_cells,
        [(page.page_number + item.bbox["top"], page, item) for page, _, _, lines, _, _ in frames for item in lines])
    rows, opening, running, closing, checks = [], None, None, None, 0
    non_cash = 0
    blocks = []
    mismatch = continued = False
    partial = validate_statement_completeness(["\n".join(line.text for line in page.lines) for page in extraction.pages])

    def finish_block():
        # The execution status belongs to this block even without an appendix.
        if any(unposted_status(row.transaction.description) for row in rows):
            observe("execution_unconfirmed", veto=True, block=rows)
            fail("Não foi possível confirmar quais lançamentos foram efetivados. Confira o status no extrato.")
        if grouped_decimals and (mismatch or closing is None or opening is None or partial):
            fail()
        incomplete = partial or (closing is None and (continued or bool(blocks)))
        if (not rows or closing is None and not incomplete or not checks
                or any(a.transaction.date > b.transaction.date for a, b in zip(rows, rows[1:]))):
            fail()
        return VerifiedStatement(rows, LAYOUT, opening, closing, printed_balance_checks=checks, non_cash_entries=non_cash,
                                 partial=incomplete, balance_bounds_unavailable=incomplete, balances_are_printed=True,
                                 closing_date=closing_date, validation_failed=mismatch)

    for page, columns, dates, lines, slope, financial in frames:
        slopes = page_slopes.get(page.page_number)

        def row_position(item):
            if not slopes:
                return item.bbox["top"]
            # This selects a local deskew estimate for text windows, not a
            # financial row. Actual monetary association retains tie rejection.
            nearest = min(dates, key=lambda anchor: abs(anchor.bbox["top"]-item.bbox["top"]))
            return (item.bbox["top"] - slopes[nearest.id]*(item.bbox["left"]-nearest.bbox["left"])
                    if slopes and nearest is not None else item.bbox["top"])
        outgoing = {item.amount.id for item in fragments if item.origin_page.page_number == page.page_number}
        incoming = [item for item in fragments if item.target_page.page_number == page.page_number]
        lines = [item for item in lines if item.id not in outgoing]
        financial = [item for item in financial if item.id not in outgoing]
        assigned = {item.id: nearest_row(item, dates, slope=slope, slopes=slopes) for item in financial}
        for fragment in incoming:
            financial.append(fragment.amount)
            assigned[fragment.amount.id] = fragment.anchor
        if rows and closing is None and dates[0].bbox["top"] < .15:
            first_y = dates[0].bbox["top"]
            continuation = [line for line in lines if columns["HISTORICO"]-.02 <= line.bbox["left"] < columns["DOCUMENTO"]-.07
                            and first_y-.05 <= line.bbox["top"] < first_y-.006
                            and not _browser_title(line, lines, extraction.pages[0])]
            if any(_repeated_history_heading(line, lines, columns) for line in continuation):
                continuation = sorted((line for line in continuation if not _repeated_history_heading(line, lines, columns)),
                                      key=lambda line: (line.bbox["top"], line.bbox["left"]))
            if continuation:
                previous = rows[-1]
                extra = _source(previous, page, continuation)
                rows[-1] = replace(previous, transaction=replace(previous.transaction,
                    description=previous.transaction.description + " " + " ".join(line.text for line in continuation)),
                    source_regions=(*previous.source_regions, *extra.source_regions),
                    source_line_refs=(*previous.source_line_refs, *extra.source_line_refs))
        for index, anchor in enumerate(dates):
            top = anchor.bbox["top"]
            bottom = dates[index + 1].bbox["top"] - 0.005 if index + 1 < len(dates) else 1
            lower = top - .005
            native = extraction.provider == "native_pdfium_text"
            cells = [item for item in lines if lower <= row_position(item) < bottom]
            history = [item for item in cells if columns["HISTORICO"] - 0.02 <= item.bbox["left"] < columns["DOCUMENTO"] - 0.07]
            label = upper(" ".join(item.text for item in history))
            # Textract can emit lot + history as a single WORD as well as a
            # single LINE. These exact control labels have no monetary value
            # or document reference, so recognize the printed marker itself.
            controls = [item for item in cells if abs(row_position(item)-top) < .006
                        and re.fullmatch(r"(?:0{5})?(?:000SALDOANTERIOR|999SALDO)", upper(item.text).replace(" ", ""))]
            if len(controls) == 1:
                label = "SALDO ANTERIOR" if "ANTERIOR" in upper(controls[0].text) else "999 SALDO"
            baseline_label = upper(" ".join(item.text for item in history if abs(row_position(item)-top) < .006)).replace(" ", "")
            if (len(controls) == 1 and label == "999 SALDO") or baseline_label.removeprefix("999") == "SALDO":
                # The final date has no next anchor; limits, CET and footer
                # balances below it belong to another financial section.
                cells = [item for item in lines if nearest_row(item, [anchor], slope=slope, slopes=slopes,
                         max_distance=.018 if native else .006) is anchor]
                history = [item for item in history if item in cells]
                label = "999 SALDO"
            secondary = narrow_dates.get((page.page_number, anchor.id))
            if secondary is not None and ("SALDO ANTERIOR" in label or label == "999 SALDO" or secondary not in cells):
                fail()
            values = [item for item in financial if assigned[item.id] is anchor]
            if label == "999 SALDO":
                values = [item for item in values if item in cells]
            signs = [item for item in lines if item.text.upper() in {"C", "D"}
                     and item.bbox["left"] > (columns["DOCUMENTO"] + .05 if has_document else columns["VALOR R$"]-.035)
                     and nearest_row(item, dates, slope=slope, slopes=slopes) is anchor]
            cells = list({item.id:item for item in [*cells,*values,*signs]}.values())
            amounts = [item for item in values if item.id.endswith(":amount") or not item.id.endswith(":balance")
                       and item.bbox["left"] + item.bbox["width"] < columns["SALDO"] - .005]
            balances = [item for item in values if item not in amounts]

            inferred_signs = set()
            payment_signs = set()
            recovered_strokes = set()
            recovered_marks = set()

            def value(cell):
                signed = _MONEY.fullmatch(cell.text.strip())
                amount = money(signed[1]) if "," in signed[1] else Decimal(signed[1])
                if cell.text.strip().endswith("&"):
                    if (extraction.provider != "aws_textract" or cell not in amounts or signed[2] is None
                            or cell.confidence is None or cell.confidence >= 85):
                        fail("A marca adicional junto ao valor BB não está confirmada.")
                    recovered_marks.add(cell.id)
                if re.fullmatch(rf"{re.escape(signed[1])}\s*1\s*[CD]?(?:\s+&)?", cell.text.strip(), re.I):
                    if extraction.provider != "aws_textract" or cell not in amounts or not _duplicated_sign_stroke(page, cell):
                        fail("O dígito adicional junto ao valor BB não tem confirmação independente no documento.")
                    recovered_strokes.add(cell.id)
                if signed[2] not in {"C", "D", "c", "d"}:
                    signs = [
                        item.text.upper()
                        for item in cells
                        if item.text.upper() in {"C", "D"}
                        and (any(fragment.amount is cell for fragment in incoming)
                             or abs(item.bbox["top"] - cell.bbox["top"]) < (0.018 if extraction.provider == "native_pdfium_text" else .006))
                        and -0.012 <= item.bbox["left"] - (cell.bbox["left"] + cell.bbox["width"]) < 0.035
                        and not any(other is not cell
                                    and abs(item.bbox["left"] - (other.bbox["left"] + other.bbox["width"]))
                                    <= abs(item.bbox["left"] - (cell.bbox["left"] + cell.bbox["width"]))
                                    for other in values if (other_signed := _MONEY.fullmatch(other.text.strip()))
                                    and other_signed[2] is None)
                    ]
                    if len(signs) == 1:
                        return _directional_value(cell, amount, signs[0])
                    if signs:
                        fail()
                    if re.search(r"[Il|]\s*$", cell.text):
                        fail("A marca junto ao valor Banco do Brasil está sem indicador C/D independente.")
                    # Both the numeric history code and its explicit received
                    # label must agree; the complete printed ledger still closes.
                    explicit_direction = ("821 PIX RECEBIDO", "144 PIX ENVIADO", "102 CHEQUE COMPENSADO",
                                          "429 TAR PROCESSAMENTO CHEQUE", "109 PAGAMENTO DE BOLETO")
                    if cell not in amounts or not label.startswith(explicit_direction):
                        from app.application.errors import PdfFinancialValidationError

                        error = PdfFinancialValidationError(
                            "Um valor Banco do Brasil está sem indicador C/D legível. Envie uma digitalização mais nítida.")
                        if cell in amounts and extraction.provider == "aws_textract":
                            error.bb_missing_printed_direction = True
                        observe("direction_missing", veto=True, page=page.page_number, cell=cell)
                        raise error
                    inferred_signs.add(cell.id)
                    if label.startswith("109 PAGAMENTO DE BOLETO"):
                        payment_signs.add(cell.id)
                    return _directional_value(cell, amount, "C" if label.startswith("821 PIX RECEBIDO") else "D")
                return _directional_value(cell, amount, signed[2])

            pending = [cell for cell in amounts if _PENDING_AMOUNT.fullmatch(cell.text.strip())]
            if pending:
                if (len(amounts) != 1 or len(pending) != 1 or len(balances) > 1
                        or any("*" in item.text for item in cells if item not in pending
                               and item.bbox["left"] > columns["DOCUMENTO"] + .05)
                        or not is_pending_deposit(label + " " + pending[0].text)):
                    fail("Um valor bloqueado BB está sem identificação inequívoca de depósito pendente.")
                if running is None:
                    fail("O depósito pendente BB está sem contexto de saldo anterior.")
                if balances:
                    if value(balances[0]) != running:
                        financial_mismatch("O saldo impresso junto ao depósito pendente BB diverge do caixa disponível.")
                        mismatch = True
                    checks += 1
                non_cash += 1
                continue
            if "SALDO ANTERIOR" in label:
                if rows and closing is not None:
                    blocks.append((finish_block(), None))
                    rows, checks, non_cash = [], 0, 0
                    opening = closing = closing_date = None
                    mismatch = continued = False
                if (rows or opening is not None or not re.fullmatch(r"(?:\d+\s+)?SALDO ANTERIOR", label)
                        or not values or len(amounts) > 1 or len(balances) > 1):
                    fail()
                copies = {value(cell) for cell in values}
                if len(copies) != 1:
                    fail("As cópias impressas do saldo anterior Banco do Brasil divergem.")
                opening = running = copies.pop()
                continue
            if label.replace(" ", "").removeprefix("999") == "SALDO":
                if amounts or len(balances) != 1:
                    fail()
                closing = value(balances[0])
                closing_date = optional_control_day(anchor.text)
                if running != closing:
                    financial_mismatch("Os valores do Banco do Brasil não fecham com o saldo impresso. Confira o documento original.")
                    mismatch = True
                checks += 1
                continue
            if opening is None or len(amounts) != 1 or len(balances) > 1 or not history:
                fail()
            if closing is not None:
                continued = True
                closing = closing_date = None
            amount = value(amounts[0])
            if (page.page_number, amounts[0].id) in grouped_decimals and not balances:
                # Without a same-row position require a later control on this page and a closed block.
                if not any(cell.bbox["top"] > anchor.bbox["top"] and
                           cell.bbox["left"]+cell.bbox["width"] >= columns["SALDO"]-.005 for cell in financial):
                    fail()
            running += amount
            unreadable_balance_sign = bool(
                balances
                and _MONEY.fullmatch(balances[0].text.strip())[2] is None
                and not any(item.text.upper() in {"C", "D"} for item in cells)
            )
            if unreadable_balance_sign:
                token = _MONEY.fullmatch(balances[0].text.strip())[1]
                magnitude = money(token) if "," in token else Decimal(token)
                if abs(running) != magnitude:
                    fail()
            balance = value(balances[0]) if balances and not unreadable_balance_sign else None
            if payment_signs and (balance is None or balance != running):
                fail("Não foi possível confirmar se este lançamento é uma entrada ou saída. Confira a indicação no documento original.")
            if (recovered_strokes or recovered_marks) and (balance is None or balance != running):
                fail("A recuperação do caractere BB não foi confirmada pelo saldo impresso da linha.")
            if balance is not None:
                if balance != running:
                    financial_mismatch("Os valores do Banco do Brasil não fecham com o saldo impresso. Confira o documento original.")
                    mismatch = True
                checks += 1
            refs = [
                item
                for item in lines
                if columns["DOCUMENTO"] - 0.07 <= item.bbox["left"] < columns["VALOR R$"] - 0.03
                and nearest_row(item, dates, slope=slope) is anchor
                and item not in values
                and re.fullmatch(r"[\d.,]+", item.text)
            ]
            if has_document and len(refs) > 1:
                fail()
            if not has_document:
                refs = []
            cells = list({item.id: item for item in [*cells, *refs]}.values())
            description = re.sub(r"^\d{3}\s+", "", " ".join(item.text for item in history))
            movement_dates = [item for item in cells if .17 < item.bbox["left"] < .29
                              and re.fullmatch(DATE, item.text) and abs(item.bbox["top"] - top) < .008]
            if secondary is not None:
                movement_dates.append(secondary)
            if len(movement_dates) > 1:
                fail()
            # Keep the established movement-date priority regardless of whether
            # OCR/PDF text joins that cell to the book-date geometry anchor.
            joined_date = joined_movement_dates.get((page.page_number, anchor.id))
            if joined_date and movement_dates and joined_date != movement_dates[0].text:
                fail('Há datas de movimento conflitantes na mesma linha Banco do Brasil.')
            date = joined_date or (movement_dates[0].text if movement_dates else anchor.text)
            carried = [item for item in incoming if item.anchor is anchor]
            reference = refs[0].text if refs else None
            row = _source(_row(page.page_number, anchor.line_index, day(date), description, amount, balance, reference),
                          page, [cell for cell in cells if not any(item.amount is cell for item in carried)])
            for fragment in carried:
                evidence = _source(row, fragment.origin_page, [fragment.amount])
                row = replace(row, source_regions=(*row.source_regions, *evidence.source_regions),
                              source_line_refs=(*row.source_line_refs, *evidence.source_line_refs))
            if amounts[0].id in inferred_signs or unreadable_balance_sign:
                warning = "amount_sign_from_explicit_payment_label" if payment_signs else "amount_sign_from_explicit_pix_label"
                row = replace(row, warnings=[*row.warnings, "manual_review_recommended", warning])
            if recovered_strokes:
                row = replace(row, warnings=[*row.warnings, "manual_review_recommended", "ocr_sign_stroke_overlap_confirmed"])
            if recovered_marks:
                row = replace(row, warnings=[*row.warnings, "manual_review_recommended", "ocr_trailing_mark_confirmed"])
            if any((page.page_number, item.id) in separator_repairs for item in values):
                row = replace(row, warnings=[*row.warnings, "manual_review_recommended", "ocr_decimal_separator_recovered"])
            if narrow_dates and extraction.provider == "aws_textract":
                warnings = list(row.warnings)
                for group, warning in ((amounts, "ocr_amount_confidence_unconfirmed"),
                                       (balances, "ocr_control_confidence_unconfirmed"),
                                       (refs, "ocr_reference_confidence_unconfirmed")):
                    ids = {key for cell in group for key in cell.word_ids}
                    if any(c.confidence is not None and c.confidence < 85
                           for c in [*group, *(w for w in page.words if w.id in ids)]):
                        warnings.append(warning)
                row = replace(row, warnings=warnings)
            if printed is not None:
                row = printed.review(page.page_number, anchor, row, values)
            rows.append(row)
    last = finish_block()
    if future_dates:
        if (blocks or not closing_date or closing is None or min(future_dates) <= closing_date
                or rows[-1].transaction.date > closing_date):
            fail()
        check_cash_scope(frames)
        last = replace(last, scheduled_entries_excluded=len(future_dates))
    if not blocks:
        if extraction.provider == "native_pdfium_text" and _brl_posting_header(
                frames[0][0], frames[0][2][0].bbox["top"]):
            last = replace(last, posting_currency="BRL")
        if narrow_dates:
            period = labelled_header(extraction).get("period")
            if period and all(period[0] <= row.transaction.date <= period[1] for row in rows):
                last = replace(last, document_period=period, posting_currency="BRL")
        return last
    blocks.append((last, None))
    return VerifiedStatement([], LAYOUT, None, None, blocks=blocks)
