"""Monthly account table with independent history, origin, amount and balance cells."""
import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.history_positions import observe, position_role
from app.application.parsers.pdf.layout_specific.itau import ITAU_HISTORY_LAYOUT
from app.application.parsers.pdf.layout_specific.shared import build_parsed_transaction
from app.application.parsers.pdf.monetary_geometry import checked_words, physical_rows
from app.application.parsers.pdf.ocr_column_geometry import left, require
from app.application.parsers.pdf.printed_minus import terminal_debits
from app.application.parsers.pdf.printed_outlines import OutlineBudget
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.statement_year import posting_date, statement_periods
from app.application.parsers.pdf.verified_statements import NUMBER, VerifiedStatement, fail, money
from app.application.parsers.posting_authority import include_posting
from app.application.source_regions import evidence_regions

_MONTH = re.compile(r"[A-Z]{3,9}\s*/\s*\d{4}")
_TITLE = re.compile(rf"(DATA|{_MONTH.pattern}) HISTORICO(?: DE LAN[CG]AMENTOS)? "
                    r"(ORIG(?:EM)?\.?|DOCUMENTO|DOC\.) VALOR(?: \(R\$\))? SALDO(?: \(R\$\))?")
_AMOUNT = re.compile(rf"([+−-]?)({NUMBER})([+−-]?)")
_ISSUE = re.compile(r"(?:EMISSAO|EMITIDO EM) \d\d/\d\d/\d{4}(?: \d\d:\d\d)?")
_ADMINISTRATIVE = re.compile(r"\b(?:EMISSAO|VENCIMENTO|IMPRESSAO|EMITIDO|IMPRESSO|GERADO|AGENDAMENTO|USD|EUR)\b")
_ACCOUNT_TITLE = re.compile(r"ITAU|EXTRATO(?: MENSAL)?(?: DE CONTA CORRENTE| DA CONTA)?")
_PAIR = re.compile(r"AGENCIA:?\s+(\d{3,6})\s+CONTA:?\s+(\d{3,12}(?:-\d)?)")


def has_history_grid(text):
    source = text
    text = upper(text)
    tokens = set(text.replace(":", " ").replace(".", " ").split())
    return ({"HISTORICO", "VALOR", "SALDO", "CONTA", "AGENCIA"} <= tokens
            and bool({"ORIG", "ORIGEM", "DOCUMENTO", "DOC"} & tokens)
            and bool(re.search(r"\bHISTORICO DE LAN[CG]AMENTOS\b", text) or
                     {"DATA", "NOME"} <= tokens and _split_heading(source) or
                     "EXTRATO MENSAL DE CONTA CORRENTE" in text and
                     re.search(r"\bDATA HISTORICO (?:ORIG|DOC\.?) VALOR\b", text)))


def _split_heading(text):
    # Individual title cells can arrive in any order. The physical row must
    # still have a complete, ordered heading before any posting is accepted.
    lines = {upper(line) for line in text.splitlines()}
    return "HISTORICO DE" in lines and bool(lines & {"LANCAMENTOS", "LANGAMENTOS"})


def _fields(pattern, text):
    return [re.sub(r"\s+", "", m) for m in re.findall(pattern, upper(text))]


