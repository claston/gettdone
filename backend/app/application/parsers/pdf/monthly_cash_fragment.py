"""A consecutive middle section with no printed column headings or statement bounds."""
import re
from bisect import bisect_right
from contextlib import closing
from ctypes import byref, c_uint
from dataclasses import dataclass, replace
from itertools import pairwise
from statistics import median

from app.application.normalization.money import money_float
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.bradesco_monthly import _UNSETTLED
from app.application.parsers.pdf.cash_section import unsettled_heading
from app.application.parsers.pdf.native_unicred_grid import _PDFIUM_LOCK
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.source_regions import SourceRegion

_TITLE = re.compile(r"EXTRATO MENSAL\s*/\s*POR PERIODO")
_FOLIO = re.compile(r"FOLHA\s+(\d+)\s*/\s*(\d+)")
_AMOUNT = re.compile(rf"-?{NUMBER}")
_TRANSITION = re.compile(r"^(?:SALDO|TOTAL|RESUMO|CONTA|AGENCIA|AG|CC|C/C|EXTRATO)\b")
_LAYOUT = "monthly_cash_fragment_native_v1"


def _require(ok):
    if not ok:
        fail("Não foi possível conferir as datas, os valores e os saldos das folhas disponíveis. "
             "Confira se há lançamentos cortados ou páginas faltando no extrato.")


@dataclass(frozen=True)
class _Cell:
    text: str
    region: SourceRegion
    index: int

    @property
    def y(self):
        return self.region.top + self.region.height / 2

    @property
    def right(self):
        return self.region.left + self.region.width


def _sheet(page, tp, number, api):
    """Consume visible text objects once. A drawing inside the ledger needs a separate reading."""
    _require(not page.get_rotation() and not api.FPDFPage_GetAnnotCount(page))
    w, h = page.get_size()
    cells = []
    graphics = []
    for obj in page.get_objects(max_depth=12, textpage=tp):
        bounds = obj.get_bounds()
        parent = obj.container
        while parent is not None:
            bounds = parent.get_matrix().on_rect(*bounds)
            parent = parent.container
        x, y, r, top = bounds
        if obj.type == api.FPDF_PAGEOBJ_FORM:
            _require(obj.level < 11)
        if obj.type != api.FPDF_PAGEOBJ_TEXT:
            graphics.append(1 - y / h)
            continue
        text = obj.extract().strip()
        if not text:
            continue
        _require(0 <= x < r <= w and 0 <= y < top <= h)
        _require(api.FPDFTextObj_GetTextRenderMode(obj) == 0
                 and api.FPDFClipPath_CountPaths(api.FPDFPageObj_GetClipPath(obj)) <= 0)
        rgba = [c_uint() for _ in range(4)]
        _require(api.FPDFPageObj_GetFillColor(obj, *map(byref, rgba)))
        _require(rgba[-1].value == 255 and min(v.value for v in rgba[:3]) < 240)
        cells.append((text, SourceRegion(number, x/w, 1-top/h, (r-x)/w, (top-y)/h)))
    cells.sort(key=lambda item: (item[1].top, item[1].left))
    lines = [_Cell(t, box, i) for i, (t, box) in enumerate(cells, 1)]
    _require(len(lines) > 5)
    title, owner, user, issued, leaf = [upper(line.text) for line in lines[:5]]
    folio = _FOLIO.fullmatch(leaf)
    # Compare the printed party label literally across leaves. It is not
    # evidence for a destination account or a validated tax identifier.
    _require(_TITLE.fullmatch(title) and re.fullmatch(r".+ \| CNPJ:\s*\d{2,3}\.\d{3}\.\d{3}/\d{4}-\d{2}", owner)
             and re.fullmatch(r"NOME DO USUARIO:\s*.+", user)
             and re.fullmatch(rf"DATA DA OPERACAO:\s*{DATE} - \d{{2}}H\d{{2}}", issued) and folio)
    _require(all(bottom < lines[5].region.top for bottom in graphics))
    return (owner, user, issued), tuple(map(int, folio.groups())), lines


