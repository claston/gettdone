"""Recover missing printed cells in a BB C/D grid, never from the ledger equation."""
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace

from app.application.errors import PdfFinancialValidationError
from app.application.monetary_trace import observe
from app.application.parsers.pdf.bb_cash_ocr import _column_lines, _columns, is_bb_cash_ocr, labelled_header, parse_bb_cash_ocr
from app.application.parsers.pdf.printed_outlines import OutlineBudget, printed_cells
from app.application.parsers.pdf.verified_statements import DATE, NUMBER

_AMOUNT = re.compile(rf"({NUMBER})\s*([CD]?)")
_JOINED = re.compile(rf"([CD])({NUMBER}\s*[CD])")


@dataclass
class Corrections:
    cells: dict = field(default_factory=dict)
    warnings: dict = field(default_factory=lambda: defaultdict(list))
    consumed: set = field(default_factory=set)

    def apply(self, page, lines):
        return [replace(line, text=self.cells[page, line.id]) if (page, line.id) in self.cells else line
                for line in lines]

    def review(self, page, anchor, row, values):
        changes = self.warnings.get((page, anchor.id), ())
        if changes:
            ids = {item.id for item in values}
            if any(key not in ids for key, _ in changes):
                raise PdfFinancialValidationError()
            self.consumed.add((page, anchor.id))
            return replace(row, warnings=list(dict.fromkeys([
                *row.warnings, "manual_review_recommended", *(code for _, code in changes),
            ])))
        return row


def _consensus(target, samples, key):
    if target is None:
        return None
    votes = [(index, text) for index, outline, text in samples
             if key != index and outline is not None and target.matches(outline)]
    if len({index for index, _ in votes}) >= 3 and len({text for _, text in votes}) == 1:
        return votes[0][1]
    return None


def _consistent_cash_evidence(page, columns, dates):
    """Account for signs and damaged decimals before regrouping any OCR words."""
    words = {word.id: word for word in page.words}
    left = min(columns["DOCUMENTO"] + .05, columns["VALOR R$"] - .035)
    claimed = set()
    if len(words) != len(page.words):
        return False

    def financial(item):
        return (item.bbox and item.bbox["left"] >= left
                and (item.text.strip().upper() in {"C", "D", "*", "-", "+", "−"}
                     or re.search(r"\d[.,]\s*\d{2}(?!\d)", item.text)
                     or re.fullmatch(r"\s*[+−-]?\s*[\d.]+\s+\d{2}\s*[CD*]?\s*", item.text, re.I)))

    for line in page.lines:
        children = [words[k] for k in line.word_ids if k in words]
        if not financial(line) and not any(financial(w) for w in children):
            continue
        if (not children or len(children) != len(line.word_ids) or any(not w.bbox for w in children)
                or claimed.intersection(line.word_ids) or len(set(line.word_ids)) != len(line.word_ids)):
            return False
        claimed.update(line.word_ids)
        joined = "".join(w.text for w in sorted(children, key=lambda w: w.bbox["left"]))
        if "".join(joined.split()).upper() != "".join(line.text.split()).upper():
            return False
        for item in [line, *children]:
            if financial(item) and sum(abs(item.bbox["top"] - y) < .006 for y in dates.values()) != 1:
                return False
    return all(not financial(word) or word.id in claimed for word in page.words)