def corroborate_local(texts, extraction):
    """Compare occurrences, not net amounts. Column order can separate dates from money."""
    require(len(texts) == len(extraction.pages))
    for original, page in zip(texts, extraction.pages, strict=True):
        positioned = " ".join(line.text for line in page.lines)
        for pattern in (rf"(?<!\S)[+−-]?\s*{NUMBER}(?:\s*[+−-])?(?!\S)", _MONTH.pattern):
            require(_fields(pattern, original) == _fields(pattern, positioned))
        # Column-first OCR may read the slash as a digit. Only the independent
        # cell supplies the date, with all four legible digits in the same row.
        lines = [s.strip() for s in original.splitlines() if s.strip()]
        start = next((i+1 for i, s in enumerate(lines) if upper(s) == "DATA"), None)
        if start and start < len(lines) and re.fullmatch(r"\d\d[/\d]\d\d", lines[start]):
            bands = list(_bands(page))
            heading = _heading(bands)
            dates = [parts[0].text for _, parts in bands[heading.index+1:]
                     if upper(parts[0].text) != "DATA" and not _ISSUE.fullmatch(upper(_text(parts)))]
            require(start + len(dates) <= len(lines))
            for i, date in enumerate(dates, start):
                require(lines[i] == date or (re.fullmatch(r"\d{5}", lines[i]) and
                        re.fullmatch(r"\d\d/\d\d", date) and lines[i][:2]+lines[i][-2:] == date.replace("/", "")))
                lines[i] = date
            original = "\n".join(lines)
            require(_fields(r"(?<!\S)\d\d/\d\d(?!\S)", original)[:len(dates)] == dates)
        else:
            pattern = r"(?<!\S)\d\d/\d\d(?!\S)"
            require(_fields(pattern, original) == _fields(pattern, positioned))
        identifiers = r"(?<!\S)\d{3,12}(?:-\d)?(?!\S)"
        first = _fields(identifiers, original)
        second = _fields(identifiers, positioned)
        require(first[:2] == second[:2] and Counter(first) == Counter(second))


def _text(parts):
    return " ".join(part.text.strip() for part in parts)


def _bands(page):
    bands = physical_rows(page, two_dates=False)
    require(bands)
    words = {w.id: w for w in page.words}
    require(len(words) == len(page.words) and set(words) == {k for line in page.lines for k in line.word_ids})
    require(len({line.line_index for line in page.lines}) == len(page.lines))
    for band in bands:
        parts = [p for line in band for p in (checked_words(line, words) or [line])]
        yield band, sorted(parts, key=left)


@dataclass(frozen=True)
class Heading:
    index: int
    edges: tuple
    period: tuple
    account: tuple
    document: bool
    layout: str
    origin_end: float


def _plain_holder(name):
    return (re.fullmatch(r"[A-Z][A-Z &'.-]*", name)
            and not re.search(r"\b(?:CONTA|AGENCIA|EMITIDA|IMPRESSA|GERADA|GERACAO|DATA|HORA|CONSULTA|"
                              r"ATUALIZAD[OA]|VALIDADE|EXTRATO|PERIODO|COMPETENCIA|EXPEDID[OA])\b", name)
            and not _ADMINISTRATIVE.search(name))