def _rows(lines, carry):
    # The two money columns on each row, plus a numeric reference, fix the
    # vertical axis independently of any day/month written in a narrative.
    values = [c for c in lines if .53 <= c.region.left and c.right < .815]
    _require(values and all(_AMOUNT.fullmatch(c.text) for c in values))
    unit = median(c.region.height for c in values)
    _require(all(b.y - a.y > 1.35 * unit for a, b in pairwise(values)))
    limits = [(a.y + b.y) / 2 for a, b in pairwise(values)]
    groups = [[] for _ in values]
    for cell in lines:
        groups[bisect_right(limits, cell.y)].append(cell)
    for index, (value, cells) in enumerate(zip(values, groups, strict=True)):
        dates, history, references, balances = [], [], [], []
        for c in cells:
            if c is value:
                continue
            if c.right <= .155:
                _require(re.fullmatch(DATE, c.text))
                dates.append(c)
            elif .155 <= c.region.left and c.right <= .41:
                label = upper(c.text)
                _require(not _TRANSITION.match(label) and not unsettled_heading(label) and not _UNSETTLED.search(label)
                         and not re.search(r"\bA REALIZAR\b", label) and not re.search(NUMBER, c.text))
                history.append(c)
            elif .41 <= c.region.left and c.right <= .53:
                _require(c.text.isdecimal())
                references.append(c)
            else:
                _require(c.region.left >= .815 and _AMOUNT.fullmatch(c.text))
                balances.append(c)
        _require(len(dates) <= 1 and len(balances) == len(references) == 1 and history)
        _require(all(abs(c.y - value.y) < .55 * unit for c in dates + references + balances))
        _require(all(b.y - a.y > .65 * unit for a, b in pairwise(history)))
        _require((.55 < value.right < .68 and not value.text.startswith("-"))
                 or (.70 < value.right < .81 and value.text.startswith("-")))
        prefix, carry = carry, None
        if index == len(groups) - 1 and history[-1].y - value.y > 1.6 * unit:
            carry = history.pop()
            _require(history and carry.y - history[-1].y <= 5 * unit)
            _require(history and re.match(r"^(?:TRANSFERENCIA|PAGAMENTO|PIX|PAGTO)\b", upper(carry.text)))
        _require(all(abs(c.y - value.y) <= 1.6 * unit for c in history))
        if prefix:
            _require(not index and len(history) == 1 and re.match(r"^(?:REM|DES|DEST|FAV):", upper(history[0].text)))
            history.insert(0, prefix)
        yield dates, history, references[0], value, balances[0], carry


def parse_middle_leaves(raw, pages):
    if len(pages) < 2:
        return None
    header = upper(pages[0])
    folio = _FOLIO.search(header)
    if not (_TITLE.search(header) and folio and int(folio[1]) > 1 and "NOME DO USUARIO:" in header
            and "SALDO ANTERIOR" not in header):
        return None
    import pypdfium2 as pdfium

    initial, total = map(int, folio.groups())
    _require(initial + len(pages) - 1 < total)
    rows, texts, ends = [], [], {}
    undated = []
    previous = current = identity = carry = None
    with _PDFIUM_LOCK, pdfium.PdfDocument(raw) as document:
        _require(len(document) == len(pages))
        for i in range(len(document)):
            with closing(document[i]) as page, closing(page.get_textpage()) as tp:
                scope, number, cells = _sheet(page, tp, i + 1, pdfium.raw)
            _require(number == (initial + i, total) and (identity is None or identity == scope))
            identity = scope
            issue_date = day(re.search(DATE, scope[2])[0])
            texts.append("\n".join(c.text for c in cells))
            for dates, history, ref, value, position, carry in _rows(cells[5:], carry):
                if dates:
                    observed = day(dates[0].text)
                    _require(observed <= issue_date and (current is None or current <= observed))
                    current = observed
                amount, balance = money(value.text), money(position.text)
                for key, edge in (("debit" if amount < 0 else "credit", value.right), ("position", position.right)):
                    _require(abs(ends.setdefault(key, edge) - edge) < .009)
                _require(previous is None or previous + amount == balance)
                previous = balance
                if current is None:
                    # Only an initial continuation on the first available leaf.
                    # Validate its complete cells and every balance transition,
                    # including the one into the first dated row.
                    money_float(amount)
                    money_float(balance)
                    undated.append({"page": i + 1, "line": value.index, "date": None})
                    continue
                evidence = [*dates, *history, ref, value, position]
                row = _row(i + 1, value.index, current, " ".join(c.text for c in history),
                           money_float(amount), money_float(balance), ref.text)
                rows.append(replace(row, source_line_refs=tuple((c.region.page, c.index) for c in evidence),
                                    source_regions=tuple(c.region for c in evidence)))
            _require(current is not None)
    # Repeated identity and exact intervals prove a local sequence, not a
    # global opening, a closing, an issuer or an account to use for export.
    _require(len(ends) == 3 and len(rows) >= 3)
    parts = None
    if undated:
        reason = "undated_prefix_excluded"
        rows[0] = replace(rows[0], warnings=[*rows[0].warnings, reason])
        parts = [
            {"id": "statement-1", "document_type": "bank_statement", "pages": list(range(1, len(texts) + 1)),
             "included_in_statement": True, "requires_review": True},
            {"id": "additional-1", "document_type": "additional_entries", "pages": [1],
             "included_in_statement": False, "requires_review": True, "reason": reason, "occurrences": undated},
        ]
    count = len(rows) + len(undated)
    return VerifiedStatement(rows, _LAYOUT, None, None, partial=True, balance_bounds_unavailable=True,
                             printed_balance_checks=count-1, candidate_rows=count, visual_text="", document_parts=parts), tuple(texts)
