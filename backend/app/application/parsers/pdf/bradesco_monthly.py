"""Physical rows and scope evidence for the native monthly cash grid."""
import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field, replace
from datetime import date
from statistics import median

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.native_unicred_grid import _TextBox
from app.application.parsers.pdf.verified_statements import NUMBER, fail

_TITLE = {"ULTIMOS LANCAMENTOS": "recent", "LANCAMENTOS FUTUROS": "future", "AGENDAMENTOS": "scheduled"}
_AMOUNT = re.compile(rf"(?<![\d.,])[+-]?{NUMBER}-?(?![\d.,])")
_DATE = re.compile(r"(\d{2})([./-])(\d{2})(?:\2(\d{2}|\d{4}))?")
_CASH = re.compile(rf"([+-])?\s*({NUMBER})\s*([CD-])?", re.I)
_ACCOUNT = re.compile(r"\bAG(?:ENCIA)?\.?\s*:?\s*(\d{3,8}(?:-\d)?)\s*\|?\s*"
                      r"(?:C/?C|CONTA(?:[ -]CORRENTE)?)\s*:?\s*(\d{4,20}(?:[-.]\d)?)(?=\s|\||$)")
_TOTAL = re.compile(rf"TOTAL(?: DA MOVIMENTACAO)?(?:\s+[+-]?\s*{NUMBER}\s*[CD-]?){{3}}")
_HEADER = re.compile(r"^DATA\s+(?:LANCAMENTO|HISTORICO)\s+(?:DO?CTO|DOC(?:UMENTO)?)\.?\s+CREDITOS?\b.*\bDEBITOS?\b.*\bSALDO\b")
SIGNED_GRID = re.compile(r"(?:DATA|DIA) (?:HISTORICO|DESCRICAO) (?:DOCUMENTO|DOC\.?) "
                         r"VALOR(?: ?(?:\(R\$\)|R\$))? SALDO(?: ?(?:\(R\$\)|R\$))?")
_NOTICE = re.compile(r"OS DADOS ACIMA TEM COMO BASE \d{2}/\d{2}/\d{4} (?:AS )?\d{2}H\d{2} E ESTAO SUJEITOS A ALTERACOES\.?")
_GRID = re.compile(r"DATA (?:LANCAMENTO|HISTORICO) (?:DO?CTO|DOC(?:UMENTO)?)\.? CREDITOS? \((?:R\$|BRL)\) "
                   r"DEBITOS? \((?:R\$|BRL)\) SALDO \((?:R\$|BRL)\)")
_PAGINATION = re.compile(r"FOLHA \d+\s*/\s*\d+")
_UNSETTLED = re.compile(r"\b(?:AGENDAD[OA]S?|PENDENTES?|A CONFIRMAR|A EFETIVAR|A COMPENSAR|FUTUROS?|"
                        r"EM (?:PROCESSAMENTO|ANALISE)|PROVISIONAD[OA]S?|PREVIST[OA]S?|"
                        r"NAO (?:EFETIVAD|LIQUIDAD)[OA]S?)\b")
_ACCOUNT_LABEL = re.compile(r"\b(?:CONTA|CTA|C\s*[./]?\s*C)\b[^\d|]*\d")
_SCOPE_LABEL = re.compile(r"^(?:CONTA|CTA|AGENCIA|TITULAR|MOEDA|VALORES EM)\b|\b(?:USD|EUR)\b")
_QUERY = re.compile(r"(?:\bENTRE\s+|\bPERIODO\s*:?\s*(?:DE\s+)?|(?:^|\|)\s*DE\s+)(\d{2}/\d{2}/\d{4})"
                    r"\s+(?:E|A|ATE)\s+(\d{2}/\d{2}/\d{4})\b")
UNATTRIBUTED_GRID = "scoped_cash_columns_native_v1"


def _bradesco_header(header):
    from app.application.bank_identity import resolve_statement_issuer

    evidence = resolve_statement_issuer(header)
    return evidence and evidence.source == "header" and evidence.bank_name == "Bradesco"


