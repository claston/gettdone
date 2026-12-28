"""Physical cells in a dated credit/debit ledger with a position on each row."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from statistics import median

from app.application.document_extraction_models import ExtractedLine
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.native_table_source import split_native_columns
from app.application.parsers.pdf.verified_statements import fail

HEADINGS = ("DATA", "LANCAMENTO", "DCTO.", "CREDITO", "DEBITO", "SALDO")


def label(line):
    return upper(line.text).removesuffix(" (R$)")


def require(condition):
    if not condition:
        fail("Não foi possível separar com segurança os lançamentos e saldos. Confira as linhas e colunas do extrato.")


def left(line):
    return line.bbox["left"]


def center(line):
    return line.bbox["top"] + line.bbox["height"] / 2


def inside(line):
    box = line.bbox or {}
    return all(0 <= box.get(axis, -1) < box.get(axis, -1) + box.get(size, 0) <= 1.00001
               for axis, size in (("left", "width"), ("top", "height")))


@dataclass(frozen=True)
class Cell:
    line: ExtractedLine
    column: int
    y: float


@dataclass(frozen=True)
class Grid:
    slope: float
    height: float
    edges: tuple[float, ...]
    top: float

    def y(self, line):
        return center(line) - self.slope * left(line)

    @classmethod
    def locate(cls, lines):
        # Fit the headings, independently of the order and values of postings.
        heads = []
        for key in HEADINGS[1:]:
            candidates = [line for line in lines if label(line) == key]
            require(len(candidates) == 1)
            heads.append(candidates[0])
        height = median(line.bbox["height"] for line in heads)
        span = left(heads[-1]) - left(heads[0])
        require(span > .18 and all(left(a) < left(b) for a, b in zip(heads, heads[1:])))
        slopes = [(center(b) - center(a)) / (left(b) - left(a))
                  for i, a in enumerate(heads) for b in heads[i+1:] if left(b) - left(a) > span / 3]
        slope = median(slopes)
        top = median(center(line) - slope * left(line) for line in heads)
        require(abs(slope) <= .12 and all(abs(center(h) - slope * left(h) - top) < .55 * height for h in heads))
        dates = [line for line in lines if label(line) == "DATA" and abs(center(line) - slope * left(line) - top) < .55 * height]
        require(len(dates) == 1 and left(dates[0]) < left(heads[0]))
        spacing = median(left(b) - left(a) for a, b in zip(heads[1:], heads[2:]))
        edges = tuple(left(h) - .22 * spacing for h in heads)
        require(left(dates[0]) < edges[0] and all(b - a > .45 * spacing for a, b in zip(edges, edges[1:])))
        return cls(slope, height, edges, top)

    def cells(self, page):
        words = {w.id: w for w in page.words}

        def merged(line):
            if self.y(line) < self.top + .65 * self.height or not line.word_ids:
                return False
            children = [words.get(key) for key in line.word_ids]
            if not all(w and inside(w) for w in children):
                return False
            if len({bisect_right(self.edges, left(w)) for w in children}) <= 1:
                return False
            for word in children:
                if word.polygon:
                    # A child spanning a column boundary has no unique role.
                    require(all(bisect_right(self.edges, point["x"]) == bisect_right(self.edges, left(word))
                                for point in word.polygon))
            # A missing child must not silently truncate a history or amount.
            require("".join(line.text.split()) == "".join(w.text for w in sorted(children, key=left)))
            return True

        cutoff = min((self.y(line) for line in page.lines if label(line) == "TOTAL"
                      and left(line) < self.edges[1] and self.y(line) > self.top), default=2)
        split = split_native_columns(page, self.edges, include=lambda line: self.y(line) <= cutoff + self.height and merged(line))
        return sorted((Cell(line, bisect_right(self.edges, left(line)), self.y(line)) for line in split.lines),
                      key=lambda c: (c.y, left(c.line)))

    def rows(self, cells):
        # Index positions once. A cell must belong to a single row, and its
        # owner must also agree with the reference and amount when present.
        positions = [c.y for c in cells if c.column == 5]
        require(positions and all(b - a > 1.15 * self.height for a, b in zip(positions, positions[1:])))
        groups = [[[] for _ in HEADINGS] for _ in positions]
        for cell in cells:
            if cell.column < 5:
                require(left(cell.line) + cell.line.bbox["width"] <= self.edges[cell.column] + .01)
            i = self.owner(positions, cell.y, 1.75 if cell.column == 1 else .58)
            groups[i][cell.column].append(cell)
        for i, group in enumerate(groups):
            require(all(len(col) <= 1 for j, col in enumerate(group) if j != 1))
            memo = group[1]
            if memo:
                for j in range(max(0, i-1), min(i+2, len(groups))):
                    if j == i:
                        continue
                    for cell in memo:
                        here = max(abs(cell.y - link.y) for col in group[2:] for link in col)
                        require(all(abs(cell.y - link.y) > here + .3 * self.height
                                    for col in groups[j][2:] for link in col))
                self.order_memo(memo, positions[i])
            yield tuple([c.line for c in col] for col in group)

    def owner(self, positions, y, limit):
        k = bisect_left(positions, y)
        nearby = sorted((abs(y - positions[i]), i) for i in (k-1, k) if 0 <= i < len(positions))
        require(nearby[0][0] <= limit * self.height)
        require(len(nearby) == 1 or nearby[1][0] - nearby[0][0] > .3 * self.height)
        return nearby[0][1]

    def order_memo(self, memo, position):
        # Two lines may straddle the anchors or wrap below an aligned first line.
        # Within a baseline the printed horizontal order wins over OCR order.
        bands = []
        for cell in memo:
            if not bands or cell.y - bands[-1][0].y > .35 * self.height:
                bands.append([])
            bands[-1].append(cell)
        centered = (max(abs(c.y - position) for c in memo) <= 1.12 * self.height
                    and abs((memo[0].y + memo[-1].y) / 2 - position) <= .5 * self.height)
        wrapped = (len(bands) == 2 and abs(memo[0].y - position) <= .2 * self.height
                   and abs(min(left(c.line) for c in bands[0]) - min(left(c.line) for c in bands[1])) <= self.height)
        require(len(bands) <= 2 and (centered or wrapped))
        if len(bands) == 2:
            require(bands[1][0].y - bands[0][-1].y > .6 * self.height)
        for band in bands:
            band.sort(key=lambda c: left(c.line))
            require(all(left(a.line) + a.line.bbox["width"] <= left(b.line) for a, b in zip(band, band[1:])))
        memo[:] = [c for band in bands for c in band]
