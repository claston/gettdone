"""Path-only six-column cash printouts with colored amounts and daily controls."""

import ctypes
import re
from bisect import bisect_right
from contextlib import closing
from dataclasses import asdict, dataclass, field, replace
from statistics import median

from app.application.monetary_trace import observe_outline
from app.application.normalization.money import money_float
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import unsettled_heading
from app.application.parsers.pdf.itau_terminal_controls import TOTAL
from app.application.parsers.pdf.native_unicred_grid import _PDFIUM_LOCK
from app.application.parsers.pdf.outline_alphabet import Alphabet, UnreadableOutline, bounds, rectangle, require
from app.application.parsers.pdf.printed_outlines import _contours
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.source_regions import SourceRegion

LAYOUT = "outlined_daily_cash_grid_v1"
_TAX = re.compile(r"(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})")
_AMOUNT = re.compile(rf"-?{NUMBER}")


@dataclass
class _Budget:
    numbers: dict = field(default_factory=dict)
    paths: int = 48000
    segments: int = 1800000
    pixels: int = 100_000_000


def _paint_type(obj, lib):
    mode, stroke = ctypes.c_int(), ctypes.c_int()
    rgba = [ctypes.c_uint() for _ in range(4)]
    require(lib.FPDFPath_GetDrawMode(obj, mode, stroke) and mode.value and not stroke.value)
    require(lib.FPDFPageObj_GetFillColor(obj, *rgba))
    r, g, b, a = (c.value for c in rgba)
    require(a == 255)
    if min(r, g, b) > 165 and max(r, g, b) < 245 and max(r, g, b) - min(r, g, b) < 25:
        return "rule"
    if max(r, g, b) < 65:
        return "black"
    if r - max(g, b) > 65 and max(g, b) < 65:
        return "red"
    require(g - max(r, b) > 45 and max(r, b) < 65)
    return "green"


def _clusters(values, epsilon):
    groups = []
    for x in sorted(values):
        if not groups or x - groups[-1][0] > epsilon:
            groups.append([])
        groups[-1].append(x)
    return [median(group) for group in groups]


