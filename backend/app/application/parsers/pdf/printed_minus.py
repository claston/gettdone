"""Read a trailing minus in the same vector path as a printed, unsigned OCR amount."""
import ctypes
import hashlib
import math
from contextlib import ExitStack, closing

from app.application.parsers.pdf.printed_outlines import OutlineBudget, _contours
from app.application.parsers.pdf.verified_statements import fail
from app.application.source_regions import SourceRegion

_SCALE = 5


def _glyphs(groups, start, stop, radius):
    """Collapse inner contours, keeping gaps between characters."""
    glyphs = []
    for group in sorted(groups, key=lambda g: min(p[1] for p in g)):
        xs, ys = zip(*[(x, y) for _, x, y in group])
        x, y, right, top = min(xs), min(ys), max(xs), max(ys)
        x, y, right, top = x - radius, y - radius, right + radius, top + radius
        if right < start or x > stop:
            continue
        if x < start or right > stop:
            return []
        if glyphs and x <= glyphs[-1][2]:
            a, b, c, d, _ = glyphs.pop()
            glyphs.append((a, min(b, y), max(c, right), max(d, top), None))
        else:
            glyphs.append((x, y, right, top, group))
    return glyphs


def _clear(image):
    """Allow a light, uniform row background. A contrasting stroke in any channel competes."""
    return all(lo >= 210 and hi - lo <= 4 for lo, hi in image.getextrema()[:3])


def _visible(image, bounds, height, origin, start, end, separator, width):
    """Reject masked strokes, vertical overprints and adjacent ink, including other paths."""
    a, b, c, d = bounds
    x, right = (round(v * _SCALE) - origin for v in (a, c))
    y, bottom = (image.height - round(v * _SCALE) for v in (d, b))
    pad = max(2, round(height * _SCALE * .15))
    # Inspect the whole sign slot in the rendering, including marks painted
    # by a different object. An explicit prefix or a second suffix competes.
    mid = (y + bottom) // 2
    radius = round(.41 * height * _SCALE)
    # A padded first digit must not move the prefix search away from the OCR box.
    prefix, first_ink = start
    for left, stop in ((prefix - .035 * width - .25 * height, first_ink - .06 * height),
                       (end + .06 * height, a - .06 * height), (c + .06 * height, separator)):
        rect = (math.ceil(left * _SCALE) - origin, mid - radius,
                math.floor(stop * _SCALE) - origin, mid + radius)
        if rect[2] <= rect[0] or not _clear(image.crop(rect)):
            return False
    region = image.crop((x - pad, y - 2 * pad, right + pad, bottom + 2 * pad))
    # Pale or saturated ink can supply the other arm of a plus sign.
    # Check every color channel outside the bar, but require a dark bar itself.
    for strip in ((0, 0, region.width, 2 * pad - 1),
                  (0, region.height - 2 * pad + 1, region.width, region.height)):
        if not _clear(region.crop(strip)):
            return False
    ink = region.convert("L").point(lambda value: 255 if value < 195 else 0)
    box = ink.getbbox()
    if not box or any(abs(u - v) > 1 for u, v in zip(
            box, (pad, 2 * pad, region.width - pad, region.height - 2 * pad), strict=True)):
        return False
    mark = ink.crop(box)
    return mark.width >= 5 and mark.height >= 2 and mark.histogram()[255] >= .85 * mark.width * mark.height


def _minus(groups, word, separator, size, radius, butt):
    width, height = size
    box = word.bbox
    x, y = box["left"] * width, (1 - box["top"] - box["height"]) * height
    end, h = x + box["width"] * width, box["height"] * height
    stop = min(separator * width, end + 1.3 * h)
    glyphs = _glyphs(groups, x - .2 * h, stop, radius)
    # A leading 1 in a fixed-width cell can leave the first half of its box blank.
    leading_space = min(.45 * h, (end - x) / len(word.text)) if word.text.startswith("1") else .15 * h
    if (len(glyphs) != len(word.text) + 1 or abs(glyphs[0][0] - x) > leading_space
            or abs(glyphs[-2][2] - end) > .15 * h):
        return None
    for char, (_, low, _, high, _) in zip(word.text, glyphs[:-1], strict=True):
        if low < y - .25 * h or high > y + 1.25 * h or (char.isdigit() and not .55 * h <= high - low <= 1.2 * h):
            return None
    a, b, c, d, stroke = glyphs[-1]
    if not stroke:
        return None
    bar = len(stroke) == 5 and len({p[1] for p in stroke}) == len({p[2] for p in stroke}) == 2
    segment = radius and len(stroke) == 2 and stroke[0][2] == stroke[1][2]
    if segment and butt:
        # Butt caps stop at the path endpoint, unlike round or projecting caps.
        a, c = a + radius, c - radius
    rounded = (not radius and [p[0] for p in stroke] == [2, 0, 1, 1, 1, 0, 1, 1, 1]
               and [p[2] for p in stroke] == [b, b, b, d, d, d, d, b, b]
               and [p[1] for p in stroke] == [stroke[0][1], stroke[1][1], c, c, stroke[1][1],
                                             stroke[0][1], a, a, stroke[0][1]])
    if rounded:
        # Cubic end caps reach their extrema at t=1/2, inside the control polygon.
        a += (stroke[0][1] - a) / 4
        c -= (c - stroke[1][1]) / 4
    if (not (bar or segment or rounded)
            or not .2 * h <= a - glyphs[-2][2] <= .8 * h or c + .03 * width >= separator * width
            or not .22 * h <= c - a <= .61 * h or not .055 * h <= d - b <= .18 * h
            or not 2.4 <= (c - a) / (d - b) <= 7 or not .32 * h <= (b + d) / 2 - y <= .65 * h):
        return None
    region = SourceRegion(word.page_number, a / width, 1 - d / height, (c - a) / width, (d - b) / height)
    return region, (a, b, c, d), h, (min(x, glyphs[0][0]), glyphs[0][0]), glyphs[-2][2]