def monthly_candidate(compact, first_page):
    """Request physical verification. A title cannot grant or withdraw scope."""
    grid = (("DCTO" in compact or "DOC" in compact) and "SALDOANTERIOR" in compact
            and ("LANCAMENTO" in compact or "HISTORICO" in compact))
    if not grid:
        return False
    legacy = "EXTRATOMENSAL/PORPERIODO" in compact and "EXTRATODE:" in compact
    # An identified query with a real credit/debit table can be verified
    # without a logo. The grid itself never establishes the issuer.
    headings = [upper(line) for line in first_page.splitlines()]
    opening = next((i for i, label in enumerate(headings) if "SALDO ANTERIOR" in label), len(headings))
    headings = headings[:opening]
    labelled_grid = any(_HEADER.match(s) for s in headings)
    if not labelled_grid and any(SIGNED_GRID.fullmatch(s) for s in headings):
        return False
    scoped = ("CREDITO" in compact and "DEBITO" in compact
              and ("EXTRATODE:" in compact or re.search(r"(?:ENTRE|PERIODO:?(?:DE)?|\|DE)\d{2}/\d{2}/", compact)
                   and (labelled_grid or "|CC:" in compact or "|CONTA:" in compact
                        or "BRADESCO" in compact and _bradesco_header(first_page))))
    return legacy or scoped


def printed_queries(lines):
    return set(_QUERY.findall(upper(" ".join(lines)))) | {p for line in lines for p in _QUERY.findall(upper(line))}


def monthly_layout(header, layout):
    # Preserve the established layout fingerprint. A generic query and
    # matching columns alone cannot introduce a new bank into the FITID.
    compact = upper(header).replace(" ", "")
    known = "EXTRATOMENSAL/PORPERIODO" in compact and "EXTRATODE:" in compact
    return layout if known or _bradesco_header(header) else UNATTRIBUTED_GRID


def ambiguous():
    fail("Não foi possível associar todos os lançamentos à conta, às datas e aos valores. "
         "Nenhum arquivo foi gerado. Confira esses dados no extrato.")


def posting_day(token, start=None, end=None):
    """Only an empty cell can inherit. A short date needs a unique civil day."""
    match = _DATE.fullmatch(token)
    if not match:
        ambiguous()
    day, _, month, year = match.groups()
    if year and len(year) == 4:
        try:
            return date(int(year), int(month), int(day))
        except ValueError:
            ambiguous()
    if not start or not end:
        ambiguous()
    choices = []
    for candidate in range(start.year, end.year + 1):
        if year and candidate % 100 != int(year):
            continue
        try:
            value = date(candidate, int(month), int(day))
        except ValueError:
            continue
        if start <= value <= end:
            choices.append(value)
            if len(choices) > 1:
                ambiguous()
    if not choices:
        ambiguous()
    return choices[0]


def monthly_header(text):
    """An undated continuation may start with a counterparty, never an issuer."""
    lines = []
    for line in text.splitlines():
        if _HEADER.match(upper(line)):
            return "\n".join(lines)
        if _AMOUNT.search(line) and not lines:
            return ""
        lines.append(line)
    return ""


def bind_monthly_owner(header, facts):
    """Check the published pair against the printed range and account summary."""
    normalized = upper(header)
    pairs = set(_ACCOUNT.findall(normalized))
    if len(pairs) > 1 or {"bank_branch", "account_number", "bank_code"}.intersection(facts.get("conflicts", ())):
        ambiguous()
    if not pairs:
        return
    branch, number = pairs.pop()
    observed_branch = facts.get("bank_branch")
    if observed_branch and observed_branch != branch:
        # A separate, labelled summary can pad the same numeric branch.
        # Its literal spelling is authoritative only within this format.
        if (not re.search(r"AGENCIA\s*\|\s*CONTA", normalized) or not branch.isdigit()
                or not observed_branch.isdigit() or int(observed_branch) != int(branch)):
            ambiguous()
    if facts.get("account_number", number) != number:
        ambiguous()
    facts.setdefault("bank_branch", branch)
    facts.setdefault("account_number", number)