def _sheet(page, budget, lib):
    width, height = page.get_size()
    require(200 <= width <= 1100 and 200 <= height <= 1550 and not page.get_rotation())
    require(not lib.FPDFPage_GetAnnotCount(page))
    rules, glyphs = [], []
    for obj in page.get_objects():
        require(obj.type == lib.FPDF_PAGEOBJ_PATH and not obj.level)
        budget.paths -= 1
        count = lib.FPDFPath_CountSegments(obj)
        budget.segments -= count
        require(3 <= count <= 320 and min(budget.segments, budget.paths) >= 0)
        clip = lib.FPDFPageObj_GetClipPath(obj)
        require(not clip or lib.FPDFClipPath_CountPaths(clip) <= 0)
        paths = _contours(obj)
        require(paths)
        color = _paint_type(obj, lib)
        if color == "rule":
            for path in paths:
                require(rectangle(path))
                x, b, r, t = bounds([path])
                require(0 <= x < r <= width and 0 <= b < t <= height and t - b < 0.003 * height)
                rules.append((x, height - (b + t) / 2, r))
        else:
            glyphs.append((paths, color))
    require(glyphs and rules)
    heights = [t - b for paths, _ in glyphs for _, b, _, t in [bounds(paths)]]
    unit = median(heights)
    require(3 < unit < 17 and 0.004 < unit / height < 0.025)
    starts = _clusters([x for x, _, r in rules if 4 * unit < r - x < width * 0.4], unit * 0.15)
    require(len(starts) == 6 and all(b - a > 5 * unit for a, b in zip(starts, starts[1:])))
    ends = [r for x, _, r in rules if abs(x - starts[-1]) < unit * 0.15 and r - x > 4 * unit]
    require(ends)
    edges = [*starts, median(ends)]
    stops = _clusters([y for x, y, r in rules if abs(x - starts[0]) < unit * 0.15 and abs(r - starts[1]) < unit * 0.15], unit * 0.32)
    require(len(stops) >= 2 and all(b - a > 1.55 * unit for a, b in zip(stops, stops[1:])))
    for x, y, r in rules:
        # No neutral dash inside a cell, or line that can hide a sign.
        require(any(abs(x - start) < 0.18 * unit for start in edges) and (r - x > 4 * unit or x >= edges[-1] - 0.2 * unit))
        if x < edges[-1] - 0.2 * unit:
            require(any(abs(y - stop) < 0.22 * unit for stop in stops))
    scale = 32 / unit
    pixels = int((width * scale + 1) * (height * scale + 1))
    budget.pixels -= pixels
    require(pixels <= 16_000_000 and budget.pixels >= 0)
    groups = {}
    alphabet = Alphabet(unit, budget.numbers)
    with closing(page.render(scale=scale, grayscale=True)) as render:
        bitmap = render.to_pil()
        ratio = bitmap.width / width, bitmap.height / height
        for paths, color in glyphs:
            for symbol in alphabet.read(paths, color, height, bitmap, ratio):
                col = bisect_right(starts, symbol.left) - 1
                require(0 <= col < 6 and symbol.right <= edges[col + 1] + 0.05 * unit)
                k = bisect_right(stops, symbol.top)
                require(bisect_right(stops, symbol.bottom) == k)
                require(not k or symbol.top - stops[k - 1] > 0.19 * unit)
                require(k == len(stops) or stops[k] - symbol.bottom > 0.19 * unit)
                groups.setdefault(k, [[] for _ in starts])[col].append(symbol)
    require(all(k in groups for k in range(1, len(stops))))
    for key, parts in sorted(groups.items()):
        symbols = [s for cell in parts for s in cell]
        left, top = min(s.left for s in symbols), min(s.top for s in symbols)
        right, bottom = max(s.right for s in symbols), max(s.bottom for s in symbols)
        require(bottom - top < 5 * unit and 0 <= top < bottom <= height)
        if key == 0:
            require(stops[0] - top < 5 * unit)
        if key == len(stops):
            require(bottom - stops[-1] < 5 * unit)
        yield parts, unit, (left / width, top / height, (right - left) / width, (bottom - top) / height)


def _cell(symbols, unit, *, text=False):
    if not symbols:
        return ""
    lines = []
    for s in sorted(symbols, key=lambda s: s.bottom):
        if not lines or s.bottom - lines[-1][0].bottom > 0.78 * unit:
            lines.append([])
        lines[-1].append(s)
    require(len(lines) <= (3 if text else 1))
    result = []
    for line in lines:
        last = None
        word = ""
        for s in sorted(line, key=lambda s: s.left):
            if last is not None:
                gap = (s.left - last) / unit
                require(-0.12 < gap < (0.95 if text else 0.45))
                if text and gap > 0.25:
                    word += " "
            word += s.text
            last = s.right
        result.append(word)
    return " ".join(result)


def _numeric_baseline(parts, unit):
    digits = [s.bottom for s in parts[0] if s.text.isdigit()]
    require(digits)
    baseline = median(digits)
    for i in (0, 3, 4, 5):
        for symbol in parts[i]:
            bottom = (symbol.bottom - baseline) / unit
            if symbol.text == ",":
                require(0.08 < bottom < 0.42)
            elif symbol.text == "-":
                require(-0.56 < bottom < -0.14)
            elif symbol.text == "/":
                require(-0.1 < bottom < 0.25)
            else:
                require(abs(bottom) < 0.09)
    for cell in parts[1:3]:
        if cell:
            centers = [s.bottom for s in cell if s.text.isalpha() or s.text.isdigit()]
            require(centers and abs((min(centers) + max(centers)) / 2 - baseline) < 0.42 * unit)