def _page_marks(page, targets, separator, budget):
    import pypdfium2.raw as lib

    width, height = page.get_size()
    if not (200 <= width <= 1200 and 200 <= height <= 1800 and page.get_rotation() == 0):
        return {}
    start = max(0, min((w.bbox["left"] - .04) * width - w.bbox["height"] * height for w in targets))
    origin = math.floor(start * _SCALE)
    trim = max(0, math.floor((1 - separator - .005) * width * _SCALE) - 2)
    marks = {}
    image = None
    with ExitStack() as stack:
        for obj in page.get_objects():
            budget.segments -= 1
            if budget.segments < 0:
                return {}
            if obj.type != lib.FPDF_PAGEOBJ_PATH:
                continue
            count = lib.FPDFPath_CountSegments(obj)
            if not 10 <= count <= 2048:
                continue
            x, y, right, top = obj.get_bounds()
            translation = None
            if obj.level:
                # One unscaled Form XObject. The page rendering also checks clipping.
                parent = obj.container.get_matrix()
                if obj.level != 1 or (parent.a, parent.b, parent.c, parent.d) != (1, 0, 0, 1):
                    continue
                translation = parent.e, parent.f
                x, right = x + parent.e, right + parent.e
                y, top = y + parent.f, top + parent.f
            hits = [w for w in targets if x < width * w.bbox["left"] + .45 * height * w.bbox["height"]
                    and right > width * (w.bbox["left"] + w.bbox["width"])
                    and y < height * (1 - w.bbox["top"] - w.bbox["height"] / 2) < top]
            if len(hits) != 1:
                continue
            budget.segments -= count
            if budget.segments < 0:
                return {}
            word = hits[0]
            fill, draw = ctypes.c_int(), ctypes.c_int()
            if not lib.FPDFPath_GetDrawMode(obj, ctypes.byref(fill), ctypes.byref(draw)):
                continue
            if not fill.value and not draw.value:
                continue
            radius = 0
            if draw.value and not fill.value:
                line = ctypes.c_float()
                matrix = obj.get_matrix()
                if (matrix.a != 1 or matrix.d != 1
                        or not lib.FPDFPageObj_GetStrokeWidth(obj, ctypes.byref(line))):
                    continue
                radius = line.value / 2
            groups = _contours(obj, translation=translation)
            butt = radius and lib.FPDFPageObj_GetLineCap(obj) == lib.FPDF_LINECAP_BUTT
            candidate = _minus(groups, word, separator, (width, height), radius, butt)
            if candidate is None:
                continue
            if image is None:
                budget.pixels -= (math.ceil(width * _SCALE) - origin - trim) * math.ceil(height * _SCALE)
                if budget.pixels < 0:
                    return {}
                crop = (origin / _SCALE, 0, trim / _SCALE, 0)
                bitmap = stack.enter_context(closing(page.render(
                    scale=_SCALE, crop=crop, rev_byteorder=True, prefer_bgrx=True)))
                image = bitmap.to_pil()
            mark, bounds, h, start_x, end_x = candidate
            if _visible(image, bounds, h, origin, start_x, end_x,
                        max(separator * width, bounds[2] + .035 * width), width):
                marks[word.id] = mark if word.id not in marks else None
    return marks


def terminal_debits(raw, extraction, page_number, targets, separator, budget: OutlineBudget):
    """No match on bitmap-only pages, different documents or unbounded geometry."""
    if not raw or not targets or hashlib.sha256(raw).hexdigest() != extraction.document_hash:
        return {}
    import pypdfium2 as pdfium

    try:
        with closing(pdfium.PdfDocument(raw)) as doc:
            if len(doc) != len(extraction.pages):
                return {}
            with closing(doc[page_number - 1]) as page:
                if len(targets) <= 600:
                    marks = _page_marks(page, targets, separator, budget)
                    if min(budget.pixels, budget.segments) >= 0:
                        return marks
                fail("Não foi possível conferir todos os sinais na coluna de valor. Confira os débitos no extrato.")
    except (pdfium.PdfiumError, ValueError, IndexError):
        return {}
