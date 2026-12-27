"""Bind independent postings to a printed day, before generic reader selection."""
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.pdf_amount_tokens import find_amount_tokens
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import is_date_only_row, match_tabular_date_prefix
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.layout_specific.contract import LayoutSpecificParseResult
from app.application.parsers.pdf.layout_specific.shared import build_parsed_transaction
from app.application.parsers.pdf.models import _PdfLine
from app.application.parsers.pdf.page_footers import page_footer_indexes
from app.application.parsers.pdf.statement_columns import checked_value, directional_value, printed_sign
from app.application.parsers.pdf.statement_year import DAILY_TITLE, SAVINGS_TITLE

_GRID = re.compile(r"DATA (LANCAMENTO|HISTORICO|DESCRICAO)( DOCUMENTO)? VALOR SALDO")
_CHECKING = re.compile(r"EXTRATO (?:DE )?CONTA CORRENTE")
_INCOME = re.compile(r"(?:JUROS|BONUS|RENDIMENTOS?|ATUALIZACAO MONETARIA|CORRECAO MONETARIA)\b")
# A potential amount does not prove an effective credit. A free suffix can
# reverse its role or describe an event that has not happened yet.
_POSTED_INCOME = re.compile(
    r"(?:JUROS|BONUS(?: ESPECIAL)?|RENDIMENTOS?(?: DA POUPANCA)?|(?:ATUALIZACAO|CORRECAO) MONETARIA)"
    r"(?: (?:APLICAD[OA]S?|CREDITAD[OA]S?|EFETIVAD[OA]S?|ATE \d{1,2}/\d{1,2}/(?:\d{2}|\d{4})))?"
)
_CREDIT = re.compile(r"(?:PIX RECEBIDO|TED RECEBIDA|DEPOSITO|RESGATE)\b")
_DEBIT = re.compile(r"(?:SAQUE|APLICACAO|PIX ENVIADO|TARIFA|PAGAMENTO)\b")
_SECTION = re.compile(r"^(?:SIMULACOES|SIMULACAO|POSICAO PATRIMONIAL|INFORMACOES COMPLEMENTARES|"
                      r"(?:LANCAMENTOS|MOVIMENTACOES) (?:FUTUR[OA]S|PENDENTES|AGENDAD[OA]S))\b")
_ACCOUNT = re.compile(r"\bCONTA(?: (?:DE )?(?:CORRENTE|POUPANCA))?\s*[:.]?\s*([\d.-]+)\b")
_BRANCH = re.compile(r"^AGENCIA\s*[:.]?\s*([\d.-]+)\b")
_TOTAL = re.compile(r"SALDO (?:TOTAL|ANTERIOR|INICIAL|FINAL|DO DIA)")
_PARTIAL = re.compile(r"SALDO PARCIAL (.+)")


def _hold():
    raise PdfFinancialValidationError(
        "Não foi possível confirmar todos os lançamentos do extrato. Confira as datas, os valores e os saldos de cada dia.")


def _header(text):
    return _GRID.fullmatch(upper(text).replace(" (R$)", ""))


def _body(label):
    prefix = match_tabular_date_prefix(label)
    return prefix["rest"].strip() if prefix else label


def _candidate(label):
    return bool(find_amount_tokens(label) and (_INCOME.match(label) or is_savings_information(_body(label))))


def is_savings_information(label: str) -> bool:
    return bool(re.match(r"(?:SIMULACAO|POSICAO PATRIMONIAL|PROJECAO|INFORME DE RENDIMENTOS)\b", label)
                or re.match(r"(?:JUROS|RENDIMENTOS?|BONUS(?: ESPECIAL)?|(?:ATUALIZACAO|CORRECAO) MONETARIA) "
                            r"(?:ESTIMAD[OA]S?|PROJETAD[OA]S?|SIMULAD[OA]S?|PREVIST[OA]S?)\b", label))