def _decode(parts, unit):
    require(all(s.color == "black" for i, cell in enumerate(parts) if i != 4 for s in cell))
    date, history, name, tax, amount, position = [_cell(c, unit, text=i in (1, 2)) for i, c in enumerate(parts)]
    require(re.fullmatch(DATE, date) and history and bool(amount) != bool(position))
    require(_AMOUNT.fullmatch(amount or position))
    _numeric_baseline(parts, unit)
    require(not tax or _TAX.fullmatch(tax))
    require(not name or tax)
    if position:
        require(not name and not tax and upper(history) == TOTAL)
    else:
        require(not re.match(r"^(?:SALDOS?|TOTAL|TOTAIS|SUBTOTAL|RESUMO|LIMITE)\b", upper(history)))
        require(
            not unsettled_heading(history)
            and not re.search(
                r"\b(?:AGENDAD[OA]S?|PROGRAMAD[OA]S?|FUTUR[OA]S?|PENDENTES?|PREVIST[OA]S?|"
                r"NAO EFETIVAD[OA]S?|A (?:CONFIRMAR|REALIZAR|EFETIVAR|COMPENSAR))\b",
                upper(history),
            )
        )
        color = "red" if amount.startswith("-") else "green"
        require(all(s.color == color for s in parts[4]))
    line = " ".join(filter(None, (date, history, name, tax, amount, position)))
    unclear = any(s.separated for cell in parts for s in cell)
    return day(date), " ".join(filter(None, (history, name, tax))), money(amount or position), bool(position), line, unclear


def _records(document, lib):
    budget = _Budget()
    rows, pages, controls = [], [], []
    last_date = None
    for number in range(1, len(document) + 1):
        lines = []
        with closing(document[number - 1]) as page:
            for parts, unit, box in _sheet(page, budget, lib):
                date, description, value, control, line, unclear = _decode(parts, unit)
                require(last_date is None or date <= last_date)
                last_date = date
                lines.append(line)
                region = SourceRegion(number, *box)
                observe_outline(region, len(lines), line, control)
                if control:
                    controls.append((date, value, len(rows), number, len(lines), region))
                    continue
                require(value != 0)
                posting = _row(number, len(lines), date, description, money_float(value))
                flags = ["ocr_description_confidence_unconfirmed"] if unclear else []
                rows.append((replace(posting, source_regions=[region], warnings=flags), value))
        require(lines)
        pages.append("\n".join(lines))
    require(len(controls) >= 3 and len(rows) > len(controls))
    return rows, pages, controls


def _verified(rows, pages, controls):
    # The available daily position precedes its postings in this descending
    # representation. Check each interval independently, never infer an edge.
    for i, (date, total, start, *_) in enumerate(controls):
        end = controls[i + 1][2] if i + 1 < len(controls) else len(rows)
        if (
            end <= start
            or any(row.transaction.date != date for row, _ in rows[start:end])
            or (start and rows[start - 1][0].transaction.date <= date)
        ):
            fail()
        if i + 1 < len(controls) and total - controls[i + 1][1] != sum(value for _, value in rows[start:end]):
            fail("Os valores do trecho não conferem com os saldos diários. Confira o extrato original.")
    postings = []
    for i, (row, _) in enumerate(rows):
        if i < controls[0][2] or i >= controls[-1][2]:
            row = replace(row, warnings=[*row.warnings, "unbounded_cash_interval", "manual_review_recommended"])
        postings.append(row)
    evidence = [
        {
            "kind": "aggregate",
            "date": date,
            "amount": str(value),
            "page": page,
            "line": line,
            "label": TOTAL,
            "source_regions": [asdict(region)],
        }
        for date, value, _, page, line, region in controls
    ]
    part = {
        "id": "statement-1",
        "document_type": "bank_statement",
        "included_in_statement": True,
        "pages": list(range(1, len(pages) + 1)),
        "requires_review": True,
        "opening_scope": "unknown",
        "balance_controls": evidence,
    }
    statement = VerifiedStatement(
        postings,
        LAYOUT,
        None,
        None,
        partial=True,
        balance_bounds_unavailable=True,
        printed_balance_checks=len(controls) - 1,
        candidate_rows=len(postings),
        visual_text="",
        document_parts=[part],
    )
    return statement, tuple(pages)


def read_outlined_cash_grid(raw):
    import pypdfium2 as pdfium

    try:
        with _PDFIUM_LOCK, pdfium.PdfDocument(raw) as document:
            require(1 <= len(document) <= 16)
            result = _records(document, pdfium.raw)
    except (UnreadableOutline, pdfium.PdfiumError, OverflowError):
        return None
    return _verified(*result)
