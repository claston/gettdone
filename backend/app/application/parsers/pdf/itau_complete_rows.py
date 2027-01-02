"""Original cell geometry for the complete Itaú web statement."""
import re
from contextlib import closing
from dataclasses import dataclass, replace
from decimal import Decimal
from statistics import median

from app.application.document_extraction_models import ExtractedWord
from app.application.monetary_trace import observe
from app.application.normalization.canonical_metrics import build_canonical_quality_metrics
from app.application.normalization.pdf_text_rules import should_ignore_line
from app.application.normalization.text import normalize_description_text
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.native_table_source import native_header_columns, read_native_table_source
from app.application.parsers.pdf.native_unicred_grid import _PDFIUM_LOCK
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, day, fail, money
from app.application.source_regions import evidence_regions

_KEYS = ("DATA", "LANCAMENTOS", "RAZAO SOCIAL", "CNPJ/CPF", "VALOR (R$)", "SALDO (R$)")
_CONTROLS = {"SALDO ANTERIOR", "SALDO MOVIMENTACAO CONTA", "SALDO TOTAL DISPONIVEL DIA", "SALDO APLIC. AUT.", "SDO APLIC AUT MAIS AP"}
TERMINAL = "SALDO EM CONTA CORRENTE"


def _center(item):
    return item.bbox["top"] + item.bbox["height"] / 2


def _page_counter(line):
    return (line.bbox and line.bbox["top"] > .9 and line.bbox["left"] > .7
            and re.fullmatch(r"(?:(?:PAGINA|FOLHA)\s+)?\d+\s*(?:/|DE)\s*\d+", upper(line.text)))


def _rules(raw):
    """Cell borders can be separate paths, one for each column."""
    import pypdfium2 as pdfium

    result = []
    with _PDFIUM_LOCK, pdfium.PdfDocument(raw) as document:
        for index in range(len(document)):
            with closing(document[index]) as page:
                width, height = page.get_size()
                levels = {}
                for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_PATH]):
                    left, bottom, right, top = obj.get_bounds()
                    if right-left > width*.01 and top-bottom < height*.003:
                        level = round(1-(top+bottom)/2/height, 3)
                        levels.setdefault(level, []).append((left/width, right/width))
                # Require horizontal coverage of the date, history and financial
                # columns, not a short underline in a counterparty's history.
                result.append(sorted(y for y, spans in levels.items()
                    if min(left for left, _ in spans) < .12 and max(right for _, right in spans) > .90
                    and sum(right-left for left, right in set(spans)) > .75))
    return result


def _fields(words, columns):
    boundaries = [columns["LANCAMENTOS"]-.004, columns["RAZAO SOCIAL"]-.004,
                  columns["CNPJ/CPF"]-.004, columns["VALOR (R$)"]-.03,
                  (columns["VALOR (R$)"]+columns["SALDO (R$)"])/2]
    groups = [[] for _ in range(6)]
    rows = []
    tolerance = median(word.bbox["height"] for word in words)*.35 if words else 0
    for word in sorted(words, key=_center):
        if not rows or abs(rows[-1][0]-_center(word)) > tolerance:
            rows.append((_center(word), []))
        rows[-1][1].append(word)
    for _, row in rows:
        for word in sorted(row, key=lambda word: word.bbox["left"]):
            groups[sum(word.bbox["left"] >= boundary for boundary in boundaries)].append(word.text)
    return [" ".join(group) for group in groups]


