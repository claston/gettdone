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
    single_sign,
)


def corroborate(native, alternative):
    """A different reader cannot change the owner or direction of a posting."""
    def ledger(result):
        return [(r.source_page, r.date, r.amount, upper(r.description), r.external_reference_id, r.running_balance)
                for r in result.canonical_transactions or ()]

    if ledger(native) != ledger(alternative):
        raise ambiguous(1)


def visual_pages(source, pages):
    """Bind visual row numbers to the same physical children in either reading mode."""
    from app.application.parsers.pdf.monetary_geometry import check_table_geometry, physical_rows

    visual = []
    for page in source.pages:
        if page.tables:
            check_table_geometry(page)
        bands = physical_rows(page, two_dates=False)
        if bands is None:
            bands = [[line] for line in page.lines]
        rows = []
        words = list(page.words)
        for index, band in enumerate(bands, 1):
            keys = []
            for part in band:
                if part.word_ids:
                    keys.extend(part.word_ids)
                elif part.bbox:
                    # A positioned LINE can be a complete cell even without
                    # children. Do not split its contents into guessed boxes.
                    key = "cell:" + part.id
                    words.append(ExtractedWord(key, page.page_number, len(words)+1, part.text, bbox=part.bbox))
                    keys.append(key)
            rows.append(replace(band[0], line_index=index, bbox=None, text=" ".join(part.text for part in band),
                                word_ids=tuple(keys)))
        # A visual reconstruction may normalize spaces for optional cells. Only
        # copy the original separators if every word and line agrees.
        plain = pages[page.page_number - 1].splitlines()
        if [r.text.split() for r in rows] == [line.split() for line in plain]:
            rows = [replace(row, text=text) for row, text in zip(rows, plain, strict=True)]
        visual.append(replace(page, lines=rows, words=words))
    return ["\n".join(row.text for row in page.lines) for page in visual], replace(source, pages=visual)


def row_words(context):
    if not context.source_extraction:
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
    status: str | None = None

    def signed_value(self, page):
        if not single_sign(self.value):
            raise ambiguous(page)
        if self.kind:
            return directional_value(self.value, direction_for_type(self.kind, page), page)
        if printed_sign(self.value):
            return checked_value(self.value, page)
        raise ambiguous(page)


_ROLES = {"DATA": "date", "DIA": "date", "DESCRICAO": "memo", "HISTORICO": "memo",
          "DOC": "document", "DOC.": "document", "DCTO.": "document", "DOCUMENTO": "document",
          "COMPLEMENTO": "note", "OBSERVACAO": "note", "LANCAMENTO": "memo", "MOVIMENTO": "value",
          "TIPO": "kind", "VALOR": "value", "SALDO": "balance", "STATUS": "status", "SITUACAO": "status"}
_COMPACT_TYPE = re.compile(r"\s+(CR[EÉ]DITO|D[EÉ]BITO|C|D)$", re.I)
_DOCUMENT = re.compile(r"\s+(\d+)$")


def business_section(label, future, page):
    title = re.sub(r"\s*\(\d+\)$", "", label.rstrip(":")).rstrip(":")
    title = re.sub(r" A PARTIR DE \d{2}/\d{2}/\d{4}$", "", title)
    if re.fullmatch(r"(?:MOVIMENTACOES|TRANSACOES|OPERACOES) (?:FUTURAS|PENDENTES|AGENDADAS)|LANCAMENTOS AGENDADOS", title):
        return True
    if re.fullmatch(r"(?:LANCAMENTOS|MOVIMENTACOES|TRANSACOES) (?:DO DIA|(?:EFETUAD|CONFIRMAD|CONTABILIZAD)[OA]S)", title):
        return False
    if future:
        if title in {"LANCAMENTOS", "MOVIMENTACOES", "TRANSACOES"} or title.startswith("MOVIMENTACAO "):
            raise ambiguous(page)
        section_state(title, future, page)  # Reject an uncertain return to posted transactions.
    return pending_section(title)


def separated(words):
    return any(b.bbox["left"] - a.bbox["left"] - a.bbox["width"] > 1.5 * a.bbox["height"]
               for a, b in zip(words, words[1:]) if a.bbox and b.bbox)


@dataclass(frozen=True)
class Grid:
    roles: tuple[str, ...]
    starts: tuple[float, ...]
    separator: str = ""

    @classmethod
    def header(cls, text: str, words: tuple[ExtractedWord, ...], page: int):
        label = upper(text)
        keys = [k for k in label.split() if k not in {"(R$)", "R$"}]
        if not keys or keys[0] not in {"DATA", "DIA"} or not {"VALOR", "MOVIMENTO", "SALDO", "TIPO"}.intersection(keys):
            return None
        roles = tuple(_ROLES.get(key) for key in keys)
        if (None in roles or len(set(roles)) != len(roles) or not {"memo", "value"} <= set(roles)):
            raise ambiguous(page)
        anchors = [w for w in words if upper(w.text).removesuffix(" (R$)") in _ROLES]
        starts = ()
        gaps = re.findall(r"\s{2,}", text.strip())
        if len(gaps) == len(keys)-1 and len(set(gaps)) == 1:
            return cls(roles, (), gaps[0])
        if anchors:
            if not all(w.bbox for w in words):
                raise ambiguous(page)
            if [upper(w.text).removesuffix(" (R$)") for w in anchors] != keys:
                raise ambiguous(page)
            # Compact prose headers give an order, not fixed column positions.
            if separated(words):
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
            if (index + 1 < len(self.starts) and role != "memo" and role != "note"
                    and left > (self.starts[index] + self.starts[index+1]) / 2
                    and not cells[role]):
                # A lone fragment near the next anchor is not proof that
                # the preceding (possibly optional) cell was populated.
                raise ambiguous(page)
            cells[role] = (cells[role] + " " + word.text).strip()
        return cells

    def positioned(self, cells, page, head):
        if head:
            for role, value in head.items():
                if value and cells[role] and role != "memo":
                    raise ambiguous(page)
                cells[role] = (value + " " + cells[role]).strip()
        memo = (cells["memo"] + " " + cells.get("note", "")).strip()
        value = re.sub(r"(?<=,)\s+(?=\d{2}$)", "", cells["value"])
        # Only a bound BRL amount cell may shed redundant fractional zeros.
        # Never widen the token scanner used for prose, dates or references.
        if "kind" in self.roles and re.fullmatch(r"(?:[+−-]?\s*(?:R\$\s*)?|R\$\s*[+−-]?\s*)"
                                                r"(?:\d+|\d{1,3}(?:\.\d{3})+),\d{2}0+", value):
            value = value[:value.index(",") + 3]
        return cells["date"], Fields(memo, cells.get("document", ""), cells.get("kind", "").replace(" ", ""),
                                     value, cells.get("balance", ""), cells.get("status"))

    def compact(self, text, page, words):
        """In a single stream only the declared suffix and its separators survive."""
        if self.separator:
            parts = text.split(self.separator)
            if len(parts) == len(self.roles)-2 and self.roles[-1] == "balance":
                parts.append("")
            if len(parts) != len(self.roles)-1:
                raise ambiguous(page)
            return self.positioned(dict(zip(self.roles, ["", *parts], strict=True)), page, None)[1]
        if separated(words):
            raise ambiguous(page)
        tokens = find_amount_tokens(text)
        if not tokens or text[tokens[-1].end:].strip():
            raise ambiguous(page)
        if len(tokens) > 1 and re.search(r"\b\d{2}/\d{2}/\d{4}\b", text[tokens[0].end:tokens[-1].start]):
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