def check_component_accounts(pages):
    """Check the whole ledger before a period split can hide a change of owner."""
    if not any("poupan" in page.lower() for page in pages):
        return
    labels = [upper(t) for page in pages for t in page.splitlines()]
    if not any(SAVINGS_TITLE.match(t) for t in labels) or not any(
            DAILY_TITLE.fullmatch(t) or _candidate(t) for t in labels):
        return
    for pattern in (_ACCOUNT, _BRANCH):
        if len({m[1] for t in labels if not match_tabular_date_prefix(t) and (m := pattern.search(t))}) > 1:
            _hold()
    if any(_CHECKING.match(t) or t.startswith("CONTA CORRENTE") for t in labels):
        _hold()


def native_component_pages(raw, pages):
    """Read native cells in visual order. A balance can never fill an empty value cell."""
    if not any("valor" in page.lower() for page in pages):
        return pages
    labels = [upper(t) for p in pages for t in p.splitlines()]
    checking = any(_CHECKING.fullmatch(t) for t in labels)
    if not checking and not any(SAVINGS_TITLE.match(t) for t in labels):
        return pages
    # Require the vocabulary of the supported grid even when the content
    # stream lists columns in reverse order. Rate/debit/credit tables are distinct.
    words = set(" ".join(labels).split())
    if not {"DATA", "VALOR"} <= words or not words.intersection({"HISTORICO", "DESCRICAO", "LANCAMENTO"}):
        return pages
    if not any(DAILY_TITLE.fullmatch(t) or _INCOME.match(_body(t)) or _candidate(t) for t in labels):
        return pages
    from app.application.parsers.pdf.native_table_source import read_native_table_source

    source = read_native_table_source(raw, preserve_text_objects=True)
    result = []
    for original, page in zip(pages, source.pages, strict=True):
        rows = []
        for fragment in page.lines:
            if not rows or abs(fragment.bbox["top"] - rows[-1][0].bbox["top"]) > fragment.bbox["height"] * .35:
                rows.append([])
            rows[-1].append(fragment)
        texts = [" ".join(cell.text for cell in row) for row in rows]
        if not any(_header(t) or (checking and upper(t) == "DATA HISTORICO VALOR") for t in texts):
            result.append(original)
            continue
        columns = None
        for text, row in zip(texts, rows, strict=True):
            grid = _header(text)
            if grid or (checking and upper(text) == "DATA HISTORICO VALOR"):
                columns = None
                if grid and grid[2] and len(row) == 1:
                    # Without separate cells a narrative suffix is not a reference.
                    _hold()
                if len(row) > 1:
                    keys = (["DATA", grid[1], *(["DOCUMENTO"] if grid[2] else []), "VALOR", "SALDO"]
                            if grid else ["DATA", "HISTORICO", "VALOR"])
                    if [upper(c.text).replace(" (R$)", "") for c in row] != keys:
                        _hold()
                    columns = {key: cell.bbox["left"] for key, cell in zip(keys, row, strict=True)}
                continue
            if not find_amount_tokens(text):
                continue
            if not columns:
                if len(row) != 1:
                    _hold()
                continue
            fields = {key: [] for key in columns}
            for cell in row:
                left = cell.bbox["left"]
                matches = [key for key, x in columns.items() if x <= left + .002]
                if not matches or any(left + .002 < x < left + cell.bbox["width"] for x in columns.values()):
                    _hold()
                fields[matches[-1]].append(cell.text)
            prefix = match_tabular_date_prefix(text)
            label = upper(prefix["rest"] if prefix else text)
            if bool(prefix) != bool(fields["DATA"]):
                _hold()
            if label.startswith("SALDO "):
                if fields["VALOR"] or not fields.get("SALDO"):
                    _hold()
            elif not fields["VALOR"] or ("DOCUMENTO" in fields and len(fields["DOCUMENTO"]) != 1):
                _hold()
            for key in ("VALOR", "SALDO"):
                if fields.get(key):
                    checked_value(" ".join(fields[key]), page.page_number)
            if "DOCUMENTO" in fields and fields["DOCUMENTO"]:
                if len(fields["DOCUMENTO"][0].split()) != 1:
                    _hold()
            if len(find_amount_tokens(text)) != bool(fields["VALOR"]) + bool(fields.get("SALDO")):
                _hold()
        result.append("\n".join(texts))
    return result