def _table_body(page):
    summaries = [line for line in page.lines if upper(line.text) == "SALDO DA CONTA CORRENTE"]
    stops = [line.bbox["top"] for line in summaries]
    stops += [line.bbox["top"] for line in page.lines
              if upper(line.text).startswith(("AVISO:", "ATUALIZADO EM", "EM CASO DE DUVIDAS"))]
    stop = min(stops, default=1)
    # A summary on this same page has its own Valor/Saldo headings. Locate
    # movement columns only inside the table, preserving the original IDs.
    table_page = replace(page,
        lines=[line for line in page.lines if line.bbox and _center(line) < stop],
        words=[word for word in page.words if word.bbox and _center(word) < stop])
    header = native_header_columns(table_page, _KEYS)
    counters = {identifier for line in page.lines if _page_counter(line) for identifier in line.word_ids}
    words = [word for word in page.words if word.bbox and _center(word) < stop and word.id not in counters]
    if header:
        headings = [word for word in words if upper(word.text) == "DATA"
                    and abs(word.bbox["left"]-header["DATA"]) < .004]
        low = max(_center(word) for word in headings) + .004
    else:
        low = 0
    words = [word for word in words if _center(word) > low]
    return summaries, stop, header, low, words


def _date_anchors(words, columns):
    if not columns:
        fail("A tabela Itaú está sem cabeçalho de colunas confirmado.")
    return sorted((word for word in words if word.bbox["left"] < columns["LANCAMENTOS"]-.004
                   and re.fullmatch(DATE, word.text)), key=_center)


def read_itau_complete_rows(raw, source):
    rules = _rules(raw)
    records, columns, pending, finished = [], None, [], False
    for page in source.pages:
        if finished and page.lines:
            fail("Há outra página após o encerramento do extrato Itaú.")
        summaries, stop, header, low, words = _table_body(page)
        if header:
            if pending:
                fail("Um histórico Itaú entre páginas está sem movimento associado.")
            columns = header
        dates = _date_anchors(words, columns)
        if any(word.bbox["left"] < columns["LANCAMENTOS"]-.004
               and re.match(r"\d{2}/", word.text) and not re.fullmatch(DATE, word.text) for word in words):
            fail("Uma data Itaú está ilegível na página de continuação.")
        used = set()
        for index, anchor in enumerate(dates):
            y = _center(anchor)
            above = [cut for cut in rules[page.page_number-1] if low < cut < y]
            below = [cut for cut in rules[page.page_number-1] if y < cut < stop]
            top = max(above) if above else (_center(dates[index-1])+y)/2 if index else low
            bottom = min(below) if below else (y+_center(dates[index+1]))/2 if index+1 < len(dates) else stop
            band = [word for word in words if top < _center(word) < bottom]
            if any(word.id in used for word in band):
                fail("As linhas da tabela Itaú se sobrepõem.")
            used.update(word.id for word in band)
            fields = _fields(band, columns)
            if fields[0] != anchor.text:
                fail("Uma data Itaú não pode ser associada à sua linha.")
            if pending:
                if index or header or fields[4] == fields[5] == "":
                    fail("Um histórico Itaú entre páginas não pode ser associado.")
                for field in range(1, 4):
                    fields[field] = " ".join([*(part[field] for _, _, part in pending), fields[field]]).strip()
            # The same text in a movement's history does not turn Valor into Saldo.
            terminal = upper(fields[1]) == TERMINAL and bool(fields[5])
            if terminal and (pending or fields[2] or fields[3]):
                fail("Não foi possível distinguir o saldo final de um lançamento Itaú.")
            control = terminal or upper(fields[1]) in _CONTROLS
            token = fields[5] if control else fields[4]
            if not fields[1] or (fields[4] if control else fields[5]) or not re.fullmatch(rf"[+-]?\s*{NUMBER}", token):
                fail("Uma linha Itaú está sem descrição, valor ou saldo inequívoco na coluna impressa.")
            refs = [(page.page_number, line.line_index) for line in page.lines
                    if set(line.word_ids) & {word.id for word in band}]
            regions = evidence_regions(page.page_number, band)
            for previous_page, previous_words, _ in pending:
                refs.extend((previous_page.page_number, line.line_index) for line in previous_page.lines
                            if set(line.word_ids) & {word.id for word in previous_words})
                regions.extend(evidence_regions(previous_page.page_number, previous_words))
            pending = []
            label = "SALDO APLIC. AUT." if upper(fields[1]) == "SDO APLIC AUT MAIS AP" else upper(fields[1])
            records.append({"date": day(anchor.text), "label": label, "fields": fields[1:4],
                            "control": control, "value": money(token.replace(" ", "")),
                            "page": page.page_number, "line": refs[0][1], "refs": refs, "regions": regions})
        leftovers = [word for word in words if word.id not in used]
        if leftovers and (dates or header or not summaries):
            # A ruled row may start at the bottom of a page and receive its date
            # and amount on the next. Only history columns can be carried.
            last_close = min((cut for cut in rules[page.page_number-1]
                              if dates and cut > _center(dates[-1])), default=None)
            tail = [word for word in leftovers if last_close is not None and _center(word) > last_close]
            fields = _fields(tail, columns)
            if tail and not fields[0] and not fields[4] and not fields[5] and len(tail) == len(leftovers):
                pending.append((page, tail, fields))
            else:
                fail("Há dados Itaú sem data ou movimento associado em uma página de continuação.")
        if summaries:
            if pending:
                fail("O último histórico Itaú está sem movimento associado.")
            finished = True
    if pending or not records:
        fail("A tabela completa Itaú não pôde ser delimitada.")
    return records, finished