def verify_monthly_owners(results):
    """A date reset is not evidence of a shared account or posting currency."""
    if any(result.parse_metrics.get("posting_currency") != "BRL" for result in results):
        ambiguous()
    owners = [set(_ACCOUNT.findall(upper(monthly_header(result.extracted_text or "")))) for result in results]
    if len(owners[0]) != 1 or any(owner != owners[0] for owner in owners[1:]):
        ambiguous()


def section_transition(previous, current):
    """A page break can fall on either side of the additional table title."""
    before = [upper(s) for s in previous.splitlines() if s.strip()]
    after = [upper(s) for s in current.splitlines() if s.strip()]
    return (any(line in _TITLE for line in before + after)
            and any(line.startswith("TOTAL") for line in before)
            and not printed_queries(after) and not any("EXTRATO DE:" in line for line in after))


class MonthlyPage:
    """Order glyphs visually but keep PDFium indices for every bounding box."""

    def __init__(self, tp, text):
        self.source = tp
        glyphs = []
        for i, char in enumerate(text):
            if char.isspace() or char == "\0":
                continue
            x, b, r, t = tp.get_charbox(i, loose=True)
            glyphs.append((-(b + t) / 2, x, r, i, t - b))
        # A fraction of one em separates baseline jitter from a new text row.
        self.em = median(g[4] for g in glyphs) if glyphs else 0
        bands = []
        for glyph in sorted(glyphs):
            if not bands or glyph[0] - bands[-1][0][0] > self.em / 5:
                bands.append([])
            bands[-1].append(glyph)
        self.indices = []
        self.lines = []
        for band in bands:
            chars = []
            right = None
            for _, x, r, index, height in sorted(band, key=lambda g: g[1]):
                # A word space is wider than ordinary glyph tracking. Never
                # concatenate across a visible gap such as a column gutter.
                if right is not None and x - right > min(height, self.em) / 5:
                    chars.append(" ")
                    self.indices.append(index)
                chars.append(text[index])
                self.indices.append(index)
                right = r
            self.lines.append("".join(chars))
            self.indices.append(index)

    def get_charbox(self, index, *, loose=False):
        return self.source.get_charbox(self.indices[index], loose=loose)

    def cells(self, text, columns, top, boundaries, *, excluded=False):
        """Account for the whole cell, including damaged fragments and stray signs."""
        _, history, reference, credit, _, _ = columns
        values, dates, refs = [], [], []
        self.reference_indices = set()
        offset = 0
        for line in text.splitlines():
            base = offset
            offset += len(line) + 1
            if not line or self.get_charbox(base)[3] >= top:
                continue
            label = upper(line)
            if re.fullmatch(r"FOLHA\s+\d+\s*/\s*\d+", label):
                continue
            terminal = _TOTAL.fullmatch(label)
            cells = [[] for _ in range(5)]
            # Classify a reference as a whole. Cutting at the header margin
            # could move its first digit into the adjacent history.
            reference_edge = reference.left - self.em
            for word in re.finditer(r"\S+", line):
                x = self.get_charbox(base + word.start())[0]
                if x < reference_edge <= self.get_charbox(base + word.end() - 1)[2]:
                    if word[0].isdigit() and x >= reference.left - 2 * self.em:
                        reference_edge = x
                    elif x >= reference.left - 2 * self.em:
                        ambiguous()
                    else:
                        reference_edge = reference.left - 3
            for i, c in enumerate(line, base):
                if c.isspace():
                    continue
                box = self.get_charbox(i)
                x, _, right, _ = box
                if x < history.left - self.em:
                    role = 0
                elif x < reference_edge:
                    continue
                elif x < credit.left - self.em * 2:
                    role = 1
                else:
                    role = 2 + bisect_right(boundaries, x)
                    if role != 2 + bisect_right(boundaries, right):
                        ambiguous()
                cells[role].append((i, box))
            for role, items in enumerate(cells):
                if not items:
                    continue
                first, last = items[0][0], items[-1][0]
                token = text[first:last + 1]
                left, bottom, right, high = zip(*(box for _, box in items))
                bounds = min(left), min(bottom), max(right), max(high)
                if role == 0:
                    if terminal:
                        continue
                    if not _DATE.fullmatch(token):
                        ambiguous()
                    dates.append(_TextBox(token, *bounds))
                elif role == 1:
                    if not re.fullmatch(r"[A-Za-z0-9]{1,12}" if excluded else r"\d{1,12}", token):
                        ambiguous()
                    self.reference_indices.update(range(first, last + 1))
                    refs.append(_TextBox(token, *bounds))
                else:
                    match = _CASH.fullmatch(token)
                    if not match or (match[1] and match[3]):
                        ambiguous()
                    sign = (match[1] or match[3] or "").upper()
                    if (sign in ("D", "-") and role == 2 or sign in ("C", "+") and role == 3):
                        ambiguous()
                    values.append(_TextBox(("-" if sign in ("D", "-") else "") + match[2], *bounds))
            if terminal:
                break
        return values, dates, refs


