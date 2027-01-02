"""Match complete printed outlines and their visible ink within a single PDF.

A signature retains contour order, segment types, dimensions and spacing.
Coordinates are compared after translation only. The page rendering checks
visibility independently of the path data (clipping, overprinting, masks).
"""
import ctypes
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Outline:
    curves: tuple
    offsets: tuple
    ink: bytes
    characters: tuple = ()

    def matches(self, other):
        if len(self.curves) != len(other.curves) or any(
            abs(a - b) > .55 for a, b in zip(self.offsets, other.offsets, strict=True)
        ):
            return False
        for left, right in zip(self.curves, other.curves, strict=True):
            if len(left) != len(right) or any(
                k != tag or abs(x-u) > .001 or abs(y-v) > .001
                for (k, x, y), (tag, u, v) in zip(left, right, strict=True)
            ):
                return False
        return sum(abs(a-b) for a, b in zip(self.ink, other.ink, strict=True)) <= len(self.ink) * 18


def _contours(obj, *, translation=None):
    import pypdfium2.raw as lib

    count = lib.FPDFPath_CountSegments(obj)
    matrix = obj.get_matrix()
    if not 3 <= count <= 2048 or (obj.level and translation is None) or matrix.b or matrix.c:
        return []
    x, y = ctypes.c_float(), ctypes.c_float()
    groups = []
    for index in range(count):
        part = lib.FPDFPath_GetPathSegment(obj, index)
        if not part or not lib.FPDFPathSegment_GetPoint(part, ctypes.byref(x), ctypes.byref(y)):
            return []
        kind = lib.FPDFPathSegment_GetType(part)
        if kind == lib.FPDF_SEGMENT_MOVETO:
            groups.append([])
        if not groups:
            return []
        px, py = matrix.on_point(x.value, y.value)
        if not math.isfinite(px) or not math.isfinite(py):
            return []
        if translation is not None:
            px += translation[0]
            py += translation[1]
        groups[-1].append((kind, px, py))
    return groups


def _outline(groups, left, right, page_size, strip, strip_left, *, split=False):
    width, height = page_size
    curves, offsets, included = [], [], []
    for group in groups:
        x = min(p[1] for p in group)
        end = max(p[1] for p in group)
        if end < left*width or x > right*width:
            continue
        if x < left*width or end > right*width:
            return None
        y = min(p[2] for p in group)
        offsets.append((x, y, end, max(p[2] for p in group)))
        included.append((x, end, group))
        curves.append(tuple((k, a-x, b-y) for k, a, b in group))
    if not curves:
        return None
    x0 = min(v[0] for v in offsets)
    y0 = min(v[1] for v in offsets)
    x1 = max(v[2] for v in offsets)
    y1 = max(v[3] for v in offsets)
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height and .4 <= y1-y0 <= 24):
        return None
    sx, sy = math.ceil(width * 5) / width, strip.height / height
    rect = (round(x0*sx)-strip_left, round((height-y1)*sy), round(x1*sx)-strip_left, round((height-y0)*sy))
    if rect[2] <= rect[0] or rect[3] <= rect[1]:
        return None
    ink = strip.crop((rect[0]-1, rect[1]-1, rect[2]+1, rect[3]+1)).resize((36, 24)).tobytes()
    if min(ink) > 100 or max(ink) < 155:
        return None
    relative = tuple(c for x, y, _, _ in offsets for c in (x-x0, y-y0))
    characters = []
    if split:
        # Inner loops of e.g. 0 and 8 overlap their enclosing outline in X.
        # A merged or split digit cannot be used as labeled OCR evidence.
        grouped = []
        last = -math.inf
        for x, end, group in sorted(included, key=lambda item: item[0]):
            if x > last:
                grouped.append([])
            grouped[-1].append(group)
            last = max(last, end)
        for group in grouped:
            characters.append(_outline(group, left, right, page_size, strip, strip_left))
    return Outline(tuple(curves), relative, ink, tuple(characters))


@dataclass
class OutlineBudget:
    pixels: int = 48_000_000
    segments: int = 210_000


def _grid_border(obj, width):
    contours = _contours(obj)
    return bool(contours) and all(
        len(group) == 5 and len({x for _, x, _ in group}) == len({y for _, _, y in group}) == 2
        and max(x for _, x, _ in group)-min(x for _, x, _ in group) > .03*width
        for group in contours)


def printed_cells(page, baselines, *, separator, start, budget):
    """Read three disjoint bands of a right-aligned, upright C/D column."""
    import pypdfium2.raw as lib

    width, height = page.get_size()
    if not (200 <= width <= 1200 and 200 <= height <= 1800 and page.get_rotation() == 0
            and .65 < start < separator-.025 and .75 < separator < .96):
        return {}
    candidates, positions, obstructed = {}, {}, set()
    for obj in page.get_objects():
        left, bottom, right, t = obj.get_bounds()
        if right < start*width or left > (separator+.06)*width:
            continue
        hits = [key for key, y in baselines.items() if 1-bottom/height > y and 1-t/height < y+.011]
        if not hits:
            continue
        count = lib.FPDFPath_CountSegments(obj) if obj.type == lib.FPDF_PAGEOBJ_PATH else 0
        budget.segments -= max(count, 1)
        if budget.segments < 0:
            return {}
        if 0 < count <= 20 and _grid_border(obj, width):
            continue
        if (len(hits) == 1 and abs(1-t/height-baselines[hits[0]]) < .005 and count > 20
                and (separator-.006)*width <= left < (separator+.025)*width
                and (separator+.025)*width < right <= (separator+.06)*width):
            positions.setdefault(hits[0], []).append(obj)
            continue
        if (len(hits) != 1 or abs(1-t/height-baselines[hits[0]]) >= .005 or count <= 20
                or not (start*width <= left < (separator-.03)*width and (separator-.04)*width < right < (separator+.06)*width)):
            obstructed.update(hits)
            continue
        candidates.setdefault(hits[0], []).append(obj)
    if not candidates:
        return {}
    budget.pixels -= math.ceil(width*(1-start)*5)*math.ceil(height*5)
    if budget.pixels < 0:
        return {}
    cells = {}
    bitmap = page.render(scale=5, crop=(start*width, 0, 0, 0), grayscale=True)
    try:
        strip = bitmap.to_pil()
        origin = math.ceil(width*5) - strip.width
        for key, objects in candidates.items():
            if len(objects) != 1 or key in obstructed:
                continue
            groups = _contours(objects[0])
            if key in positions:
                if len(positions[key]) != 1 or objects[0].get_bounds()[2] > (separator-.006)*width:
                    continue
                groups.extend(_contours(positions[key][0]))
            bands = [(start, separator-.022), (separator-.022, separator-.006),
                     (separator-.006, separator+.025)]
            cells[key] = tuple(_outline(groups, a, b, (width, height), strip, origin, split=i != 1)
                               for i, (a, b) in enumerate(bands))
    finally:
        bitmap.close()
    return cells