def _is_heading(text):
    label = normalize_description_text(text)
    return (should_ignore_line(upper(text)) or upper(text).rstrip(":") in _KEYS or label in _CONTROLS
            or label.startswith(("LANCAMENTOS ", "SALDO ", "TOTAL ", "EXTRATO ", "LIMITE DA CONTA",
                                 "AGENCIA ", "PAGINA ", "INFORMACOES ADICIONAIS"))
            or re.match(r"^(?:DEBITOS|CREDITOS|PAGAMENTOS|TRANSFERENCIAS) (?:AGENDAD|FUTUR)", label))


@dataclass(frozen=True)
class _Posting:
    date: str
    amount: Decimal
    description: str
    words: list[ExtractedWord]
    ambiguous: bool
    text_cells: tuple[str, ...] = ()

    def preserves_anchor(self, description):
        # The selected text must remain in order and every nonempty text
        # column must have a witness in it, even for a centered pair.
        original = iter(description.split())
        expected = next(original, None)
        for cell in self.text_cells:
            matched = False
            for token in cell.split():
                if token == expected:
                    matched = True
                    expected = next(original, None)
            if not matched:
                return False
        return expected is None


def _posting_cells(words, columns, dates, cuts, headings):
    """One page only. Printed rules override distance. Controls also bound rows."""
    for i, anchor in enumerate(dates):
        y, em = _center(anchor), anchor.bbox["height"]
        previous = _center(dates[i-1]) if i else 0
        following = _center(dates[i+1]) if i+1 < len(dates) else 1
        top = max((c for c in cuts if previous < c < y), default=None)
        bottom = min((c for c in cuts if y < c < following), default=None)
        # At most one adjacent line on either side. A rule can split two
        # overlapping neighborhoods. Proximity alone cannot break a tie.
        band = [w for w in words if abs(_center(w)-y) <= 1.5*em
                and (top or previous) < _center(w) < (bottom or following)]
        core = [w for w in band if abs(_center(w)-y) <= .35*em]
        date, _, _, reference, amount, balance = _fields(core, columns)
        if not amount or balance:
            continue
        if date != anchor.text or not re.fullmatch(rf"[+-]?\s*{NUMBER}", amount):
            return
        detached = [w for w in band if abs(_center(w)-y) > .35*em]
        key = "-".join(reversed(date.split("/"))), money(amount.replace(" ", ""))
        if not detached:
            yield _Posting(*key, "", [], False)
            continue
        fields = _fields(band, columns)
        ambiguous = any(w.id in headings
                        or (i and top is None and _center(w)-previous <= 1.5*dates[i-1].bbox["height"])
                        or (i+1 < len(dates) and bottom is None and following-_center(w) <= 1.5*dates[i+1].bbox["height"])
                        for w in detached)
        # Wrapped pairs may straddle the anchor at half-line offsets.
        # Never fill an empty column with a detached line or change a document.
        _, memo, party, *_ = _fields([w for w in band if abs(_center(w)-y) <= .65*em], columns)
        ambiguous |= fields[0] != date or fields[3:] != [reference, amount, balance]
        ambiguous |= bool((fields[1] and not memo) or (fields[2] and not party))
        ambiguous |= len(re.findall(r"\bDOC\b", upper(fields[1]))) > 1
        text = " ".join(filter(None, fields[1:4]))
        # Even a label formed across cells must not turn a movement into
        # balance metadata downstream (including adjoining glyphs).
        ambiguous |= "SALDO" in normalize_description_text(text)
        yield _Posting(*key, text, band, ambiguous, tuple(filter(None, fields[1:4])))


