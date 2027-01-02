"""Documentary observations for offline diagnosis. Never a source of postings."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from statistics import median
from typing import TYPE_CHECKING

from app.application.document_extraction_models import RawDocumentExtraction
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.posting_authority import section_effect, unsettled_posting

if TYPE_CHECKING:
    from app.application.movement_conservation import Candidate

_MONEY = re.compile(
    r"(?<![\w.,])(?:(?P<open>\()\s*)?(?:(?P<before>[+−-])\s*)?"
    r"(?:(?P<currency>R\$|BRL|USD|EUR)\s*)?(?:(?P<inner>\()\s*)?(?:(?P<after>[+−-])\s*)?"
    r"(?P<number>(?:\d{1,3}(?:[ \u00a0]\d{3}){1,6}|[\d?][\d.?]{0,32}),[\d?]{1,8})"
    r"(?P<suffix>\s*[CD](?!\w)|[+−-](?!\w)|\s+[+−-](?!\s*\d|\w))?(?P<close>\))?"
    r"(?!\w|[.,]\d|\s*%)", re.I,
)
_VALID = re.compile(r"(?:\d{1,3}(?:\.\d{3}){1,8}|\d{1,27}),\d{2}")
_COLUMNS = re.compile(r"^DATA\b.*\b(?:HISTORICO|DESCRICAO|LANCAMENTO)\b.*\b(VALOR SALDO|SALDO VALOR)$")
_DATE = re.compile(r"(?<!\d)\d{1,2}/\d{1,2}(?:/\d{2,4})?(?!\d)")
_SCOPE = re.compile(r"^(?:CONTA|AGENCIA|COOPERATIVA|EXTRATO|PERIODO)\b")
_CURRENCY = re.compile(r"\b(?:BRL|USD|EUR)\b|R\$")
Box = tuple[float, float, float, float]
Key = tuple[str, int, int, int, int]


@dataclass(frozen=True, slots=True, repr=False)
class Evidence:
    provider: str
    page: int
    line: int
    span: tuple[int, int]
    text: str
    source_ids: tuple[str, ...]
    boxes: tuple[Box, ...]
    amount_boxes: tuple[Box, ...]
    scope: int
    section: str
    dates: tuple[str, ...]
    currency: tuple[str, ...]
    cents: int | None
    marks: tuple[str, ...]
    role: str
    ambiguous_mark: bool = False

    @property
    def key(self) -> Key:
        return self.provider, self.page, self.line, *self.span

    @property
    def raw(self):
        return self.text[slice(*self.span)]

    @property
    def directions(self):
        return frozenset(-1 if mark.upper() in ("-", "−", "D", "()") else 1 for mark in self.marks if mark not in ("(", ")"))

    @property
    def conflict(self):
        return (self.cents is None or self.ambiguous_mark or len(self.directions) > 1
                or len(self.currency) > 1 or any(m in ("(", ")") for m in self.marks))

    @property
    def direction(self):
        return next(iter(self.directions), None) if not self.conflict else None


def _bands(page):
    # Retain the supplied line order when a physical ordering cannot be verified.
    items = page.words or page.lines
    if not items or not all(w.bbox for w in items):
        for line in items:
            yield [line]
        return

    def middle(word):
        return word.bbox["top"] + word.bbox["height"] / 2

    tolerance = .44 * median(w.bbox["height"] for w in items)
    band = []
    for word in sorted(items, key=middle):
        if band and middle(word) - middle(band[0]) > tolerance:
            yield sorted(band, key=lambda w: w.bbox["left"])
            band = []
        band.append(word)
    yield sorted(band, key=lambda w: w.bbox["left"])


def _boxes(words):
    return tuple((w.bbox["left"], w.bbox["top"], w.bbox["width"], w.bbox["height"]) for w in words if w.bbox)


def _isolated_mark(matches, ordinal, words, index, band):
    """A detached prefix between two numbers needs independent column proximity."""
    match = matches[ordinal]
    if not ordinal or not match["before"] or match.start("number") == match.start()+1:
        return False
    if match.string[matches[ordinal-1].end():match.start()].strip() or match["currency"]:
        return False
    if not index or len(words) < 2 or not all(w.bbox for w in (band[index-1], *words[:2])):
        return True
    prior, sign, digits = (w.bbox for w in (band[index-1], *words[:2]))
    left_gap = sign["left"] - prior["left"] - prior["width"]
    right_gap = digits["left"] - sign["left"] - sign["width"]
    return right_gap >= left_gap or right_gap > sign["height"]


def _role(label, section):
    memo = re.sub(r"^(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?\s+)?(?:\d{3} )?", "", label)
    if re.match(r"^(?:SALDOS?|DISPONIVEL)\b", memo):
        return "balance"
    if re.match(r"^(?:TOTAIS|TOTAL|SUBTOTAL)\b", memo):
        return "total"
    if re.match(r"^(?:LIMITE|RESUMO|CONTROLE)\b", memo):
        return "control"
    if re.match(r"^(?:POSICAO|CARTEIRA|PATRIMONIO)\b", memo):
        return "position"
    if section == "scheduled" or unsettled_posting(memo):
        return "scheduled"
    if re.search(r"\b(?:APLICACAO|RESGATE) AUTOMATIC[OA]\b", memo):
        return "automatic"
    return section


def inventory(source: RawDocumentExtraction) -> tuple[Evidence, ...]:
    """One representation per run. Roles are lexical hypotheses, including 'posting'."""
    result = []
    scope, section, currency = 0, "unknown", ()
    columns = ()
    seen = set()
    for page in source.pages:
        if page.page_number in seen:
            raise ValueError("Repeated physical page")
        seen.add(page.page_number)
        for number, band in enumerate(_bands(page), 1):
            text = " ".join(w.text for w in band)
            label = upper(text)
            if _SCOPE.match(label):
                scope, section, currency = scope + 1, "unknown", ()
                columns = ()
            effect = section_effect(label)
            if effect is not None:
                section = "posting" if effect else "scheduled"
            elif label in {"RESUMO", "RESUMO DA CONTA", "INVESTIMENTOS", "POSICAO", "TOTAIS"}:
                section = "position" if label in {"INVESTIMENTOS", "POSICAO"} else "control"
            elif label == "INFORMACOES COMPLEMENTARES":
                section, columns = "unknown", ()
            if label.startswith("DATA "):
                header = _COLUMNS.fullmatch(label.replace("(R$)", "").replace("  ", " ").strip())
                columns = tuple(header[1].split()) if header else ()
            if re.match(r"^(?:MOEDA|CONTA|EXTRATO|PERIODO)\b", label):
                currency = tuple(sorted({"BRL" if v == "R$" else v for v in _CURRENCY.findall(label)}))
            matches = list(_MONEY.finditer(text))
            if not matches:
                continue
            dates = tuple(_DATE.findall(text))
            role = _role(label, section)
            offsets, cursor = [], 0
            for word in band:
                offsets.append((cursor, cursor + len(word.text), word))
                cursor += len(word.text) + 1
            index = 0
            for ordinal, match in enumerate(matches):
                start = match.start()
                while offsets[index][1] <= start:
                    index += 1
                words, digits = [], []
                j = index
                while j < len(offsets) and offsets[j][0] < match.end():
                    left, right, word = offsets[j]
                    words.append(word)
                    if left < match.end("number") and right > match.start("number"):
                        digits.append(word)
                    j += 1
                marks = tuple(v.strip() for v in match.group("before", "after", "suffix") if v)
                if match["open"] or match["inner"] or match["close"]:
                    marks += ((match["open"] or match["inner"] or "") + (match["close"] or ""),)
                unit = upper(match["currency"] or "")
                units = (("BRL" if unit == "R$" else unit),) if unit else currency
                raw = match["number"]
                cents = int(raw.replace(".", "").replace(",", "")) if _VALID.fullmatch(raw) else None
                current = role
                if role in {"posting", "unknown", "automatic"}:
                    if columns and len(matches) == 2 and dates:
                        current = "balance" if columns[ordinal] == "SALDO" else role
                    elif len(matches) > 2 or ordinal:
                        current = "unknown"
                result.append(Evidence(
                    source.provider, page.page_number, number, (start, match.end()), text, tuple(w.id for w in words),
                    _boxes(words), _boxes(digits), scope, section, dates, units,
                    cents, marks, current, _isolated_mark(matches, ordinal, words, index, band),
                ))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class Match:
    key: Key
    links: tuple[tuple[int, str], ...]
    status: str


def match_regions(items: tuple[Evidence, ...], rows: tuple[Candidate, ...]) -> tuple[Match, ...]:
    """Keep the bipartite graph. Neither equal values nor a greedy choice prove identity."""
    index = defaultdict(list)
    for row in rows:
        if row is None:
            continue
        for role, value in (("movement", row.amount), ("position", row.position)):
            if value is not None:
                cents = Decimal(str(value)) * 100
                for region in row.regions:
                    index[region.page, abs(cents)].append(((row.sequence, role), cents, region))
    found, counts = [], Counter()
    budget = 250_000
    for item in items:
        links = {}
        options = index[item.page, item.cents]
        budget -= len(options) * max(1, len(item.amount_boxes))
        if budget < 0:
            raise ValueError("Region matching budget exhausted")
        for key, cents, region in options:
            if any(region.left - .001 <= x + w / 2 <= region.left + region.width + .001
                   and region.top - .001 <= y + h / 2 <= region.top + region.height + .001
                   for x, y, w, h in item.amount_boxes):
                links[key] = cents
        counts.update(links.keys())
        found.append(links)
    matches = []
    for item, links in zip(items, found, strict=True):
        if item.conflict or (item.direction and any(item.direction * n < 0 for n in links.values())):
            status = "conflict"
        elif not links:
            status = "unlinked"
        elif len(links) > 1 or any(counts[k] > 1 for k in links):
            status = "ambiguous"
        else:
            status = next(iter(links))[1]
        matches.append(Match(item.key, tuple(sorted(links)), status))
    return tuple(matches)
