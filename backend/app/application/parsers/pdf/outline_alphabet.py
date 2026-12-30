"""Recognize isolated, upright capital print paths against a public PDF font.

The dictionary comes from PDFium's standard Helvetica, never from the document.
A path must agree with its painted pixels. Neither a balance nor a memo can
supply an unreadable symbol.
"""

import ctypes
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter


class UnreadableOutline(ValueError):
    pass


def require(condition):
    if not condition:
        raise UnreadableOutline()


def rectangle(path):
    return (
        len(path) == 5
        and path[0][1:] == path[-1][1:]
        and all(a[1] == b[1] or a[2] == b[2] for a, b in zip(path, path[1:]))
        and len({a[1] for a in path}) == len({a[2] for a in path}) == 2
    )


def bounds(paths):
    points = [p for path in paths for p in path]
    return (min(p[1] for p in points), min(p[2] for p in points), max(p[1] for p in points), max(p[2] for p in points))


def _polygon(path):
    points = [path[0][1:]]
    i = 1
    while i < len(path):
        kind, x, y = path[i]
        if kind == 0:
            points.append((x, y))
        else:
            require(kind == 1 and i + 2 < len(path) and path[i + 1][0] == path[i + 2][0] == 1)
            a, b = points[-1]
            _, u, v = path[i + 1]
            _, r, s = path[i + 2]
            for j in range(1, 9):
                t = j / 8
                h = 1 - t
                points.append(
                    (
                        h**3 * a + 3 * h * h * t * x + 3 * h * t * t * u + t**3 * r,
                        h**3 * b + 3 * h * h * t * y + 3 * h * t * t * v + t**3 * s,
                    )
                )
            i += 2
        i += 1
    return points


def _paint(paths):
    left, bottom, right, top = bounds(paths)
    require(right > left and top > bottom)
    scale = 96 / max(right - left, top - bottom)
    ink = Image.new("1", (round((right - left) * scale) + 1, round((top - bottom) * scale) + 1))
    for path in paths:
        part = Image.new("1", ink.size)
        points = [(round((x - left) * scale), round((top - y) * scale)) for x, y in _polygon(path)]
        require(len(points) >= 3)
        ImageDraw.Draw(part).polygon(points, fill=1)
        ink = ImageChops.logical_xor(ink, part)
    require(ink.getbbox())
    return ink.crop(ink.getbbox()).convert("L")


def _template(ink):
    return ink.resize((32, 40), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(1.4)), ink.width / ink.height


def _difference(a, b):
    return sum(i * n for i, n in enumerate(ImageChops.difference(a, b).histogram())) / (255 * a.width * a.height)


@lru_cache(maxsize=1)
def _alphabet():
    # Called only under the PDFium lock.
    import pypdfium2 as pdfium
    import pypdfium2.raw as lib

    result = {}
    with pdfium.PdfDocument.new() as doc:
        font = lib.FPDFText_LoadStandardFont(doc, b"Helvetica")
        require(font)
        try:
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789&/":
                glyph = lib.FPDFFont_GetGlyphPath(font, ord(letter), 10)
                require(glyph)
                x, y = ctypes.c_float(), ctypes.c_float()
                paths = []
                for i in range(lib.FPDFGlyphPath_CountGlyphSegments(glyph)):
                    segment = lib.FPDFGlyphPath_GetGlyphPathSegment(glyph, i)
                    require(segment and lib.FPDFPathSegment_GetPoint(segment, x, y))
                    kind = lib.FPDFPathSegment_GetType(segment)
                    if kind == lib.FPDF_SEGMENT_MOVETO:
                        paths.append([])
                    paths[-1].append((kind, x.value, y.value))
                result[letter] = _template(_paint(paths))
        finally:
            lib.FPDFFont_Close(font)
    return result


def _capital(ink):
    sample, ratio = _template(ink)
    scores = sorted((_difference(sample, ref) + 0.21 * abs(ratio - r) / max(ratio, r), letter) for letter, (ref, r) in _alphabet().items())
    (score, letter), (second, _) = scores[:2]
    require(score < 0.225 and second - score > 0.012)
    return letter


