"""Check independent physical evidence before consuming OCR row or column indices."""
import re
from dataclasses import replace
from statistics import median

from app.application.normalization.text import normalize_upper_text as upper
from app.application.ocr_structure import projected_y, word_slope
from app.application.parsers.pdf.ocr_column_geometry import Grid, center, inside, left, require


def checked_words(item, words, *, require_text=True):
    children = [words.get(key) for key in item.word_ids]
    require(all(child and inside(child) for child in children))
    if children:
        ordered = sorted(children, key=left)
        if require_text:
            require("".join(item.text.split()) == "".join("".join(w.text.split()) for w in ordered))
        if item.bbox:
            require(inside(item))
            box = item.bbox
            for child in children:
                x = left(child) + child.bbox["width"] / 2
                require(left(item) <= x <= left(item) + box["width"]
                        and box["top"] <= center(child) <= box["top"] + box["height"])
    return children


def _located_cell(cell, words):
    if cell.bbox or not cell.word_ids:
        return cell
    children = checked_words(cell, words, require_text=False)
    x = min(left(w) for w in children)
    y = min(w.bbox["top"] for w in children)
    return replace(cell, bbox=dict(left=x, top=y,
                                   width=max(left(w) + w.bbox["width"] for w in children) - x,
                                   height=max(w.bbox["top"] + w.bbox["height"] for w in children) - y))


def check_table_geometry(page, *, excluded_amounts=()):
    """A cell index cannot move a word into a different printed occurrence."""
    words = {word.id: word for word in page.words}
    slope = word_slope(page)
    used = set()
    for table in page.tables:
        columns = {}
        for source in table.rows:
            row = [_located_cell(c, words) for c in source]
            populated = [c for c in row if c.text.strip()]
            if not populated or not (upper(populated[0].text).startswith("DATA") or
                                     re.fullmatch(r"\d{1,2}/\d{1,2}(?:/\d{2,4})?", populated[0].text.strip())):
                continue
            anchor = populated[0]
            located = [c for c in row if c.bbox and c.bbox.get("width")]
            require(all(inside(c) for c in located))
            require(all(left(a) < left(b) for a, b in zip(located, located[1:])))
            if upper(anchor.text).startswith("DATA"):
                columns = {c.column_index: c for c in located}
            for cell in populated:
                children = checked_words(cell, words, require_text=cell.word_ids not in excluded_amounts)
                for child in children:
                    require(child.id not in used)
                    used.add(child.id)
                if cell.column_index in columns and cell.bbox:
                    header = columns[cell.column_index]
                    require(left(cell) <= left(header) + header.bbox["width"]
                            and left(header) <= left(cell) + cell.bbox["width"])
                if not anchor.bbox or not cell.bbox:
                    continue
                height = min(anchor.bbox["height"], cell.bbox["height"])
                require(abs(projected_y(cell, slope) - projected_y(anchor, slope))
                        <= .6 * height + abs(anchor.bbox["height"] - cell.bbox["height"]) / 2)


def _slope(page, lines, height):
    # Use the two independent date columns, never the candidate amount.
    dates = sorted((line for line in lines if re.fullmatch(r"\d\d/\d\d(?:/\d{4})?", line.text)), key=left)
    if not dates:
        return word_slope(page)
    first = left(dates[0])
    second = [line for line in dates if left(line) > first + 3 * height]
    if not second:
        return word_slope(page)
    a = sorted(center(line) for line in dates if left(line) <= first + 3 * height)
    b = sorted(center(line) for line in second)
    if len(a) != len(b):
        return word_slope(page)
    slope = median(v - u for u, v in zip(a, b)) / (median(map(left, second)) - first)
    require(abs(slope) <= .12)
    return slope