def _account_fields(bands, heads, *, separate_month=None):
    labels, values = (b[1] for b in bands[-2:])
    require(upper(_text(labels)).replace(":", "") == "AGENCIA CONTA NOME")
    for _, parts in bands[:-2]:
        text = upper(_text(parts))
        # A labelled issue timestamp can share the title band. It never
        # participates in choosing the statement period.
        issue = _ISSUE.search(text)
        if issue and issue.end() == len(text) and (not issue.start() or text[issue.start()-1] == " "):
            text = text[:issue.start()].strip()
        require(not text or _ACCOUNT_TITLE.fullmatch(text))
    if separate_month is None and len(labels) == len(values) == 1:
        # Some LINE-only representations keep explicit column separators in
        # the two header lines. A space in a name cannot introduce a new field.
        heading = labels[0].text.strip()
        grouped = values[0].text.strip()
        fields = re.split(r"[ \t]{2,}", grouped)
        require(len(re.split(r"[ \t]{2,}", labels[0].text.strip())) == 3 and len(fields) == 4)
        starts = [m.end() for m in re.finditer(r"[ \t]{2,}", heading)]
        values_at = [m.end() for m in re.finditer(r"[ \t]{2,}", grouped)]
        require(all(abs(a - b) <= 3 for a, b in zip(starts, values_at[:2], strict=True)))
        agency, account, name, period = map(upper, fields)
        require(abs(left(labels[0]) - left(values[0])) < .04 and left(values[0]) < heads[1]
                and left(values[0]) + values[0].bbox["width"] > heads[3]
                and re.fullmatch(r"\d{3,6}", agency) and re.fullmatch(r"\d{3,12}(?:-\d)?", account)
                and _plain_holder(name) and _MONTH.fullmatch(period))
        return period, (agency, account, name)
    require(len(values) >= (3 if separate_month else 4) and re.fullmatch(r"\d{3,6}", values[0].text)
            and re.fullmatch(r"\d{3,12}(?:-\d)?", values[1].text))
    require(len(labels) == 3 and all(abs(left(tag) - left(value)) < .04
                                     for tag, value in zip(labels, values[:3], strict=True)))
    if separate_month:
        holder = upper(_text(values[2:]))
        require(_plain_holder(holder) and len(separate_month) == 1
                and abs(left(separate_month[0]) - heads[0]) < .04)
        return upper(separate_month[0].text), (values[0].text, values[1].text, holder)
    # The month occupies a separate header cell to the right of the holder.
    # An issue date, narrative, footer or account number is not a period.
    month = [j for j, part in enumerate(values) if _MONTH.fullmatch(upper(part.text))]
    if len(month) != 1 or month[0] < 3:
        fail("Não foi possível confirmar o mês e o ano do extrato. Confira o período acima dos lançamentos.")
    k = month[0]
    require(left(values[k]) >= (heads[2]+heads[3])/2 and
            (k == len(values)-1 or k == len(values)-2 and values[-1].text.isdigit()))
    holder = upper(_text(values[2:k]))
    require(not _ADMINISTRATIVE.search(holder))
    require(left(values[k]) - left(values[k-1]) - values[k-1].bbox["width"] > .015)
    return upper(values[k].text), (values[0].text, values[1].text, holder)


def _heading(bands):
    labels = [upper(_text(parts)) for _, parts in bands]
    i = next((i for i, text in enumerate(labels) if _TITLE.fullmatch(text)), None)
    require(i is not None and i >= 2)
    title = _TITLE.fullmatch(labels[i])
    titles = bands[i][1]
    anchors = [titles[0], *(t for t in titles[1:] if re.match(
        r"^(?:HISTORICO|ORIG(?:EM)?|DOCUMENTO|DOC|VALOR|SALDO)\b", upper(t.text)))]
    heads = list(map(left, anchors))
    require(len(heads) == 5 and all(a < b for a, b in zip(heads, heads[1:])))
    layout = ITAU_HISTORY_LAYOUT
    if i >= 3 and labels[i-3].replace(":", "") == "AGENCIA CONTA NOME" and _MONTH.fullmatch(labels[i-1]):
        require(title[1] == "DATA")
        month, account = _account_fields(bands[:i-1], heads, separate_month=bands[i-1][1])
        if "ITAU" not in labels[:i-3]:
            layout = "monthly_history_columns_v1"
    elif labels[i-2].replace(":", "") == "AGENCIA CONTA NOME":
        require(title[1] == "DATA")
        month, account = _account_fields(bands[:i], heads)
        if len(bands[i-1][1]) == 1 and "ITAU" not in labels[:i-2]:
            layout = "monthly_history_columns_v1"
    else:
        # A free-standing month is authoritative only in the monthly statement
        # header, after the labelled account and immediately before the grid.
        preamble = labels[:i]
        if title[1] == "DATA":
            month = preamble.pop()
        else:
            month = title[1]
        require(_MONTH.fullmatch(month))
        if preamble and re.fullmatch(r"EMITIDO EM \d\d/\d\d/\d{4}", preamble[-1]):
            preamble.pop()
        require(len(preamble) in (2, 3) and preamble[-2] == "EXTRATO MENSAL DE CONTA CORRENTE")
        pair = _PAIR.fullmatch(preamble[-1])
        require(pair and (len(preamble) == 2 or preamble[0] == "ITAU" or preamble[0].startswith("BANCO ")))
        account = pair.groups()
        if preamble[0] != "ITAU":
            layout = "monthly_history_columns_v1"
    period = statement_periods([month])[0]
    require(period)
    # The history is left-aligned, whereas both financial columns are right-aligned.
    # A midpoint between left edges may cut through a wide heading. Respect
    # the actual label when there is clear space before the next column.
    date_end = heads[0] + anchors[0].bbox["width"] if title[1] == "DATA" else heads[0]
    amount_end = heads[3] + anchors[3].bbox["width"]
    require(date_end < heads[1] and amount_end < heads[4])
    separator = (heads[3]+heads[4])/2
    if heads[4] - amount_end > .035:
        separator = max(separator, amount_end)
    edges = [(date_end+heads[1])/2, heads[2] - .15*(heads[2]-heads[1]),
             (heads[2]+heads[3])/2, separator]
    origin_end = heads[2] + anchors[2].bbox["width"]
    return Heading(i, tuple(edges), period, account, title[2].startswith("DOC"), layout, min(origin_end, heads[3]))