def _read_grid(document, source, columns):
    signs, numbers, targets = [], [], []
    anchors = 0
    budget = OutlineBudget()
    boundary = columns["SALDO"]
    for number, page in enumerate(source.pages, 1):
        if number != page.page_number:
            return None
        dates = {item.id: item.bbox["top"] for item in page.lines
                 if item.bbox and item.bbox["left"] < .17 and re.fullmatch(DATE, item.text)}
        anchors += len(dates)
        if anchors > 600 or len(set(dates.values())) != len(dates):
            return None
        if any(line.bbox and line.bbox["left"] < .17 and re.match(DATE, line.text)
               and not re.fullmatch(DATE, line.text) for line in page.lines):
            return None
        if not _consistent_cash_evidence(page, columns, dates):
            return None
        if not dates:
            continue
        with_page = document[number-1]
        try:
            outlines = printed_cells(with_page, dates, separator=boundary, start=columns["VALOR R$"]-.028, budget=budget)
            if min(budget.pixels, budget.segments) < 0:
                return None
        finally:
            with_page.close()
        lines = _column_lines(page, columns)
        printed = {word.id for word in page.words if word.text_type == "PRINTED" and word.bbox}
        if len({line.id for line in lines}) != len(lines):
            return None
        for item in lines:
            if not item.bbox or item.bbox["left"] < columns["VALOR R$"]-.035:
                continue
            if re.search(NUMBER, item.text) or item.text.strip().upper() in {"C", "D", "*"}:
                if sum(abs(item.bbox["top"]-y) < .006 for y in dates.values()) != 1:
                    return None
        for anchor, top in dates.items():
            cash = sorted((item for item in lines if item.bbox and item.bbox["left"] >= columns["VALOR R$"]-.035
                           and abs(item.bbox["top"]-top) < .006), key=lambda item: item.bbox["left"])
            if not cash or cash[0].bbox["left"] >= boundary-.022:
                continue
            if not all(item.word_ids and printed.issuperset(item.word_ids) for item in cash):
                return None
            amount, *rest = cash
            token = _AMOUNT.fullmatch(amount.text.strip())
            if not token or amount.bbox["left"] + amount.bbox["width"] > boundary-.005:
                continue
            key = number, anchor
            digits, direction, balance = outlines.get(anchor, (None, None, None))
            sign = token[2]
            if rest and rest[0].text.strip() in {"C", "D"} and rest[0].bbox["left"] < boundary-.005:
                if sign:
                    return None
                sign = rest.pop(0).text.strip()
            if sign:
                signs.append((key, direction, sign))
                numbers.append((key, digits, token[1]))
            if len(rest) > 1:
                continue
            other = rest[0] if rest else None
            if other and other.bbox["left"] >= boundary-.006:
                position = _AMOUNT.fullmatch(other.text.strip())
                if position and position[2]:
                    numbers.append((key, balance, position[1]))
            paired = _JOINED.fullmatch(other.text.strip()) if other else None
            orphan = other and other.text.strip() in {"C", "D"} and other.bbox["left"] > boundary+.02
            if other and not orphan and not paired and not _AMOUNT.fullmatch(other.text.strip()):
                return None
            if not sign or orphan or paired:
                targets.append((key, amount, token, direction, other, paired, orphan, balance, digits))
    if not targets or len(targets) > 24:
        return None
    characters = [(key, glyph, char) for key, outline, text in numbers
                  if outline and len(outline.characters) == len(text) and all(outline.characters)
                  for glyph, char in zip(outline.characters, text, strict=True)]
    repairs = Corrections()
    for key, amount, token, direction, other, paired, orphan, balance, magnitude in targets:
        number = key[0]
        if (not magnitude or len(magnitude.characters) != len(token[1])
                or any(_consensus(glyph, characters, key) != char
                       for glyph, char in zip(magnitude.characters, token[1], strict=True))):
            return None
        if not token[2]:
            sign = _consensus(direction, signs, key)
            if sign is None or paired and (paired[1] != sign or other.bbox["left"] >= boundary-.005):
                return None
            repairs.cells[number, amount.id] = token[1]+" "+sign
            repairs.warnings[key].append((amount.id, "ocr_direction_from_printed_shape"))
            if paired:
                position = paired[2][:-1].strip()
                if (not balance or len(balance.characters) != len(position)
                        or any(_consensus(glyph, characters, key) != char
                               for glyph, char in zip(balance.characters, position, strict=True))):
                    return None
                repairs.cells[number, other.id] = paired[2]
                repairs.warnings[key].append((other.id, "ocr_merged_direction_separated"))
        elif paired:
            return None
        if orphan:
            digits = _consensus(balance, numbers, key)
            if digits is None:
                return None
            repairs.cells[number, other.id] = digits+" "+other.text.strip()
            repairs.warnings[key].append((other.id, "ocr_position_from_printed_shape"))
    return repairs if repairs.cells else None


def recover_printed_marks(raw, source):
    if (source.provider != "aws_textract" or not source.pages or len(source.pages) > 32
            or hashlib.sha256(raw).hexdigest() != source.document_hash
            or not is_bb_cash_ocr("\n".join(line.text for line in source.pages[0].lines))):
        return None
    columns = _columns(source.pages[0])
    if not columns or "DOCUMENTO" not in columns:
        return None
    import pypdfium2 as pdfium

    from app.application.parsers.pdf.native_unicred_grid import _PDFIUM_LOCK

    try:
        with _PDFIUM_LOCK, pdfium.PdfDocument(raw) as document:
            if len(document) != len(source.pages):
                return None
            repairs = _read_grid(document, source, columns)
        if not repairs:
            return None
        observe("printed_retry")
        statement = parse_bb_cash_ocr(source, printed=repairs)
    except (pdfium.PdfiumError, PdfFinancialValidationError, ValueError, OverflowError):
        return None
    if (statement.partial or statement.blocks or statement.validation_failed or statement.closing is None
            or not statement.printed_balance_checks or repairs.consumed != set(repairs.warnings)):
        return None
    period = labelled_header(source).get("period")
    if period and all(period[0] <= row.transaction.date <= period[1] for row in statement.rows):
        statement.document_period = period
    statement.posting_currency = "BRL"
    return statement
