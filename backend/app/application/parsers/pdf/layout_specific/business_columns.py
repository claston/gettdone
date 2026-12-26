"""Bind business statement fields before narrative sign inference."""
import re
from dataclasses import dataclass, replace

from app.application.document_extraction_models import ExtractedWord
from app.application.normalization.pdf_amount_tokens import find_amount_tokens, is_amount_like
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.statement_columns import (
    ambiguous,
    checked_value,
    direction_for_type,
    directional_value,
    pending_section,
    printed_sign,
    section_state,
)


def business_pages(raw, pages):
    """Number visual rows once, keeping their WORDs even for column-major PDFs."""
    from app.application.parsers.pdf.native_table_source import read_native_table_source

    source = read_native_table_source(raw, preserve_text_objects=True)
    visual = []
    for page in source.pages:
        groups = []
        for part in sorted(page.lines, key=lambda item: item.bbox["top"]):
            if not groups or part.bbox["top"] - groups[-1][0].bbox["top"] > part.bbox["height"] * .35:
                groups.append([])
            groups[-1].append(part)
        rows = []
        for index, group in enumerate(groups, 1):
            group.sort(key=lambda item: item.bbox["left"])
            rows.append(replace(group[0], line_index=index, bbox=None, text=" ".join(item.text for item in group),
                                word_ids=tuple(key for item in group for key in item.word_ids)))
        # Retain original spaces in single-stream text. In particular, a blank
        # optional field may be represented by two adjacent separators.
        plain = pages[page.page_number - 1].splitlines() if page.page_number <= len(pages) else []
        if [r.text.split() for r in rows] == [line.split() for line in plain]:
            rows = [replace(row, text=text) for row, text in zip(rows, plain, strict=True)]
        visual.append(replace(page, lines=rows))
    return ["\n".join(row.text for row in page.lines) for page in visual], replace(source, pages=visual)


def row_words(context):
    if not context.is_native_text or not context.source_extraction:
        return {}
    result = {}
    for page in context.source_extraction.pages:
        words = {w.id: w for w in page.words}
        for line in page.lines:
            result[page.page_number, line.line_index] = tuple(words[key] for key in line.word_ids)
    return result


@dataclass(frozen=True)
class Fields:
    memo: str
    document: str
    kind: str
    value: str
    balance: str

    def signed_value(self, page):
        if self.kind:
            return directional_value(self.value, direction_for_type(self.kind, page), page)
        if printed_sign(self.value):
            return checked_value(self.value, page)
        raise ambiguous(page)


_ROLES = {"DATA": "date", "DIA": "date", "DESCRICAO": "memo", "HISTORICO": "memo",
          "DOCUMENTO": "document", "TIPO": "kind", "VALOR": "value", "SALDO": "balance"}
_COMPACT_TYPE = re.compile(r"\s+(CR[EÉ]DITO|D[EÉ]BITO|C|D)$", re.I)
_DOCUMENT = re.compile(r"\s+(\d+)$")


def business_section(label, future, page):
    title = re.sub(r"\s*\(\d+\)$", "", label).rstrip(":")
    if re.fullmatch(r"(?:MOVIMENTACOES|TRANSACOES) (?:FUTURAS|PENDENTES)", title):
        return True
    if re.fullmatch(r"(?:LANCAMENTOS|MOVIMENTACOES|TRANSACOES) (?:DO DIA|(?:EFETUAD|CONFIRMAD|CONTABILIZAD)[OA]S)", title):
        return False
    if future:
        section_state(title, future, page)  # Reject an uncertain return to posted transactions.
    return pending_section(title)


def compact_has_type(text):
    tokens = find_amount_tokens(text)
    return any(_COMPACT_TYPE.search(text[:token.start].rstrip()) for token in tokens[-2:])


