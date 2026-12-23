"""Physical rows and scope evidence for the native monthly cash grid."""
import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import datetime
from statistics import median

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.verified_statements import NUMBER, fail

_TITLE = {"ULTIMOS LANCAMENTOS": "recent", "LANCAMENTOS FUTUROS": "future", "AGENDAMENTOS": "scheduled"}
_AMOUNT = re.compile(rf"(?<![\d.,])[+-]?{NUMBER}-?(?![\d.,])")
_DAY = re.compile(r"^(\d{2}/\d{2}/\d{4})\b")
_ACCOUNT = re.compile(r"\bAG(?:ENCIA)?\s*:\s*([\d-]+)\s*\|?\s*(?:CC|CONTA)\s*:\s*([\d.-]+)")
_HEADER = re.compile(r"^DATA\s+(?:LANCAMENTO|HISTORICO)\s+DCTO\.\s+CREDITO\b.*\bDEBITO\b.*\bSALDO\b")


def ambiguous():
    fail("Não foi possível separar com segurança os lançamentos do extrato. Confira as datas, os históricos e os totais no PDF.")


def section_transition(previous, current):
    """A page break can fall on either side of the additional table title."""
    before = [upper(s) for s in previous.splitlines() if s.strip()]
    after = [upper(s) for s in current.splitlines() if s.strip()]
    return (any(line in _TITLE for line in before + after)
            and any(line.startswith("TOTAL") for line in before)
            and not any("EXTRATO DE:" in line for line in after))


class MonthlyPage:
    """Order glyphs visually but keep PDFium indices for every bounding box."""

    def __init__(self, tp, text):
        self.source = tp
        glyphs = []
        for i, char in enumerate(text):
            if char.isspace() or char == "\0":
                continue
            x, b, r, t = tp.get_charbox(i, loose=True)
            glyphs.append((-(b + t) / 2, x, r, i, t - b))
        # A fraction of one em separates baseline jitter from a new text row.
        self.em = median(g[4] for g in glyphs) if glyphs else 0
        bands = []
        for glyph in sorted(glyphs):
            if not bands or glyph[0] - bands[-1][0][0] > self.em / 5:
                bands.append([])
            bands[-1].append(glyph)
        self.indices = []
        self.lines = []
        for band in bands:
            chars = []
            right = None
            for _, x, r, index, height in sorted(band, key=lambda g: g[1]):
                # A word space is wider than ordinary glyph tracking. Never
                # concatenate across a visible gap such as a column gutter.
                if right is not None and x - right > min(height, self.em) / 5:
                    chars.append(" ")
                    self.indices.append(index)
                chars.append(text[index])
                self.indices.append(index)
                right = r
            self.lines.append("".join(chars))
            self.indices.append(index)

    def validate_cells(self, text, reference, top, columns, references):
        """Every numeric glyph on a monetary row must belong to one whole cell."""
        offset = 0
        for line in text.splitlines():
            matches = list(_AMOUNT.finditer(line))
            if matches and self.get_charbox(offset + matches[0].start())[3] < top:
                covered = set()
                for match in matches:
                    first = offset + match.start()
                    last = offset + match.end() - 1
                    left, right = self.get_charbox(first)[0], self.get_charbox(last)[2]
                    if right <= reference.right:
                        continue
                    if left <= reference.right or any(left < edge < right for edge in columns):
                        ambiguous()
                    covered.update(range(first, last + 1))
                for index, char in enumerate(line, offset):
                    if index in covered or char not in "+-0123456789,.":
                        continue
                    x, bottom, _, _ = self.get_charbox(index)
                    if x <= reference.right:
                        continue
                    if char.isdigit() and any(r.left <= x <= r.right and abs(r.bottom - bottom) < self.em / 4
                                              for r in references):
                        continue
                    ambiguous()
            offset += len(line) + 1

    def get_charbox(self, index, *, loose=False):
        return self.source.get_charbox(self.indices[index], loose=loose)