@dataclass
class _Interval:
    opening: Decimal | None = None
    net: Decimal = Decimal(0)
    postings: int = 0
    parts: dict[str, Decimal] = field(default_factory=dict)
    day: str | None = None
    anchored: bool = False

    def close(self, total):
        if self.postings and (self.opening is None or self.opening + self.net != total):
            _hold()
        if self.parts and (len(self.parts) < 2 or sum(self.parts.values()) != total):
            _hold()
        if self.day and not self.postings:
            _hold()
        if not self.postings and self.opening is not None and total != self.opening:
            _hold()
        return _Interval(opening=total)

    def complete(self):
        if self.parts or self.postings or self.day:
            _hold()


def _day(token, line):
    if line.statement_year is None:
        _hold()
    return parse_row_date(token, fallback_year=line.statement_year)


def _posting(line, day, memo, raw, ref=None):
    label = upper(memo)
    if re.search(r"\b(?:CANCELAD[OA]|AGENDAD[OA]|PENDENTE|FUTUR[OA]|ESTIMAD[OA]|PREVIST[OA]|SIMULAD[OA]|PROJETAD[OA])S?\b", label):
        _hold()
    if _DEBIT.match(label):
        amount = directional_value(raw, "debit", line.page_number)
    elif _POSTED_INCOME.fullmatch(label) or _CREDIT.match(label):
        amount = directional_value(raw, "credit", line.page_number)
    else:
        _hold()
    return build_parsed_transaction(date=day, description=memo, amount=amount, external_reference_id=ref,
                                    source_page=line.page_number, source_line=line.line_number,
                                    has_explicit_amount_sign=printed_sign(raw))


def _fields(text, page, document=False):
    values = find_amount_tokens(text)
    if not values or len(values) > 2 or text[values[-1].end:].strip():
        _hold()
    if len(values) == 2 and text[values[0].end:values[1].start].strip():
        _hold()
    memo = text[:values[0].start].strip()
    ref = None
    if document:
        memo, _, ref = memo.rpartition(" ")
        if not memo or not re.fullmatch(r"[\w.-]+", ref):
            _hold()
    balance = Decimal(str(checked_value(values[1].value, page))) if len(values) == 2 else None
    return memo, values[0].value, ref, balance


def _checking(lines):
    """A single-value table with a bounded, contiguous interest breakdown."""
    if not any(_CHECKING.fullmatch(upper(line.text)) for line in lines):
        return None
    header = next((i for i, line in enumerate(lines) if upper(line.text) == "DATA HISTORICO VALOR"), None)
    if header is None or not any(_candidate(upper(line.text)) for line in lines[header+1:]):
        return None
    if any(find_amount_tokens(line.text) or _SECTION.match(upper(line.text)) for line in lines[:header]):
        _hold()
    rows = []
    anchor = None
    continued = False
    for line in lines[header+1:]:
        if line.page_number != lines[header].page_number:
            _hold()
        prefix = match_tabular_date_prefix(line.text)
        if is_savings_information(_body(upper(line.text))) and find_amount_tokens(line.text):
            if continued or len(find_amount_tokens(line.text)) != 1:
                _hold()
            anchor = None
            continue
        memo, raw, _, balance = _fields(prefix["rest"] if prefix else line.text, line.page_number)
        if balance is not None:
            _hold()
        if prefix:
            day = _day(prefix["date"], line)
            if continued and abs((date.fromisoformat(day) - date.fromisoformat(anchor)).days) != 1:
                _hold()
            anchor = day if _POSTED_INCOME.fullmatch(upper(memo)) else None
            continued = False
        elif anchor and _POSTED_INCOME.fullmatch(upper(memo)):
            day = anchor
            continued = True
        else:
            _hold()
        rows.append(_posting(line, day, memo, raw))
    if continued or not rows:
        _hold()
    return LayoutSpecificParseResult(rows, "daily_components", "bounded_single_value_group")


