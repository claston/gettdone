"""Keep a sequential native statement's printed query when cells are not positioned."""
import re
from dataclasses import replace
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.bradesco_monthly import (
    _ACCOUNT,
    _ACCOUNT_LABEL,
    _AMOUNT,
    _GRID,
    _HEADER,
    _SCOPE_LABEL,
    _TITLE,
    _TOTAL,
    _UNSETTLED,
    SIGNED_GRID,
    MonthlyScope,
    ambiguous,
    monthly_layout,
    posting_day,
    printed_queries,
)
from app.application.parsers.pdf.document_period import unique_document_period
from app.application.parsers.pdf.layout_specific.bradesco_net_empresa import (
    BRADESCO_NET_EMPRESA_LAYOUT,
    _parse_statement_rows,
)
from app.application.parsers.pdf.models import _PdfLine
from app.application.parsers.pdf.statement_review import financial_mismatch, statement_review_scope
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, money

_OPEN = re.compile(rf"(?:(\d{{2}}/\d{{2}}/\d{{4}}) )?SALDO ANTERIOR (?:R\$ )?([+-]?{NUMBER})")
_POSTING = re.compile(rf"(?:(\d{{2}}/\d{{2}}/\d{{4}}) )?(.+?) ([+-]?{NUMBER}) ([+-]?{NUMBER})")


def _ledger(lines, layout):
    """Check a second inventory against the text reader, including inherited dates."""
    opening = total = day = None
    anchors = []
    for item in lines:
        line = upper(item.text)
        if _HEADER.match(line):
            if not _GRID.fullmatch(line):
                ambiguous()
            continue
        if match := _OPEN.fullmatch(line):
            if opening is not None or total or anchors:
                ambiguous()
            opening = money(match[2])
            origin = posting_day(match[1]).isoformat() if match[1] else ""
            continue
        if _TOTAL.fullmatch(line):
            if total or not anchors:
                ambiguous()
            total = [money(token) for token in _AMOUNT.findall(line)]
            continue
        if total and re.fullmatch(r"(?:[\d/]+ )?SALDO INVEST\b.*", line):
            continue
        if not _AMOUNT.search(line):
            if re.match(r"^\d{2}[/.-]", line) or _UNSETTLED.search(line):
                ambiguous()
            continue
        match = _POSTING.fullmatch(line)
        if (not match or opening is None or total or len(_AMOUNT.findall(line)) != 2
                or not match[1] and re.match(r"^(?:[\d?]{1,4}\s*[/.-]|\?+)", line)
                or re.search(r"[\d/.,+-]$", match[2]) and not re.search(r" \d+$", match[2])):
            ambiguous()
        explicit = posting_day(match[1]).isoformat() if match[1] else None
        if explicit and explicit < (day or origin):
            ambiguous()
        day = explicit or day
        if not day:
            ambiguous()
        anchors.append((item, day, money(match[3]), money(match[4])))
    rows = _parse_statement_rows(lines)
    if not total or opening is None or len(rows) != len(anchors):
        ambiguous()
    running, credit, debit = opening, Decimal(0), Decimal(0)
    for row, (item, day, amount, balance) in zip(rows, anchors, strict=True):
        if ((row.source_page, row.source_line, row.transaction.date) != (item.page_number, item.line_number, day)
                or Decimal(str(row.transaction.amount)) != amount or Decimal(str(row.running_balance)) != balance):
            ambiguous()
        # The general text reader also appends the document number to the
        # narrative. Separate it only with a visible gutter on both sides.
        fields = re.split(r"\s{2,}", item.text.strip())
        if len(fields) >= 4 and fields[-3] == row.external_reference_id:
            memo = fields[-4]
            prefix = memo + " " + fields[-3]
            if row.transaction.description.startswith(prefix):
                row.transaction.description = memo + row.transaction.description[len(prefix):]
        running += amount
        credit += max(amount, 0)
        debit += min(amount, 0)
        if running != balance:
            financial_mismatch()
    if (credit, -debit, running) != (total[0], abs(total[1]), total[2]):
        financial_mismatch()
    rows = [replace(r, source_line_refs=((r.source_page, r.source_line),)) for r in rows]
    return VerifiedStatement(rows, layout, opening, running, printed_balance_checks=len(rows),
                             posting_currency="BRL", visual_text="\n".join(i.text for i in lines)), origin, total[2]