@dataclass
class MonthlyScope:
    """Inventory monetary lines on both sides of a *printed* closing control."""

    accounts: set = field(default_factory=set)
    account_numbers: set = field(default_factory=set)
    units: set = field(default_factory=set)
    incomplete_unit: bool = False
    primary: list = field(default_factory=list)
    closed: bool = False
    role: str = ""
    header: bool = False
    opening: str | None = None
    additional: list = field(default_factory=list)
    finished: bool = False
    active: bool = False
    title_page: int = 0

    def inspect(self, page, number):
        split = 0 if self.role else len(page.lines)
        for i, raw in enumerate(page.lines):
            line = upper(raw)
            pairs = _ACCOUNT.findall(line)
            self.accounts.update(pairs)
            self.account_numbers.update(account for _, account in pairs)
            self.account_numbers.update(re.findall(r"^(?:CC|CONTA(?: CORRENTE)?)\s*:\s*([\d.-]+)", line))
            if len(self.accounts) > 1 or len(self.account_numbers) > 1:
                ambiguous()
            if self.closed and line in _TITLE:
                if self.role:
                    ambiguous()
                split = i
                self.role = _TITLE[line]
                self.title_page = number
                continue
            if not self.role and (unit := re.fullmatch(r"MOEDA(?: DE CONTABILIZACAO)?\s*:?\s*([A-Z]{3})", line)):
                self.units.add(unit[1])
                if len(self.units) > 1:
                    ambiguous()
            if _HEADER.match(line):
                if self.role:
                    self.header = True
                else:
                    self.active = True
                    labels = re.findall(r"(?:CREDITO|DEBITO|SALDO)\s*\((R\$|[A-Z]{3})\)", line)
                    units = {"BRL" if code == "R$" else code for code in labels}
                    if units:
                        self.units.update(units)
                        if len(self.units) > 1:
                            ambiguous()
                    if len(labels) != 3:
                        self.incomplete_unit = True
                continue
            if not self.active:
                continue
            amounts = _AMOUNT.findall(line)
            if not amounts:
                if self.closed and not self.role and (re.fullmatch(r"[\d.,+-]+", line) or _DAY.match(line)):
                    ambiguous()
                continue
            total = re.fullmatch(r"TOTAL(?: DA MOVIMENTACAO)?(?:\s+[-+0-9.,]+){3}", line)
            opening = re.match(r"^(?:\d{2}/\d{2}/\d{4}\s+)?SALDO ANTERIOR\b", line)
            if total:
                if self.role:
                    self.finished = True
                else:
                    self.closed = True
                continue
            if opening and len(amounts) == 1:
                if self.role:
                    if not self.header or self.opening is not None or self.additional:
                        ambiguous()
                    self.opening = _day(line) or ""
                elif self.closed:
                    ambiguous()
                continue
            if self.closed and not self.role:
                # A position in the investment summary has no cash posting.
                if len(amounts) == 1 and re.match(r"^(?:[\d/]+\s+)?SALDO INVEST\b", line):
                    continue
                ambiguous()
            if self.finished:
                ambiguous()
            if self.role:
                self.additional.append({"page": number, "line": i + 1, "date": _day(line)})
            elif len(amounts) >= 2 or _DAY.match(line) or re.search(r"\b\d+\s+[-+\d.,]+$", line):
                self.primary.append((number, i + 1))
        return split

    def parts(self, statement):
        if not self.role:
            return None
        if not statement.document_period or not self.additional or not self.accounts or not self.primary:
            ambiguous()
        start, end = statement.document_period
        dates = [r["date"] for r in self.additional if r["date"]]
        if self.role == "recent":
            # A repeated table within the requested interval can be a
            # continuation. Preserve both blocks under the continuity policy.
            if any(day <= end for day in dates):
                if self.header and self.opening is not None and all(start <= day <= end for day in dates):
                    return "continue"
                ambiguous()
            if not (self.opening and self.opening > end or self.additional[0]["date"]):
                ambiguous()
        if not self.header and not self.additional[0]["date"]:
            ambiguous()
        if self.header and self.opening is None:
            ambiguous()
        if statement.partial or statement.printed_balance_checks != len(statement.rows):
            ambiguous()
        return [
            {"id": "statement-1", "document_type": "bank_statement", "included_in_statement": True,
             "pages": list(range(1, self.primary[-1][0] + 1)),
             "period": {"start_date": start, "end_date": end, "basis": "document_metadata"}},
            {"id": "additional-1", "document_type": "additional_entries", "included_in_statement": False,
             "role": self.role, "reason": "separate_table_after_period_totals",
             "pages": sorted({self.title_page, *(r["page"] for r in self.additional)}),
             "occurrences": self.additional},
        ]


def _day(line):
    if match := _DAY.match(line):
        try:
            return datetime.strptime(match[1], "%d/%m/%Y").date().isoformat()
        except ValueError:
            ambiguous()
    return None


def _center(box):
    return (box.bottom + box.top) / 2


_DOCUMENT = re.compile(r"\bDOC\.?\s*(\d+)\b(?![.,/-]\d)", re.I)