def complete_posting_histories(raw, result):
    """Enrich only an already selected native ledger, before normalization and S2."""
    rows = list(result.canonical_transactions or ())
    if not rows or len(rows) != len(result.transactions):
        return result
    source = read_native_table_source(raw, allow_margin_rule=True)
    # Both native text readers omit empty pages. Restore physical indices only
    # when every gap is independently verified empty by the coordinate reader.
    texts = result.source_page_texts or ()
    physical = [p.page_number for p in source.pages if p.words]
    if len(physical) != len(texts) or any(row.source_page not in range(1, len(texts)+1) for row in rows):
        return replace(result, parse_metrics={**result.parse_metrics, "export_recommendation": "review_recommended"})
    if len(texts) != len(source.pages):
        rows = [replace(row, source_page=physical[row.source_page-1]) for row in rows]
        by_page = dict(zip(physical, texts, strict=True))
        result = replace(result, source_page_texts=tuple(by_page.get(p.page_number, "") for p in source.pages),
                         parse_metrics={**result.parse_metrics, "page_count": len(source.pages)})
    rules = _rules(raw)
    transactions = list(result.transactions)
    columns = None
    review = False
    for page in source.pages:
        summaries, _, header, _, words = _table_body(page)
        columns = header or columns
        indices = [i for i, row in enumerate(rows) if row.source_page == page.page_number]
        if not columns or not indices:
            if summaries:
                break
            continue
        dates = _date_anchors(words, columns)
        headings = {key for line in page.lines if _is_heading(line.text) for key in line.word_ids}
        postings = list(_posting_cells(words, columns, dates, rules[page.page_number-1], headings))
        # A dated terminal label can be a genuine memo in Valor. Require
        # positive evidence there, even when a displaced Saldo misses the row.
        balance_dates = {rows[i].date for i in indices if upper(rows[i].description) == TERMINAL}
        if balance_dates:
            selected = [(rows[i].date, Decimal(str(rows[i].amount))) for i in indices if rows[i].date in balance_dates]
            printed = [(p.date, p.amount) for p in postings if p.date in balance_dates]
            if selected != printed:
                observe("position_or_posting", veto=True, page=page.page_number)
                fail("Não foi possível distinguir o saldo da conta de um lançamento. Confira as colunas Valor e Saldo no extrato.")
        # No lookup by value. Repeated entries must match in physical order.
        if [(rows[i].date, Decimal(str(rows[i].amount))) for i in indices] == [(p.date, p.amount) for p in postings]:
            for i, posting in zip(indices, postings, strict=True):
                if not posting.words:
                    continue
                row = rows[i]
                if posting.ambiguous or not posting.preserves_anchor(row.description):
                    rows[i] = replace(row, warnings=[*row.warnings, "manual_review_recommended"])
                    review = True
                elif posting.description != row.description:
                    regions = evidence_regions(page.page_number, posting.words)
                    rows[i] = replace(row, description=posting.description, source_regions=regions)
                    transactions[i] = replace(transactions[i], description=posting.description)
        else:
            review = True
        if summaries:
            break
    metrics = dict(result.parse_metrics)
    if review:
        metrics.update(build_canonical_quality_metrics(rows), export_recommendation="review_recommended")
    return replace(result, transactions=transactions, canonical_transactions=rows, parse_metrics=metrics)