def _label(paths, unit, ink):
    left, bottom, right, top = bounds(paths)
    w, h = (right - left) / unit, (top - bottom) / unit
    if h <= 0.21 and w > 0.24:
        require(w < 0.62 and len(paths) == 1 and rectangle(paths[0]))
        return "-"
    if w <= 0.25 and h <= 0.22:
        require(0.7 < w / h < 1.4)
        return "."
    if w <= 0.29 and 0.24 < h < 0.47:
        require(w < h and len(paths) == 1 and not rectangle(paths[0]))
        return ","
    require(0.86 < h < 1.45 and 0.07 < w < 1.5)
    if h > 1.13 and len(paths) > 1:
        accents = [p for p in paths if min(v[2] for v in p) > bottom + unit * 0.95]
        if len(accents) == 1:
            mark = accents[0]
            body = [p for p in paths if p is not mark]
            letter = _capital(_paint(body))
            if letter in "AO" and sum(tag == 1 for tag, _, _ in mark) >= 12:
                return "Ã" if letter == "A" else "Õ"
            if letter in "AEO" and len(mark) == 8 and not any(tag == 1 for tag, _, _ in mark):
                xs = [x for _, x, _ in mark]
                ys = [y for _, _, y in mark]
                peak = [x for x, y in zip(xs, ys) if y == max(ys)]
                require(peak and min(xs) < min(peak) <= max(peak) < max(xs) and len(set(ys)) == 3)
                return {"A": "Â", "E": "Ê", "O": "Ô"}[letter]
            require(letter == "I" and len(mark) == 5 and not rectangle(mark))
            return "Í"
    letter = _capital(ink)
    # An eight has rounded lobes, no stem spanning most of its height.
    if letter == "8":
        require(
            len(paths) == 3
            and not any(q[0] == 0 and abs(p[2] - q[2]) > 0.5 * (top - bottom) for path in paths for p, q in zip(path, path[1:]))
        )
    return letter


@dataclass(frozen=True)
class Symbol:
    left: float
    top: float
    right: float
    bottom: float
    text: str
    color: str
    separated: bool


@lru_cache(maxsize=128)
def _intensity(peak):
    return tuple(min(255, round(i * 255 / peak)) for i in range(256))


class Alphabet:
    """Bound work by distinct printed forms, and check visibility per occurrence."""

    def __init__(self, unit, numbers):
        self.unit = unit
        self.samples = {}
        self.numbers = numbers

    def read(self, paths, color, page_height, bitmap, scale):
        if len(paths) > 1 and all(rectangle(p) for p in paths):
            # Some writers batch adjacent vertical stems into one paint command.
            require(all(0.085 < (max(v[1] for v in p) - min(v[1] for v in p)) / self.unit < 0.21 for p in paths))
            for p in paths:
                yield self._symbol([p], color, page_height, bitmap, scale, True)
        else:
            yield self._symbol(paths, color, page_height, bitmap, scale, False)

    def _symbol(self, paths, color, page_height, bitmap, scale, separated):
        left, b, r, t = bounds(paths)
        require(left >= 0 and 0 <= b < t <= page_height and left < r)
        geometry = tuple((tag, (x - left) / self.unit, (y - b) / self.unit) for path in paths for tag, x, y in path)
        tags = tuple(tag for tag, x, y in geometry)
        choices = self.samples.get(tags, ())
        for original, letter, ink in choices:
            if all(max(abs(x - u), abs(y - v)) < 0.026 for (_, x, y), (_, u, v) in zip(original, geometry, strict=True)):
                break
        else:
            require(sum(map(len, self.samples.values())) < 128)
            glyph = _paint(paths)
            letter = _label(paths, self.unit, glyph)
            if letter in "0123456789.,-/":
                # All pages must use one coherent numeric alphabet. A shape
                # from another face must not borrow a digit's label.
                first = self.numbers.setdefault(letter, geometry)
                require(
                    len(first) == len(geometry)
                    and all(
                        k == tag and max(abs(x - u), abs(y - v)) < 0.045 for (k, x, y), (tag, u, v) in zip(first, geometry, strict=True)
                    )
                )
            ink = glyph.resize((16, 20), Image.Resampling.LANCZOS)
            self.samples.setdefault(tags, []).append((geometry, letter, ink))
        x, y = scale
        box = (round(left * x), round((page_height - t) * y), round(r * x), round((page_height - b) * y))
        require(0 <= box[0] < box[2] <= bitmap.width and 0 <= box[1] < box[3] <= bitmap.height)
        visible = ImageChops.invert(bitmap.crop(box))
        peak = visible.getextrema()[1]
        require(peak > 115)
        visible = visible.resize(ink.size).point(_intensity(peak))
        require(_difference(visible, ink) < 0.26)
        return Symbol(left, page_height - t, r, page_height - b, letter, color, separated)
