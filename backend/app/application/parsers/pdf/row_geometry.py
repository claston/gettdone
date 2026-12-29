"""Associate real cells with their nearest printed row, never with a balance gap."""

from bisect import bisect_left
from math import isfinite
from statistics import median

from app.application.parsers.pdf.verified_statements import fail


def row_slope(headers, *, tops=False):
    """Measure scan skew from labels known to share a printed header baseline."""
    slopes = []
    for i, a in enumerate(headers):
        for b in headers[i + 1 :]:
            dx = b.bbox["left"] - a.bbox["left"]
            if abs(dx) > 0.05:
                dy = (b.bbox["top"] + b.bbox["height"] / 2) - (a.bbox["top"] + a.bbox["height"] / 2)
                if tops:
                    dy = b.bbox["top"] - a.bbox["top"]
                if abs(dy) < 0.03:
                    slopes.append(dy / dx)
    slope = median(slopes) if slopes else 0
    return slope if abs(slope) < 0.08 else 0


def baseline(line, slope=0):
    box = line.bbox
    if (not box or not all(isfinite(box.get(key, -1)) and 0 <= box.get(key, -1) <= 1
                           for key in ("left", "top", "height")) or not box["height"]):
        fail("A posição de uma célula está ilegível. Confira as datas e os valores no extrato.")
    return box["top"] + box["height"] / 2 - slope * box["left"]


def supported_slope(anchors, peers, slope):
    """Check the heading against independent columns, without using dates.

    A slanted title alone cannot move dates across dense, level body rows.
    Compare the same cells under both projections even with merged OCR lines.
    """
    if not slope or not anchors or not peers:
        return slope

    def residual(tilt):
        def ordinate(line, top):
            center = baseline(line, tilt)
            return center - line.bbox["height"] / 2 if top else center

        scores = []
        for top in (False, True):
            positions = sorted(ordinate(line, top) for line in anchors)
            distances = []
            for line in peers:
                y = ordinate(line, top)
                k = bisect_left(positions, y)
                distance = min(abs(positions[i] - y) for i in (k - 1, k) if 0 <= i < len(positions))
                distances.append(distance / line.bbox["height"])
            scores.append(median(distances))
        return min(scores)

    return 0 if residual(0) <= residual(slope) else slope


def bind_dates(anchors, dates, *, slope=0, headings=False, sparse=False):
    """Assign every printed date once, before applying any layout-specific carry.

    Include control rows as competitors. Only layouts with standalone group
    headings may use an isolated label above the next row.
    """
    message = "Não foi possível associar uma data ao lançamento. Confira a coluna de datas no extrato."
    ordered = sorted(anchors, key=lambda line: baseline(line, slope))
    if len({line.id for line in ordered}) != len(ordered):
        fail(message)
    positions = [baseline(line, slope) for line in ordered]
    if any(b - a <= .3 * min(first.bbox["height"], second.bbox["height"])
           for a, b, first, second in zip(positions, positions[1:], ordered, ordered[1:])):
        fail(message)
    assigned = {}
    for cell in dates:
        if not cell.bbox or not ordered:
            fail(message)
        y = baseline(cell, slope)
        k = bisect_left(positions, y)
        distances = sorted((abs(positions[i] - y), i) for i in (k - 1, k) if 0 <= i < len(positions))
        distance, index = distances[0]
        height = ordered[index].bbox["height"]
        if height <= 0 or not .4 * height <= cell.bbox["height"] <= 2 * height:
            fail(message)
        # A standalone group heading below a row cannot redate that row.
        isolated = (sparse and distance <= 2 * height + 1e-9
                    and (len(distances) == 1 or distances[1][0] > 2 * distance + .3 * height))
        if (distance > 1.25 * height and not isolated
                or headings and y - positions[index] >= (height + cell.bbox["height"]) / 2):
            if not headings or k == len(positions):
                fail(message)
            index = k
        elif len(distances) > 1 and distances[1][0] - distance <= .3 * height:
            fail(message)
        elif len(distances) > 1:
            other = ordered[distances[1][1]]
            # A tall box can shift the centre past a neighbour while its
            # upper edge still favours the original row.
            def top(line):
                return line.bbox["top"] - slope * line.bbox["left"]

            if abs(top(cell) - top(other)) <= abs(top(cell) - top(ordered[index])):
                fail(message)
        anchor = ordered[index]
        if anchor.id in assigned or cell.page_number != anchor.page_number:
            fail(message)
        assigned[anchor.id] = cell
    return assigned


def local_row_slopes(anchors, descriptions, *, fallback=0):
    """Use independent date/history labels to follow perspective along a scan."""
    matched = {}
    for description in descriptions:
        anchor = nearest_row(description, anchors)
        if anchor is not None and anchor is not description:
            matched.setdefault(anchor.id, []).append(description)
    return {
        anchor.id: row_slope([anchor, matched[anchor.id][0]]) if len(matched.get(anchor.id, [])) == 1 else fallback for anchor in anchors
    }


def nearest_row(cell, anchors, *, slope=0, slopes=None, max_distance=0.03):
    center = cell.bbox["top"] + cell.bbox["height"] / 2
    candidates = sorted(
        (
            abs(
                center
                - (slopes or {}).get(anchor.id, slope) * (cell.bbox["left"] - anchor.bbox["left"])
                - (anchor.bbox["top"] + anchor.bbox["height"] / 2)
            ),
            index,
        )
        for index, anchor in enumerate(anchors)
    )
    if not candidates or candidates[0][0] > max_distance:
        return None
    if len(candidates) > 1 and abs(candidates[0][0] - candidates[1][0]) < 0.0001:
        fail("Uma célula financeira está entre duas linhas e precisa de revisão.")
    return anchors[candidates[0][1]]