def _amount(parts):
    if not parts:
        return None
    raw = _text(parts)
    if len(parts) == 2:
        require(left(parts[1]) - left(parts[0]) - parts[0].bbox["width"] <= .035)
    require(len(parts) <= 2)
    # A detached sign can join its own amount. Never concatenate two numbers.
    match = _AMOUNT.fullmatch(re.sub(r"(?<=[+−-]) | (?=[+−-])", "", raw))
    require(match and not (match[1] and match[3]))
    return money(match[2]) * (-1 if match[1] + match[3] in ("-", "−") else 1)


def _cells(parts, edges, origin_end=0):
    cells = [[] for _ in range(5)]
    for i, part in enumerate(parts):
        j = bisect_right(edges, left(part))
        if part.text in ("+", "-", "−") and j in (3, 4):
            for neighbor in parts[max(0, i-1):i+2]:
                if bisect_right(edges, left(neighbor)) != j:
                    a, b = sorted([part, neighbor], key=left)
                    require(left(b) - left(a) - a.bbox["width"] > .035)
        # A numeric reference may fill its heading, but a wide title must
        # never displace an already distinct, right-aligned monetary cell.
        extended = (j == 2 and re.fullmatch(r"\d{1,12}", part.text)
                    and left(part) + part.bbox["width"] <= origin_end + 1e-9)
        if j < 4 and not extended and left(part) + part.bbox["width"] > edges[j] + 1e-9:
            # Only a trailing sign may straddle the divider. Its center must
            # still be on the amount side, within one glyph of that amount.
            # The neighbor check above also excludes a nearby balance.
            width = part.bbox["width"]
            require(j == 3 and part.text in ("+", "-", "−") and len(cells[j]) == 1
                    and left(part) + width / 2 < edges[j])
            amount = cells[j][0]
            require(0 <= left(part) - left(amount) - amount.bbox["width"] <= min(width, .035))
        require(getattr(part, "text_type", None) != "HANDWRITING")
        cells[j].append(part)
    day, memo, origin, value, balance = cells
    require(len(day) == 1 and memo and (not origin or re.fullmatch(r"\d{1,12}", _text(origin))))
    return day[0].text, _text(memo), _text(origin), _amount(value), _amount(balance)


def _unsigned(parts, edges):
    values = [p for p in parts if edges[2] <= left(p) < edges[3]]
    if (len(values) == 1 and getattr(values[0], "text_type", None) == "PRINTED"
            and re.fullmatch(NUMBER, values[0].text)):
        return values[0]
    return None