def scoped_text_ledger(pages):
    """A weaker route may proceed only if it can bind both tables to their controls."""
    if not any(re.search(r"\bentre\b|per[ií]odo|\|\s*de\b", p, re.I) for p in pages):
        return None
    if not any(re.search(r"saldo\s+anterior", p, re.I) for p in pages):
        return None
    lines = [_PdfLine(s, p, n) for p, page in enumerate(pages, 1)
             for n, s in enumerate(page.splitlines(), 1) if s.strip()]
    labels = [upper(item.text) for item in lines]
    titles = [i for i, label in enumerate(labels) if label in _TITLE]
    queries = printed_queries(labels)
    # A damaged column label can make both layout classifiers miss. A
    # separate total and opening still prohibit flattening the two ledgers.
    # A column heading in a positions summary is not another opening.
    # In a credit/debit grid the opening amount may wrap onto another line.
    cash_grid = any(re.search(r"\bCREDITOS?\b.*\bDEBITOS?\b.*\bSALDO\b", s) for s in labels)
    multiple = sum(1 for s in labels if "SALDO ANTERIOR" in s and (cash_grid or _AMOUNT.search(s))) > 1
    if not queries or not any(_HEADER.match(label) for label in labels):
        if ((titles or multiple) and (queries or any("EXTRATO DE:" in s for s in labels))
                and any(_TOTAL.fullmatch(s) for s in labels)
                and any(_ACCOUNT.search(s) for s in labels)):
            ambiguous()
        return None
    header = next(i for i, label in enumerate(labels) if _HEADER.match(label))
    # A split grid belonging solely to the scheduled appendix cannot
    # redefine the signed amount column of the preceding cash ledger.
    if (any(SIGNED_GRID.fullmatch(s) for s in labels[:header])
            and any(re.match(r"^(?:LANCAMENTOS FUTUROS|AGENDAMENTOS)\b", s) for s in labels[:header])):
        return None
    start, end = unique_document_period(queries)
    # A signed pair cannot stand in for a missing debit/credit cell in
    # an unpositioned split grid without independent directional totals.
    if (not any(_TOTAL.fullmatch(s) for s in labels)
            and any((match := _POSTING.fullmatch(s)) and match[1]
                    and not match[3].startswith(("+", "-")) for s in labels)
            and any(_GRID.fullmatch(s) for s in labels)):
        ambiguous()
    if not titles:
        # Do not replace the ordinary single-scope reader on title evidence alone.
        if not multiple and not any((m := _POSTING.fullmatch(s)) and m[1] and
                   not start <= posting_day(m[1]).isoformat() <= end for s in labels):
            return None
        ambiguous()
    if len(titles) != 1 or _TITLE[labels[titles[0]]] != "recent":
        ambiguous()
    split = titles[0]
    owners = set(_ACCOUNT.findall(" ".join(labels[:header])))
    if (len(owners) != 1 or header >= split or not printed_queries(labels[:header])
            or not any(_HEADER.match(s) for s in labels[split:])
            or any((_ACCOUNT_LABEL.search(s) or _SCOPE_LABEL.search(s) or _ACCOUNT.search(s))
                   and not ((match := _ACCOUNT.fullmatch(s)) and match.groups() in owners)
                   for s in labels[header:] if not _AMOUNT.search(s))):
        ambiguous()
    layout = monthly_layout(" ".join(labels[:header]), BRADESCO_NET_EMPRESA_LAYOUT)
    main, opening, closing = _ledger(lines[header:split], layout)
    if opening and opening >= start:
        ambiguous()
    main.document_period = start, end
    main.visual_text = "\n".join(i.text for i in lines[:split])
    with statement_review_scope() as warnings:
        recent, origin, _ = _ledger(lines[split+1:], layout)
    scope = MonthlyScope(header_accounts=owners, primary=[(r.source_page, r.source_line) for r in main.rows],
                         role="recent", header=True, opening=origin, title_page=lines[split].page_number,
                         finished=True, units={"BRL"}, additional_units={"BRL"},
                         additional=[{"date": r.transaction.date, "page": r.source_page, "line": r.source_line}
                                     for r in recent.rows])
    parts = scope.parts(main)
    if parts in ("continue", "crossing"):
        if warnings:
            financial_mismatch()
        if parts == "crossing":
            return scope.partition(main, recent, closing), tuple(pages)
        return replace(main, blocks=[(main, None), (recent, None)],
                       visual_text="\n".join(pages)), tuple(pages)
    main.document_parts = parts
    if warnings:
        parts[-1]["control_mismatch"] = True
    return scope.retain_later(main, recent), tuple(pages)
