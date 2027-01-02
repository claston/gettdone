"""Read a trailing minus in the same vector path as a printed, unsigned OCR amount."""
import hashlib
import math
from contextlib import ExitStack, closing

from app.application.parsers.pdf.printed_outlines import OutlineBudget, _contours
from app.application.parsers.pdf.verified_statements import fail
from app.application.source_regions import SourceRegion

_SCALE = 5


def _glyphs(groups, start, stop):
    """Collapse inner contours, keeping gaps between characters."""
    glyphs = []
    for group in sorted(groups, key=lambda g: min(p[1] for p in g)):
        xs, ys = zip(*[(x, y) for _, x, y in group])
        x, y, right, top = min(xs), min(ys), max(xs), max(ys)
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
    for left, stop in ((start - .035 * width - .25 * height, start - .1 * height),
                       (end + .06 * height, a - .06 * height), (c + .06 * height, separator)):
        rect = (math.ceil(left * _SCALE) - origin, mid - radius,
                math.floor(stop * _SCALE) - origin, mid + radius)
        if rect[2] <= rect[0] or image.crop(rect).getextrema()[0] < 195:
            return False
    region = image.crop((x - pad, y - 2 * pad, right + pad, bottom + 2 * pad))
    ink = region.point(lambda value: 255 if value < 195 else 0)
    box = ink.getbbox()
    if not box or any(abs(u - v) > 1 for u, v in zip(
            box, (pad, 2 * pad, region.width - pad, region.height - 2 * pad), strict=True)):
        return False
    mark = ink.crop(box)
    return mark.width >= 5 and mark.height >= 2 and mark.histogram()[255] >= .85 * mark.width * mark.height


def _minus(groups, word, separator, size):
    width, height = size
    box = word.bbox
    x, y = box["left"] * width, (1 - box["top"] - box["height"]) * height
    end, h = x + box["width"] * width, box["height"] * height
    stop = min(separator * width, end + 1.3 * h)
    glyphs = _glyphs(groups, x - .2 * h, stop)
    if len(glyphs) != len(word.text) + 1 or abs(glyphs[0][0] - x) > .15 * h or abs(glyphs[-2][2] - end) > .15 * h:
        return None
    for char, (_, low, _, high, _) in zip(word.text, glyphs[:-1], strict=True):
        if low < y - .25 * h or high > y + 1.25 * h or (char.isdigit() and not .55 * h <= high - low <= 1.2 * h):
            return None
    a, b, c, d, stroke = glyphs[-1]
    if (not stroke or len(stroke) != 5 or len({p[1] for p in stroke}) != 2 or len({p[2] for p in stroke}) != 2
            or not .2 * h <= a - glyphs[-2][2] <= .8 * h or c + .035 * width >= separator * width
            or not .22 * h <= c - a <= .58 * h or not .055 * h <= d - b <= .18 * h
            or not 2.4 <= (c - a) / (d - b) <= 6 or not .32 * h <= (b + d) / 2 - y <= .65 * h):
        return None
    region = SourceRegion(word.page_number, a / width, 1 - d / height, (c - a) / width, (d - b) / height)
    return region, (a, b, c, d), h, glyphs[0][0], glyphs[-2][2]


def _page_marks(page, targets, separator, budget):
    import pypdfium2.raw as lib

    width, height = page.get_size()
    if not (200 <= width <= 1200 and 200 <= height <= 1800 and page.get_rotation() == 0):
        return {}
    start = max(0, min((w.bbox["left"] - .04) * width - w.bbox["height"] * height for w in targets))
    origin = math.floor(start * _SCALE)
    trim = max(0, math.floor((1 - separator) * width * _SCALE) - 2)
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
            hits = [w for w in targets if x < width * w.bbox["left"] + 1
                    and right > width * (w.bbox["left"] + w.bbox["width"])
                    and y < height * (1 - w.bbox["top"] - w.bbox["height"] / 2) < top]
            if len(hits) != 1:
                continue
            budget.segments -= count
            if budget.segments < 0:
                return {}
            word = hits[0]
            candidate = _minus(_contours(obj), word, separator, (width, height))
            if candidate is None:
                continue
            if image is None:
                budget.pixels -= (math.ceil(width * _SCALE) - origin - trim) * math.ceil(height * _SCALE)
                if budget.pixels < 0:
                    return {}
                crop = (origin / _SCALE, 0, trim / _SCALE, 0)
                bitmap = stack.enter_context(closing(page.render(scale=_SCALE, crop=crop, grayscale=True)))
                image = bitmap.to_pil()
            mark, bounds, h, start_x, end_x = candidate
            if _visible(image, bounds, h, origin, start_x, end_x, separator * width, width):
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