def parse_history_grid(extraction, *, pdf_bytes=None):
    """Consume every physical row once, including positions that do not affect cash."""
    blocks = []
    identity = None
    document = None
    visual = []
    budget = OutlineBudget()
    require([page.page_number for page in extraction.pages] == list(range(1, len(extraction.pages)+1)))
    for page in extraction.pages:
        bands = list(_bands(page))
        header = _heading(bands)
        index, edges, period, account = header.index, header.edges, header.period, header.account
        require(identity is None or account == identity)
        identity = account
        require(document is None or (blocks[0].layout == header.layout and header.document == document))
        document = header.document
        visual.append(f"Agência: {account[0]} Conta: {account[1]}\n" + "\n".join(_text(parts) for _, parts in bands))
        targets = {i: word for i, (_, parts) in enumerate(bands) if i > index
                   and (word := _unsigned(parts, edges)) is not None}
        marks = terminal_debits(pdf_bytes, extraction, page.page_number, list(targets.values()), edges[3], budget)
        # A prior page's closing cannot certify an empty continuation.
        page_has_cash = False
        for row_index, (band, parts) in enumerate(bands[index+1:], index+1):
            if _ISSUE.fullmatch(upper(_text(parts))):
                require(page_has_cash and blocks[-1].closing is not None and row_index == len(bands)-1)
                continue
            if upper(_text(parts)) == upper(_text(bands[index][1])):
                require([left(p) for p in parts] == [left(p) for p in bands[index][1]])
                continue
            token, memo, origin, value, balance = _cells(parts, edges, header.origin_end)
            date = posting_date(token, period)
            label = upper(memo)
            if label == "SALDO INICIAL":
                require(value is None and balance is not None and not origin)
                require(not blocks or blocks[-1].closing is not None)
                blocks.append(VerifiedStatement([], header.layout, balance, None,
                              balances_are_printed=True, document_period=tuple(map(str, period))))
                cash = balance
                last_date = date
            else:
                require(blocks and blocks[-1].document_period == tuple(map(str, period)))
                block = blocks[-1]
                position = position_role(label) if value is None or label.startswith("SALDO") else None
                refs = tuple((page.page_number, line.line_index) for line in band)
                require(block.closing is None or (page_has_cash and position and date == last_date))
                require(last_date <= date)
                last_date = date
                if label in ("SALDO FINAL", "SALDO DO DIA") or position:
                    require(value is None and balance is not None and not origin)
                    if position:
                        observe(block, *position, date, balance, refs)
                        continue
                    if label == "SALDO FINAL":
                        block.closing, block.closing_date = balance, date
                else:
                    require(value is not None and not re.match(r"^(?:SALDO|TOTAL)\b", label))
                    include_posting(memo, ())
                    regions = evidence_regions(page.page_number, parts)
                    if (row_index in targets and (mark := marks.get(targets[row_index].id))
                            and all(left(p) - mark.left - mark.width > .035 for p in parts if left(p) >= edges[3])):
                        value = -value
                        regions.append(mark)
                        block.printed_terminal_debits += 1
                    cash += value
                    block.rows.append(build_parsed_transaction(
                        date=date, description=memo, amount=float(value), source_page=page.page_number,
                        external_reference_id=origin if document and origin else None,
                        source_line=band[0].line_index, running_balance=float(balance) if balance is not None else None,
                        source_line_refs=refs, source_regions=regions, has_explicit_amount_sign=True,
                    ))
                if balance is not None:
                    block.printed_balance_checks += 1
                    if cash != balance:
                        financial_mismatch("O saldo impresso não confere com as movimentações. Confira os valores e sinais.")
                        block.validation_failed = True
                    if block.validation_failed:
                        block.closing_date = None
            page_has_cash = True
        require(page_has_cash)
    require(blocks and blocks[-1].closing is not None and all(b.rows for b in blocks))
    result = blocks[0] if len(blocks) == 1 else VerifiedStatement(
        [], blocks[0].layout, None, None, blocks=[(b, b.document_period) for b in blocks])
    result.visual_text = "\n".join(visual)
    result.visual_pages = tuple(visual)
    return result