def _check_sequence(lines, bands):
    # Only complete, competing rows count. A shuffled stream or a local
    # permutation within one printed row is not an alternative ledger.
    owners = {line.id: i for i, band in enumerate(bands) for line in band}
    pending = []
    has_posting = crossed_position = False
    for line in lines:
        text = upper(line.text)
        if re.fullmatch(r"\d\d/\d\d(?:/\d{4})?", text):
            if len(pending) != 1:
                pending = []
        elif re.match(r"SA[L1I]DO DO DIA\b", text):
            pending = []
        elif not pending:
            continue
        pending.append(line)
        if re.fullmatch(r"[+-]?\s*R\$\s*[+-]?\d[\d.]*,\d\d", text):
            if not line.word_ids and (len(pending) >= 5 or (
                    len(pending) == 2 and re.match(r"SA[L1I]DO DO DIA\b", upper(pending[0].text)))):
                anchor = pending[0]
                core = pending[:-1]
                if all(owners[c.id] == owners[anchor.id] for c in core):
                    crossed = owners[line.id] != owners[anchor.id]
                    if len(pending) >= 5:
                        has_posting = True
                        require(not crossed)
                    else:
                        crossed_position |= crossed
            pending = []
    # A chance label/value adjacency in a completely unordered stream
    # does not establish a competing interpretation of the printed page.
    require(not (has_posting and crossed_position))


def physical_rows(page, *, two_dates=True):
    """Group a shared value column by baseline. Keep original indices for review."""
    lines = sorted(page.lines, key=lambda item: item.line_index)
    if not lines or not any(line.bbox for line in lines):
        return None
    require(len({line.id for line in lines}) == len(lines))
    require(all(inside(line) for line in lines))
    words = {word.id: word for word in page.words}
    used = set()
    for line in lines:
        for child in checked_words(line, words):
            require(child.id not in used)
            used.add(child.id)
    if two_dates:
        check_table_geometry(page)
    height = median(line.bbox["height"] for line in lines)
    grid = Grid(_slope(page, lines, height) if two_dates else word_slope(page), height, (), 0)
    bands = []
    for line in sorted(lines, key=grid.y):
        if not bands or grid.y(line) - grid.y(bands[-1][0]) > .55 * height:
            bands.append([])
        bands[-1].append(line)
    if (not any(len(band) > 1 for band in bands) and max(map(left, lines)) - min(map(left, lines)) < 3 * height
            and not all(re.match(r"^\d\d/\d\d", line.text) and re.search(r"\d[,.]\d\d$", line.text) for line in lines)
            and not any(re.match(r"^\d\d/\d\d", line.text) and len(_pieces(line, words, height)) > 1 for line in lines)):
        # Serial text (one field per line) has no independent horizontal role.
        return None
    if two_dates:
        _check_sequence(lines, bands)
    for band in bands:
        band.sort(key=left)
        require(all(left(a) + a.bbox["width"] <= left(b) + .1 * height for a, b in zip(band, band[1:])))
    if two_dates:
        for band in bands:
            if not re.match(r"^\d\d/\d\d", band[0].text):
                continue
            # LINE can span multiple columns. Use only verified children and
            # preserve their parent index for links back to the original.
            band[:] = [piece for line in band for piece in _pieces(line, words, height)]
        _verify_value_column(bands, height)
    return bands


def _pieces(line, words, height):
    children = sorted((words[key] for key in line.word_ids), key=left)
    if len(children) < 2 or not any(left(b) - left(a) - a.bbox["width"] > 2 * height
                                    for a, b in zip(children, children[1:])):
        return [line]
    return [replace(line, text=w.text, word_ids=(w.id,), bbox=w.bbox) for w in children]


def _verify_value_column(bands, height):
    # Daily controls and postings share a column, but never a row. Infer
    # its horizontal span without looking at any amount's numeric value.
    candidates = [band[-1] for band in bands if len(band) > 1
                  and re.fullmatch(r"(?:[+\-−]?\s*R\$\s*[+\-−]?\s*)?[\d.]+,\d\d", upper(band[-1].text))]
    start = median(left(c) for c in candidates) if candidates else None
    end = median(left(c) + c.bbox["width"] for c in candidates) if candidates else None
    for band in bands:
        if len(band) <= 1 or not re.match(r"^\d\d/\d\d", band[0].text):
            continue
        last = band[-1]
        require(start is not None and left(last) <= end + height and left(last) + last.bbox["width"] >= start - height)
        if re.fullmatch(r"\d\d/\d\d(?:/\d{4})?", band[0].text) and not any(
                re.match(r"SA[L1I]DO DO DIA(?: \d|$)", upper(c.text)) for c in band[1:3]):
            # Two date cells, a type and a memo must precede the value.
            require(len(band) >= 5 and not re.fullmatch(r"[+\-−]?\s*R\$", upper(band[3].text)))
