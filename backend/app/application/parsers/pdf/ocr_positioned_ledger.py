"""A running balance is evidence about a posting, never a source of postings."""

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.ocr_column_geometry import HEADINGS, Grid, inside, label, require
from app.application.parsers.pdf.statement_blocks import document_period
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money
from app.application.pdf_document_segmentation import _statement_identity
from app.application.source_regions import evidence_regions

LAYOUT = "ocr_positioned_credit_debit_v1"
EXCLUSION = "undated_grid_excluded"
POSITION = re.compile(r"^(?:SALDOS? (?:DE )?INVEST|POSICAO (?:DE |DOS )?INVEST|POSICAO PATRIMONIAL)")
NOTICE = re.compile(r"^(?:PAGINA |FOLHA |IMPRESS[OA] EM |EMISSAO[: ])")
CONTROL = re.compile(r"^(?:SALDO|SUBTOTAL|TOTAL|LIMITE|POSICAO|LANCAMENTOS FUTUROS|AGENDAMENTOS)(?:\b|$)")


def amount(text):
    require(re.fullmatch(rf"-?{NUMBER}", text))
    return money(text)


def check_tail(cells, height):
    positions = False
    dated, labels, balances = [], [], []
    for cell in cells:
        text = upper(cell.line.text)
        if POSITION.match(text):
            positions = True
            if cell.column == 1:
                labels.append(cell.y)
        elif NOTICE.match(text):
            continue
        elif positions and re.search(rf"{DATE} (?:AS )?\d{{1,2}}[H:]\d{{2}}", text) and not re.search(NUMBER, text):
            continue
        elif re.search(r"\d[.,/]\d", text):
            # Only a dated position and its balance may follow this heading.
            require(positions and (cell.column == 0 and re.fullmatch(DATE, text)
                                   or cell.column == 5 and re.fullmatch(rf"-?{NUMBER}", text)))
            (dated if cell.column == 0 else balances).append(cell.y)
        else:
            require(text not in HEADINGS[1:5] and not text.isdigit())
    require(len(dated) == len(labels) == len(balances))
    for points in zip(dated, labels, balances):
        require(max(points) - min(points) < .6 * height)


def has_positioned_headings(lines):
    labels = {label(line) for line in lines}
    return len(labels.intersection(HEADINGS)) >= 5 and bool(labels.intersection(HEADINGS[1:3]))


def check_segmented_grid(extraction, segmentation):
    """A fiscal appendix may share its page with part of the cash grid."""
    if not segmentation.parts or not any(has_positioned_headings(p.lines) for p in extraction.pages):
        return
    for page in extraction.pages:
        if not segmentation.page_texts[page.page_number - 1]:
            numbers = [line for line in page.lines for _ in re.finditer(NUMBER, line.text)]
            require(not has_positioned_headings(page.lines) and len(numbers) < 2
                    and not any(re.search(DATE, line.text) for line in numbers))


@dataclass
class Ledger:
    pages: set[int] = field(default_factory=set)
    occurrences: list[dict] = field(default_factory=list)
    recent: bool = False
    rows: list = field(default_factory=list)
    opening: Decimal | None = None
    opening_day: str | None = None
    date: str | None = None
    previous: Decimal | None = None
    credits: Decimal = Decimal(0)
    debits: Decimal = Decimal(0)
    failed: bool = False
    closed: bool = False
    undated: bool = False
    checks: int = 0

    def add(self, page, group):
        self.pages.add(page)
        date, memo, ref, credit, debit, balance = (" ".join(line.text for line in col) for col in group)
        position = amount(balance)
        require(not self.closed)
        if upper(date or memo) == "TOTAL":
            require(not ref and not (date and memo) and (self.rows or self.undated))
            require((credit or not self.credits) and (debit or not self.debits))
            printed = amount(credit or "0,00"), -abs(amount(debit or "0,00")), position
            self.failed |= printed != (self.credits, self.debits, self.previous)
            self.closed = True
            return
        require(not date or re.fullmatch(DATE, date))
        if upper(memo) in ("SALDO ANTERIOR", "SALDO INICIAL"):
            require(not self.rows and self.opening is None and not (ref or credit or debit))
            self.opening = self.previous = position
            self.opening_day = day(date) if date else None
            return
        require(bool(credit) != bool(debit) and memo and not CONTROL.match(upper(memo)))
        require(not ref or re.fullmatch(r"\d+", ref))
        value = amount(credit) if credit else -abs(amount(debit))
        require(value != 0 and (not credit or value > 0))
        if date:
            posted = day(date)
            require(not self.date or posted >= self.date)
            require(not self.opening_day or posted >= self.opening_day)
            self.date = posted
        if self.previous is not None:
            self.checks += 1
            self.failed |= self.previous + value != position
        self.previous = position
        self.credits += max(value, 0)
        self.debits += min(value, 0)
        anchor = (group[3] or group[4])[0]
        if self.undated or not self.date:
            self.occurrences.append({"page": page, "line": anchor.line_index, "date": self.date})
        if not self.date:
            self.undated = True
            return
        source = [line for col in group for line in col]
        row = _row(page, anchor.line_index, self.date, memo, value, position, ref or None)
        self.rows.append(replace(row, source_regions=evidence_regions(page, source),
                                 source_line_refs=tuple(dict.fromkeys((page, line.line_index) for line in source))))

    def statement(self):
        require(self.rows and not self.undated)
        return VerifiedStatement(self.rows, LAYOUT, self.opening, self.previous, printed_balance_checks=self.checks,
                                 validation_failed=self.failed, balances_are_printed=True, closing_date=self.date)