@dataclass
class MonthlyScope:
    """Keep posting coverage independent of the balance equation."""
    header_accounts: set = field(default_factory=set)
    accounts: set = field(default_factory=set)
    account_numbers: set = field(default_factory=set)
    units: set = field(default_factory=set)
    incomplete_unit: bool = False
    primary: list = field(default_factory=list)
    closed: bool = False
    role: str = ""
    header: bool = False
    opening: str | None = None
    additional: list = field(default_factory=list)
    finished: bool = False
    active: bool = False
    title_page: int = 0
    date_edge: float = 0
    cash_edge: float = 0
    balance_edge: float = 0
    additional_units: set = field(default_factory=set)
    uncertain_transition: bool = False
    header_page: int = 0
    leading_history: list[str] = field(default_factory=list)
    page_tail: tuple[str | None, set[str]] | None = None
    preamble: list[str] = field(default_factory=list)
    queries: set = field(default_factory=set)

    def inspect(self, page, number):
        split = 0 if self.role else len(page.lines)
        offset = 0
        continuation = self.active
        preamble = True
        repeated_header = []
        for i, raw in enumerate(page.lines):
            pos = offset
            offset += len(raw) + 1
            line = upper(raw)
            if not self.active and not _HEADER.match(line):
                self.preamble.append(line)
            if self.active and preamble and not self.closed and not _AMOUNT.search(line):
                repeated_header.append(line)
                self.queries.update(printed_queries(repeated_header[-4:]))
                if len(self.queries) > 1:
                    ambiguous()
            if self.closed and ("EXTRATO DE:" in line or _QUERY.search(line)):
                ambiguous()
            if self.closed and line in _TITLE:
                if self.role:
                    ambiguous()
                split = i
                self.role = _TITLE[line]
                self.title_page = number
                continue
            if _HEADER.match(line):
                if not _GRID.fullmatch(line):
                    self.uncertain_transition = True
                self.date_edge = page.get_charbox(pos + raw.index(" ") + 1)[0] - page.em
                self.cash_edge = page.get_charbox(pos + re.search(r"Cr[eé]ditos?", raw, re.I).start())[0] - 2 * page.em
                labels = re.findall(r"(?:CREDITOS?|DEBITOS?|SALDO)\s*\((R\$|[A-Z]{3})\)", line)
                units = {"BRL" if code == "R$" else code for code in labels}
                if self.role:
                    if len(labels) != 3 or self.header_page == number or self.finished:
                        self.uncertain_transition = True
                    self.header_page = number
                    self.header = True
                    self.additional_units.update(units)
                else:
                    preamble = False
                    self.active = True
                    self.balance_edge = page.get_charbox(pos + line.index("SALDO"))[0] - 2 * page.em
                    self.units.update(units)
                    if len(self.units) > 1:
                        ambiguous()
                    if len(labels) != 3:
                        self.incomplete_unit = True
                continue
            if not self.active or self.closed or line.startswith("EXTRATO DE:") or (
                    page.get_charbox(pos)[0] < self.date_edge and not _AMOUNT.search(line)):
                pairs = _ACCOUNT.findall(line)
                if re.match(r"^(?:EXTRATO DE:\s*)?AG(?:ENCIA)?\.?\s*:?\s*\d", line) and not pairs:
                    ambiguous()
                if not self.active:
                    self.header_accounts.update(pairs)
                self.accounts.update(pairs)
                self.account_numbers.update(account for _, account in pairs)
                self.account_numbers.update(re.findall(r"^(?:C/?C|CONTA(?:[ -]CORRENTE)?)\s*:?\s*([\d.-]+)", line))
                if len(self.accounts) > 1 or len(self.account_numbers) > 1:
                    ambiguous()
            # A supplemental grid may inherit the account only across a
            # documented transition. Do not treat a new heading as a memo.
            amounts = _AMOUNT.findall(line)
            if self.active and _PAGINATION.fullmatch(line):
                continue
            if not amounts and (_ACCOUNT_LABEL.search(_ACCOUNT.sub("", line))
                                or self.active and (_SCOPE_LABEL.search(line) or _UNSETTLED.search(line))):
                self.uncertain_transition = True
            # A detached label before the first amount can introduce an
            # entirely different section, even inside the history column.
            if continuation and preamble and not amounts:
                self.uncertain_transition = True
            if not amounts and self.opening is not None and not self.additional:
                self.leading_history.append(line)
            if amounts:
                preamble = False
            if self.closed and not _NOTICE.fullmatch(line) and (
                    _UNSETTLED.search(line) or
                    (self.opening is None or self.finished) and not re.fullmatch(r"(?:[\d./-]+ )?SALDO ANTERIOR .+", line)
                    or not amounts and page.get_charbox(pos)[0] < self.date_edge):
                self.uncertain_transition = True
            if not self.role and (unit := re.search(r"(?:^|\|\s*)MOEDA(?: DE CONTABILIZACAO)?\s*:?\s*([A-Z]{3})$", line)):
                self.units.add(unit[1])
                if len(self.units) > 1:
                    ambiguous()
            if not self.active:
                continue
            if _TOTAL.fullmatch(line):
                if self.finished or (self.closed and not self.role):
                    ambiguous()
                if self.role:
                    self.finished = True
                else:
                    self.closed = True
                continue
            if not amounts:
                if self.closed and (re.fullmatch(r"[\d.,+-]+", line) or re.match(r"^\d{2}[-/.]\d", line)):
                    ambiguous()
                continue
            opening = re.match(r"^(?:\S+\s+)?SALDO ANTERIOR\b", line) and len(amounts) == 1
            if not self.closed:
                if not opening and any(self.cash_edge <= page.get_charbox(pos + m.start())[0] < self.balance_edge
                                       for m in _AMOUNT.finditer(raw)):
                    self.primary.append((number, i + 1))
                continue
            if not self.role:
                if len(amounts) == 1 and re.match(r"^(?:[\d/]+\s+)?SALDO INVEST\b", line):
                    continue
                ambiguous()
            if self.finished:
                ambiguous()
            # Never use the query, opening balance or previous table's date.
            token = "".join(c for j, c in enumerate(raw, pos)
                            if not c.isspace() and page.get_charbox(j)[0] < self.date_edge)
            day = posting_day(token).isoformat() if token else None
            if opening:
                if not self.header or self.opening is not None or self.additional:
                    ambiguous()
                self.opening = day or ""
            else:
                self.additional.append({"page": number, "line": i + 1, "date": day})
        return split

    def parts(self, statement):
        if not self.role:
            return None
        if not statement.document_period or not self.additional or not self.header_accounts or not self.primary:
            ambiguous()
        start, end = statement.document_period
        if any(not start <= r.transaction.date <= end for r in statement.rows):
            ambiguous()
        dates = [r["date"] for r in self.additional if r["date"]]
        if self.role == "recent":
            if dates != sorted(dates) or self.opening and any(day < self.opening for day in dates):
                ambiguous()
            # A repeated table within the requested interval can be a
            # continuation. Preserve both blocks under the continuity policy.
            if any(day <= end for day in dates):
                if self.header and self.opening is not None and all(start <= day <= end for day in dates):
                    if len(self.units | self.additional_units) > 1 or dates[0] <= statement.rows[-1].transaction.date:
                        ambiguous()
                    return "continue"
                last = statement.rows[-1].transaction.date
                if (self.header and self.finished and not self.uncertain_transition and self.opening == last
                        and self.additional[0]["date"] and last < dates[0] <= end < dates[-1]
                        and self.units == self.additional_units == {"BRL"} and not self.incomplete_unit):
                    return "crossing"
                ambiguous()
            if not (self.opening and self.opening > end or self.additional[0]["date"]):
                ambiguous()
        if not self.header and not self.additional[0]["date"]:
            ambiguous()
        if self.header and (self.opening is None or not self.finished):
            ambiguous()
        if statement.partial or statement.printed_balance_checks != len(statement.rows):
            ambiguous()
        return [
            {"id": "statement-1", "document_type": "bank_statement", "included_in_statement": True,
             "pages": list(range(1, self.primary[-1][0] + 1)),
             "period": {"start_date": start, "end_date": end, "basis": "document_metadata"}},
            {"id": "additional-1", "document_type": "additional_entries", "included_in_statement": False,
             "role": self.role, "reason": "separate_table_after_period_totals",
             "pages": sorted({self.title_page, *(r["page"] for r in self.additional)}),
             "occurrences": self.additional},
        ]

    def retain_later(self, main, recent):
        """A complete later ledger has its own opening and closing, independent of the query."""
        if recent.partial or len(recent.rows) != len(self.additional):
            ambiguous()
        day = None
        for source, row in zip(self.additional, recent.rows, strict=True):
            day = source["date"] or day
            if day != row.transaction.date or day <= main.document_period[1]:
                ambiguous()
            source.update(date=day, line=row.source_line)
        return replace(main, excluded_rows=tuple(recent.rows))

    def trim_primary(self, main):
        """A single controlled ledger can also run past the requested day."""
        start, end = main.document_period
        if (self.role or not self.header_accounts or main.partial or main.printed_balance_checks != len(main.rows)
                or main.posting_currency != "BRL" or not start <= main.rows[0].transaction.date <= end):
            ambiguous()
        stop = next(i for i, row in enumerate(main.rows) if row.transaction.date > end)
        return self.project(main, main.rows[:stop], main.rows[stop:])

    def partition(self, main, recent, printed_closing):
        """Classify only after both grids and every local posting have been read."""
        if (recent.opening != printed_closing or any(
                book.partial or book.printed_balance_checks != len(book.rows) for book in (main, recent))
                or len(recent.rows) != len(self.additional)):
            ambiguous()
        start, end = main.document_period
        # A wrapped first history may begin above the amount. A line left
        # on the opening's side of the physical cut has no proven owner.
        prefix = " ".join(self.leading_history)
        if prefix and not upper(recent.rows[0].transaction.description).startswith(prefix):
            ambiguous()
        day = None
        selected = list(main.rows)
        excluded = []
        for source, row in zip(self.additional, recent.rows, strict=True):
            day = source["date"] or day
            if day != row.transaction.date:
                ambiguous()
            if day <= end:
                selected.append(row)
            else:
                excluded.append(row)
        return self.project(main, selected, excluded)

    def project(self, main, selected, later):
        start, end = main.document_period
        excluded = [{"page": row.source_page, "line": row.source_line, "date": row.transaction.date} for row in later]
        cutoff = date.fromisoformat(end).strftime("%d/%m/%Y")
        notice = (f"1 lançamento posterior a {cutoff} ficou fora dos arquivos." if len(excluded) == 1 else
                  f"{len(excluded)} lançamentos posteriores a {cutoff} ficaram fora dos arquivos.")
        parts = [
            {"id": "statement-1", "document_type": "bank_statement", "included_in_statement": True,
             "pages": sorted({row.source_line_refs[0][0] for row in selected}), "requires_review": True,
             "requested_period": {"start_date": start, "end_date": end}},
            {"id": "additional-1", "document_type": "additional_entries", "included_in_statement": False,
             "role": self.role or "primary", "reason": "post_period_entries", "requires_review": True,
             "scope_notice": notice, "pages": sorted({item["page"] for item in excluded}), "occurrences": excluded},
        ]
        # Neither table's printed totals describe the projection. Keep the
        # individual positions, but never substitute a global balance or window.
        return replace(main, rows=selected, document_parts=parts, document_period=None, opening=None, closing=None,
                       balance_bounds_unavailable=True, partial=True, candidate_rows=len(selected) + len(excluded),
                       printed_balance_checks=len(selected), excluded_rows=tuple(later))