@dataclass(frozen=True)
class Grid:
    roles: tuple[str, ...]
    starts: tuple[float, ...]

    @classmethod
    def header(cls, label: str, words: tuple[ExtractedWord, ...], page: int):
        keys = [k for k in label.split() if k not in {"(R$)", "R$"}]
        if not keys or keys[0] not in {"DATA", "DIA"} or not {"VALOR", "SALDO", "TIPO"}.intersection(keys):
            return None
        roles = tuple(_ROLES.get(key) for key in keys)
        if (None in roles or len(set(roles)) != len(roles) or not {"memo", "value"} <= set(roles)):
            raise ambiguous(page)
        anchors = [w for w in words if upper(w.text) in _ROLES]
        starts = ()
        if anchors:
            if [upper(w.text) for w in anchors] != keys:
                raise ambiguous(page)
            # Compact prose headers give an order, not fixed column positions.
            if any(b.bbox["left"] - a.bbox["left"] - a.bbox["width"] > a.bbox["height"]
                   for a, b in zip(words, words[1:])):
                starts = tuple(w.bbox["left"] for w in anchors)
        return cls(roles, starts)

    def cells_for_row(self, words, page):
        cells = dict.fromkeys(self.roles, "")
        for word in words:
            left = word.bbox["left"]
            right = left + word.bbox["width"]
            index = sum(start <= left + .002 for start in self.starts) - 1
            # A right-aligned amount may straddle the left edge of its title.
            # Never move narrative words, codes or type labels across a boundary.
            if (0 <= index < len(self.starts) - 1 and self.roles[index + 1] in {"value", "balance"}
                    and is_amount_like(word.text) and left < self.starts[index + 1] < right
                    and abs(left - self.starts[index + 1]) < (self.starts[index + 1] - self.starts[index]) / 2):
                index += 1
            if index < 0 or (index + 1 < len(self.starts) and right > self.starts[index + 1] + .002):
                raise ambiguous(page)
            role = self.roles[index]
            cells[role] = (cells[role] + " " + word.text).strip()
        return cells

    def positioned(self, words, page, head):
        cells = self.cells_for_row(words, page)
        if head:
            for role, value in head.items():
                if value and cells[role] and role != "memo":
                    raise ambiguous(page)
                cells[role] = (value + " " + cells[role]).strip()
        return cells["date"], Fields(cells["memo"], cells.get("document", ""), cells.get("kind", ""),
                                     cells["value"], cells.get("balance", ""))

    def compact(self, text, page):
        """In a single stream only the declared suffix and its separators survive."""
        tokens = find_amount_tokens(text)
        if not tokens or text[tokens[-1].end:].strip():
            raise ambiguous(page)
        amounts = [r for r in self.roles if r in {"value", "balance"}]
        prefix = [r for r in ("date", "memo", "document", "kind") if r in self.roles]
        if tuple(prefix + amounts) != self.roles:
            raise ambiguous(page)
        if len(tokens) == 1:
            if amounts[0] != "value" or text[:tokens[0].start].endswith("  "):
                raise ambiguous(page)
            amounts = ["value"]
        tail = tokens[-len(amounts):]
        if len(tail) == 2 and text[tail[0].end:tail[1].start].strip():
            raise ambiguous(page)
        values = dict(zip(amounts, (token.value for token in tail), strict=True))
        raw = text[:tail[0].start]
        memo = raw.rstrip()
        gap = len(raw) - len(memo)
        kind = document = ""
        if "kind" in self.roles and gap == 1:
            match = _COMPACT_TYPE.search(memo)
            if not match:
                raise ambiguous(page)
            kind = match[1]
            gap = match.start(1) - match.start()
            memo = memo[:match.start()]
        elif "kind" in self.roles:
            gap -= 1
        if "document" in self.roles and gap == 1:
            number = _DOCUMENT.search(memo)
            if not number:
                raise ambiguous(page)
            document = number[1]
            memo = memo[:number.start()]
        return Fields(" ".join(memo.split()), document, kind, values["value"], values.get("balance", ""))
