"""Fictional Textract text-mode blocks, in normalized page coordinates."""
import re
from itertools import groupby


def geometry(left, top, width, height):
    box = dict(Left=left, Top=top, Width=width, Height=height)
    polygon = [dict(X=left + dx, Y=top + dy) for dx, dy in ((0, 0), (width, 0), (width, height), (0, height))]
    return dict(BoundingBox=box, Polygon=polygon)


def text_graph(lines, *, split=None, offset=0):
    """Assign stable word IDs before splitting one two-word LINE. Never sort by position."""
    pages, texts, words = [], [], []
    for page, cells in groupby(lines, key=lambda cell: cell["Page"]):
        ids = []
        for cell in cells:
            key, text = cell["Id"], cell["Text"]
            box = cell["Geometry"]["BoundingBox"]
            x, y, h = box["Left"], box["Top"], box["Height"]
            unit = box["Width"] / len(text)
            tokens = []
            for i, token in enumerate(re.finditer(r"\S+", text)):
                dx = offset if key == split and i == 1 else 0
                area = geometry(x + unit * token.start() + dx, y, unit * len(token[0]), h)
                tokens.append(dict(BlockType="WORD", Page=page, Id=f"{key}-w{i}", Text=token[0],
                                   Geometry=area, Confidence=99, TextType="PRINTED"))
            words.extend(tokens)
            if key == split and len(tokens) != 2:
                raise ValueError("expected a two-word reference")
            groups = [[token] for token in tokens] if key == split else [tokens]
            for j, group in enumerate(groups):
                area = group[0]["Geometry"] if key == split else geometry(x, y, box["Width"], h)
                ids.append(f"{key}-{j}" if key == split else key)
                texts.append(dict(BlockType="LINE", Page=page, Id=ids[-1], Text=" ".join(t["Text"] for t in group),
                                  Geometry=area, Confidence=99, Relationships=[dict(Type="CHILD", Ids=[t["Id"] for t in group])]))
        pages.append(dict(BlockType="PAGE", Page=page, Id=f"p{page}", Geometry=geometry(0, 0, 1, 1),
                          Relationships=[dict(Type="CHILD", Ids=ids)]))
    return (*pages, *texts, *words)


def swap_lines(blocks, first, second):
    """Exchange only two array slots. PAGE children and the entire WORD stream stay fixed."""
    result = list(blocks)
    i, j = (next(k for k, b in enumerate(result) if b["BlockType"] == "LINE" and b["Id"] == key)
            for key in (first, second))
    result[i], result[j] = result[j], result[i]
    return tuple(result)