def component_ledger(lines: list[_PdfLine], *, native: bool) -> LayoutSpecificParseResult | None:
    if not any("poupan" in line.text.lower() or "conta corrente" in line.text.lower() for line in lines):
        return None
    footers = page_footer_indexes(lines)
    lines = [line for i, line in enumerate(lines) if i not in footers]
    labels = [upper(line.text) for line in lines]
    if not any(SAVINGS_TITLE.match(t) for t in labels):
        return _checking(lines)
    if not any(_header(t) for t in labels):
        return None
    # Leave ordinary tables without daily groups or income controls alone.
    if not any(t.startswith("LANCAMENTOS DO DIA ") or _SECTION.match(t) or _candidate(t) for t in labels) and not (
            sum(t.startswith("SALDO TOTAL ") for t in labels) >= 2 and any(_INCOME.match(_body(t)) for t in labels)):
        return None
    check_component_accounts(labels)
    interval = _Interval()
    checked = set()
    rows = []
    grid = page = None
    needs_opening = True
    for line, label in zip(lines, labels, strict=True):
        if line.page_number != page:
            interval.complete()
            grid = None
            page = line.page_number
        if head := _header(label):
            interval.complete()
            if head[2] and not native:
                _hold()
            grid = head
            # A preceding close can check this grid's opening but cannot supply it.
            needs_opening = True
            continue
        if title := DAILY_TITLE.fullmatch(label):
            if not grid or interval.day or interval.postings:
                _hold()
            interval.day = _day(title[1], line)
            continue
        if is_date_only_row(label):
            if not grid or interval.day or interval.postings:
                _hold()
            interval.day = _day(label, line)
            interval.anchored = True
            continue
        prefix = match_tabular_date_prefix(line.text)
        text = prefix["rest"].strip() if prefix else line.text
        if _SECTION.match(upper(text)) and not find_amount_tokens(text):
            _hold()
        if is_savings_information(upper(text)):
            if len(find_amount_tokens(text)) != 1:
                _hold()
            checked.add((page, line.line_number))
            interval.anchored = False
            continue
        if not find_amount_tokens(text):
            interval.complete()
            grid = None
            continue
        if not grid:
            _hold()
        control = upper(text).startswith("SALDO ")
        memo, raw, ref, balance = _fields(text, page, bool(grid[2]) and not control)
        name = upper(memo)
        value = Decimal(str(checked_value(raw, page)))
        if control:
            if prefix and interval.day and parse_row_date(prefix["date"], fallback_year=int(interval.day[:4])) != interval.day:
                _hold()
            if balance is not None:
                _hold()
            if _TOTAL.fullmatch(name):
                if interval.postings and name in {"SALDO ANTERIOR", "SALDO INICIAL"}:
                    _hold()
                if not interval.postings and name in {"SALDO FINAL", "SALDO DO DIA"}:
                    _hold()
                interval = interval.close(value)
                needs_opening = False
            elif partial := _PARTIAL.fullmatch(name):
                if partial[1] in interval.parts:
                    _hold()
                interval.parts[partial[1]] = value
            else:
                _hold()
            continue
        if interval.parts or needs_opening or interval.opening is None:
            _hold()
        if prefix:
            day = _day(prefix["date"], line)
            if interval.day and interval.day != day:
                _hold()
            interval.anchored = True
        elif interval.day and interval.anchored:
            day = interval.day
            if not value:
                if balance is not None and interval.opening + interval.net != balance:
                    _hold()
                if not _POSTED_INCOME.fullmatch(name):
                    _hold()
                checked.add((page, line.line_number))
                continue
        else:
            _hold()
        posting = _posting(line, day, memo, raw, ref)
        interval.net += Decimal(str(posting.transaction.amount))
        interval.postings += 1
        if balance is not None and interval.opening + interval.net != balance:
            _hold()
        rows.append(posting)
    interval.complete()
    if not rows:
        _hold()
    return LayoutSpecificParseResult(rows, "daily_components", "printed_daily_group_and_interval_controls",
                                     checked_nonpostings=frozenset(checked))