def parse_positioned_ledger(extraction):
    # Existing specialized readers have priority. Reserve this column family
    # even when a monetary heading is missing, before the serial fallback.
    if not any(has_positioned_headings(page.lines) for page in extraction.pages):
        return None
    books = []
    visual = []
    accounts, branches = set(), set()
    brl = True
    period = None
    grid = None
    for page in extraction.pages:
        require(page.lines and all(inside(line) for line in page.lines))
        header = any(label(line) == "DCTO." for line in page.lines)
        if header:
            grid = Grid.locate(page.lines)
            brl &= all(upper(line.text).endswith("(R$)") for line in page.lines if label(line) in HEADINGS[3:])
        else:
            require(grid and books and not books[-1].closed)
        cells = grid.cells(page)
        visual.append("\n".join(c.line.text for c in cells))
        if header:
            above = [c for c in cells if c.y < grid.top - .55 * grid.height]
            preamble = "\n".join(c.line.text for c in above)
            for entry in [preamble, *preamble.splitlines()]:
                entry = re.sub(r"(?i)\bn(?:[º°o]|[úu]mero)\.?\s*(?=\d)", "", entry)
                if identity := _statement_identity(entry):
                    branch, account, _ = identity.split("|")
                    accounts.add(account)
                    if branch:
                        branches.add(branch)
                elif re.search(r"\b(?:CC|C/C|CONTA(?: CORRENTE)?)[:. ]+\S*\d", upper(entry)):
                    fail("Não foi possível confirmar a conta dos lançamentos. Confira a identificação em cada página.")
            require(len(accounts) <= 1 and len(branches) <= 1)
            title = upper(preamble)
            require(not re.search(r"\b(?:FUTUROS?|AGENDAMENTOS?|AGENDADOS?|POSICAO PATRIMONIAL|SALDOS? (?:DE )?INVEST)", title))
            if declared := document_period(preamble):
                period = declared
            elif bounds := re.search(rf"(?:PERIODO(?: DE)?|ENTRE)[: ]+({DATE}) (?:A|ATE|E) ({DATE})", title):
                period = tuple(map(day, bounds.groups()))
                require(period[0] <= period[1])
            elif books and "PERIODO" in title:
                require(not re.search(r"\d", title.partition("PERIODO")[2]))
            # Reject a continuation above a repeated heading. The summary
            # panel may print totals but cannot contain dated posting lines.
            require(not any(re.fullmatch(DATE, c.line.text) for c in above))
            if any(re.search(NUMBER, c.line.text) for c in above):
                require(not books and any(label(c.line).startswith("TOTAL DISPONIVEL") for c in above))
        body = [c for c in cells if (not header or c.y > grid.top + .65 * grid.height)
                and not NOTICE.match(upper(c.line.text))]
        totals = [c for c in body if c.column < 2 and label(c.line) == "TOTAL"]
        require(len(totals) <= 1)
        if totals:
            end = totals[0].y + .6 * grid.height
            check_tail([c for c in body if c.y > end], grid.height)
            body = [c for c in body if c.y <= end]
        for group in grid.rows(body):
            if not books or books[-1].closed or (
                    books[-1].rows and any(label(line) in ("SALDO ANTERIOR", "SALDO INICIAL") for line in group[1])):
                books.append(Ledger(recent=header and any(label(c.line) == "ULTIMOS LANCAMENTOS" for c in above)))
            books[-1].add(page.page_number, group)
            if period and books[-1].date:
                require(period[0] <= books[-1].date <= period[1])

    text = "\n".join(visual)
    currency = "BRL" if brl else None
    if any(book.undated for book in books):
        # Do not carry a date across an opening, or cherry-pick the dated
        # remainder. Only a separately closed and verified ledger can survive.
        if not (len(books) == 2 and not books[0].undated and books[1].undated
                and all(b.closed and b.opening is not None and not b.failed for b in books)):
            fail("Falta a data de um lançamento. Confira o início de cada tabela no extrato.")
        statement = books[0].statement()
        first = statement.rows[0]
        statement.rows[0] = replace(first, warnings=[*first.warnings, EXCLUSION])
        included = tuple(page_text if page.page_number in books[0].pages else ""
                         for page, page_text in zip(extraction.pages, visual, strict=True))
        extra = books[1]
        parts = [
            {"id": "statement-1", "document_type": "bank_statement", "pages": sorted(books[0].pages),
             "included_in_statement": True, "requires_review": True},
            {"id": "additional-1", "document_type": "additional_entries", "pages": sorted(extra.pages),
             "included_in_statement": False, "requires_review": True, "reason": EXCLUSION,
             "occurrences": extra.occurrences, **({"role": "recent"} if extra.recent else {})},
        ]
        return replace(statement, partial=True, visual_text="\n".join(included), posting_currency=currency,
                       document_parts=parts, candidate_rows=sum(book.checks for book in books),
                       visual_pages=included, excluded_grid_pages=tuple(sorted(books[1].pages)))
    statements = [replace(b.statement(), posting_currency=currency) for b in books]
    if len(statements) == 1:
        return replace(statements[0], visual_text=text, visual_pages=tuple(visual))
    return VerifiedStatement([], LAYOUT, None, None, blocks=[(s, None) for s in statements],
                             visual_text=text, visual_pages=tuple(visual))