def _center(box):
    return (box.bottom + box.top) / 2


_DOCUMENT = re.compile(
    r"\b(?:DOC|DCTO|DOCUMENTO)\.?\s*[:–—-]?\s*(?:N[º°O]\s*)?(\d+)\b(?!\s*[.,/–—-]\s*\d)", re.I)


def _document_lines(lines, em):
    """A wrapped label constrains both baselines, never just the number."""
    marked = [(y, _DOCUMENT.findall(text)) for y, _, text in lines]
    for i, ((y, _, text), (next_y, _, following)) in enumerate(zip(lines, lines[1:])):
        if y - next_y > 2 * em:
            continue
        # A narrative ending in DOC may describe a transfer. Only join
        # adjacent lines that together form one complete document label.
        match = _DOCUMENT.fullmatch(text.strip() + " " + following.strip())
        if match:
            marked[i][1].append(match[1])
            marked[i + 1][1].append(match[1])
    return marked


def _reference(references, axis, em):
    lo = bisect_right(references, axis - em / 3, key=_center)
    hi = bisect_left(references, axis + em / 3, key=_center)
    if hi - lo > 1:
        ambiguous()
    return references[lo].text if hi > lo else None


def _document_cut(lines, y1, y2, references, em, bands):
    """Only detached lines between two postings can constrain their shared cut."""
    start = bisect_right(lines, -y1 + em / 3, key=lambda line: -line[0])
    end = bisect_left(lines, -y2 - em / 3, key=lambda line: -line[0])
    between = _document_lines(lines[start:end], em)
    if not any(docs for _, docs in between):
        return None

    first, second = _reference(references, y1, em), _reference(references, y2, em)
    if first == second:
        ambiguous()
    # PDF y decreases down the page. A cut must leave all documented
    # continuations on their owner's side without reordering any lines.
    above, below = y1, y2
    for y, docs in between:
        for doc in docs:
            if doc == first:
                above = min(above, y)
            elif doc == second:
                below = max(below, y)
            else:
                ambiguous()
    if above <= below:
        ambiguous()
    for low, high in bands:
        if low < y1 < high and y2 < low and not below < low < above:
            ambiguous()
        if low < y2 < high and high < y1 and not below < high < above:
            ambiguous()
    mid = (y1 + y2) / 2
    for y, docs in between:
        if not docs and below < y < above:
            if abs(y - mid) <= em / 8:
                ambiguous()
            if y > mid:
                above = y
            else:
                below = y
    return (above + below) / 2