def _document_cut(lines, y1, y2, references, em, bands):
    """Only detached lines between two postings can constrain their shared cut."""
    start = bisect_right(lines, -y1 + em / 3, key=lambda line: -line[0])
    end = bisect_left(lines, -y2 - em / 3, key=lambda line: -line[0])
    between = [(y, _DOCUMENT.findall(text)) for y, _, text in lines[start:end]]
    if not any(docs for _, docs in between):
        return None

    def reference(axis):
        lo = bisect_right(references, axis - em / 3, key=_center)
        hi = bisect_left(references, axis + em / 3, key=_center)
        if hi - lo != 1:
            ambiguous()
        return references[lo].text

    first, second = reference(y1), reference(y2)
    if first == second:
        ambiguous()
    # PDF y decreases down the page. A cut must leave all documented
    # continuations on their owner's side without reordering any lines.
    above, below = y1, y2
    for y, docs in between:
        for doc in docs:
            if doc == first:
                above = min(above, y)
            elif doc == second:
                below = max(below, y)
            else:
                ambiguous()
    if above <= below or any(y2 < low < below and high > y1 or low < y2 and above < high < y1
                             for low, high in bands):
        ambiguous()
    mid = (y1 + y2) / 2
    for y, docs in between:
        if not docs and below < y < above:
            if abs(y - mid) <= em / 8:
                ambiguous()
            if y > mid:
                above = y
            else:
                below = y
    return (above + below) / 2


def history_cuts(groups, characters, left, right, balance_left, references, bands, em):
    """Resolve a shared cut once, so a line cannot be claimed by both rows."""
    # Keep the visual spaces from MonthlyPage so a suffix like ADOC is not a label.
    glyphs = [c for c in characters if left <= (c.left + c.right) / 2 < right]
    levels = []
    for c in sorted(glyphs, key=lambda c: -_center(c)):
        if not levels or _center(levels[-1][0]) - _center(c) > em / 5:
            levels.append([])
        levels[-1].append(c)
    lines = [(_center(line[0]), min(c.left for c in line), "".join(c.text for c in sorted(line, key=lambda c: c.left)))
             for line in levels]
    references = sorted(references, key=_center)
    row_bands = [(low, high) for x0, low, x1, high in bands if x0 < left and x1 > right]
    cuts = []
    for prev, following in zip(groups, groups[1:]):
        a, b = prev[0], following[0]
        y1, y2 = _center(a), _center(b)
        mid = (y1 + y2) / 2
        old = (a.bottom + b.bottom) / 2
        posting = all(sum((v.left + v.right) / 2 < balance_left for v in group) == 1 for group in (prev, following))
        # A wrapped paragraph may straddle its own amount with no line on the axis.
        nearby = [(y, x, s) for y, x, s in lines if abs(y - mid) <= em / 2]
        first = [x for y, x, _ in lines if abs(y - y1) < em / 3]
        second = [x for y, x, _ in lines if abs(y - y2) < em / 3]
        if posting:
            cut = _document_cut(lines, y1, y2, references, em, row_bands)
            if cut is not None:
                cuts.append(cut)
                continue
        if posting and second and len(nearby) == 1:
            y, x, text = nearby[0]
            paragraph = [(h, edge) for h, edge, _ in lines if y <= h <= 2 * y1 - y + em / 6]
            if x > paragraph[0][1] + em / 2:
                shaded = any(y2 < low < y and high > y1 for low, high in row_bands)
                # A centred multiline paragraph has an internal cadence and
                # a wider break before the next posting.
                paragraph = [h for h, _ in paragraph]
                gaps = [p - q for p, q in zip(paragraph, paragraph[1:])]
                centered = (len(gaps) >= 2 and abs((paragraph[0] + y) / 2 - y1) < em / 6
                            and max(gaps) - min(gaps) < em / 6 and y - y2 > max(gaps))
                # The next full-width line starts its own paragraph. Preserve
                # the inset continuation inside the original row, barring a tie.
                inset = (first and abs(first[0] - second[0]) < em / 3 and x > first[0] + em / 2
                         and y > old and abs(y - mid) > em / 8)
                if re.search(r"\d", text):
                    ambiguous()
                if shaded or centered or inset:
                    cuts.append((y + y2) / 2)
                    continue
        if posting and any(abs(y - mid) <= em / 8 for y, _, _ in nearby):
            ambiguous()
        # Preserve an existing highlight if only whitespace moved.
        cuts.append(mid if any(min(old, mid) <= y <= max(old, mid) for y, _, _ in lines) else old)
    return cuts