def history_cuts(groups, characters, left, right, balance_left, references, bands, em, dates, scope):
    """Resolve a shared cut once, so a line cannot be claimed by both rows."""
    # Keep the visual spaces from MonthlyPage so a suffix like ADOC is not a label.
    glyphs = [c for c in characters if left <= (c.left + c.right) / 2 < right]
    levels = []
    for c in sorted(glyphs, key=lambda c: -_center(c)):
        if not levels or _center(levels[-1][0]) - _center(c) > em / 5:
            levels.append([])
        levels[-1].append(c)
    lines = [(_center(line[0]), min(c.left for c in line), "".join(c.text for c in sorted(line, key=lambda c: c.left)))
             for line in levels]
    references = sorted(references, key=_center)
    date_axes = sorted(map(_center, dates))
    row_bands = [(low, high) for x0, low, x1, high in bands if x0 < left and x1 > right]

    def between(low, high):
        lo = bisect_left(lines, -high, key=lambda line: -line[0])
        hi = bisect_right(lines, -low, key=lambda line: -line[0])
        return lines[lo:hi]

    def posting(group):
        return sum((v.left + v.right) / 2 < balance_left for v in group) == 1

    def documents(low, high):
        return {doc for _, docs in _document_lines(between(low, high), em) for doc in docs}

    # There is no shared axis across pages. Check for a contradiction
    # with the adjacent posting, without moving text across the break.
    if scope.page_tail is not None and groups and posting(groups[0]):
        previous, trailing = scope.page_tail
        anchor = groups[0][0]
        current = _reference(references, _center(anchor), em)
        if previous != current and (current in trailing or previous in documents(anchor.top, anchor.top + 3 * em)):
            ambiguous()
    scope.page_tail = None
    if groups and posting(groups[-1]):
        anchor = groups[-1][0]
        scope.page_tail = (_reference(references, _center(anchor), em),
                           documents(anchor.bottom - 12, anchor.bottom))

    cuts = []
    for prev, following in zip(groups, groups[1:]):
        a, b = prev[0], following[0]
        y1, y2 = _center(a), _center(b)
        mid = (y1 + y2) / 2
        old = (a.bottom + b.bottom) / 2
        # Preserve an existing highlight if only whitespace moved.
        geometric = mid if between(min(old, mid), max(old, mid)) else old
        adjacent = posting(prev) and posting(following)
        # A wrapped paragraph may straddle its own amount with no line on the axis.
        nearby = between(mid - em / 2, mid + em / 2)
        first = [x for _, x, _ in between(y1 - em / 3, y1 + em / 3)]
        second = [x for _, x, _ in between(y2 - em / 3, y2 + em / 3)]
        if adjacent:
            cut = _document_cut(lines, y1, y2, references, em, row_bands)
            if cut is not None:
                # A history label cannot also transfer a date between
                # postings. This matters when the previous day is inherited.
                if not (bisect_right(date_axes, mid) == bisect_right(date_axes, cut)
                        == bisect_right(date_axes, geometric)):
                    ambiguous()
                cuts.append(cut)
                continue
        if adjacent and second and len(nearby) == 1:
            y, x, text = nearby[0]
            if any(y2 < low < y and high > y1 for low, high in row_bands):
                cuts.append((y + y2) / 2)
                continue
            paragraph = [(h, edge) for h, edge, _ in between(y, 2 * y1 - y + em / 6)]
            if x > paragraph[0][1] + em / 2:
                # A centred multiline paragraph has an internal cadence and
                # a wider break before the next posting.
                paragraph = [h for h, _ in paragraph]
                gaps = [p - q for p, q in zip(paragraph, paragraph[1:])]
                centered = (len(gaps) >= 2 and abs((paragraph[0] + y) / 2 - y1) < em / 6
                            and max(gaps) - min(gaps) < em / 6 and y - y2 > max(gaps))
                # The next full-width line starts its own paragraph. Preserve
                # the inset continuation inside the original row, barring a tie.
                inset = (first and abs(first[0] - second[0]) < em / 3 and x > first[0] + em / 2
                         and y > old and abs(y - mid) > em / 8)
                if re.search(r"\d", text):
                    ambiguous()
                if centered or inset:
                    cuts.append((y + y2) / 2)
                    continue
        if adjacent and any(abs(y - mid) <= em / 8 for y, _, _ in nearby):
            ambiguous()
        cuts.append(geometric)
    return cuts
