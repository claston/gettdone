"""Evidence for non-posting rows on a separate, terminal Sicoob table."""
import re
from collections import Counter

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.native_table_source import split_native_columns
from app.application.parsers.pdf.row_geometry import nearest_row
from app.application.parsers.pdf.verified_statements import NUMBER, fail

_FUTURE = "LANCAMENTOS FUTUROS"
_ISSUED = re.compile(r"\d{2}/\d{2}/\d{2}(?:\d{2})?,? \d{2}:\d{2}")
_DAY = re.compile(r"\d{2}/\d{2}(?:/\d{4})?")
_ACCOUNT = r"(?:CONTA(?: CORRENTE)?|C/?C)"
_AGENCY = r"(?:AGENCIA|AG\.?)"
_COOPERATIVE = r"(?:COOPERATIVA|COOP\.?)"
_BRANCH = rf"(?:{_AGENCY}|{_COOPERATIVE})"
_BOUNDARY = re.compile(rf"^(?:LANCAMENTOS?\b|EXTRATO\b|HISTORICO DE MOVIMENTACAO|(?:{_ACCOUNT}|{_BRANCH})\s*:)")
_SUMMARY = re.compile(
    r"(?:SALDO (?:EM CONTA|EM RDC AUTOMATICO|DISPONIVEL|BLOQUEADO \((?:CHEQUES|JUDICIAL)\))"
    r"|CHEQUE ESPECIAL CONTRATADO|(?:JUROS VENCIDOS|TARIFAS VENCIDAS) [A-Z]+"
    r"|PREVISAO (?:IOF|ENCARGOS|TARIFAS)|TAXA CHEQUE ESPECIAL|CUSTO EFETIVO TOTAL \(A\.[AM]\.\)):?"
)
_HEADER = ("DATA", "DOCUMENTO", "HISTORICO", "VALOR")


def _x(line):
    return line.bbox["left"]


def _y(line):
    return line.bbox["top"]


def _right(line):
    return _x(line) + line.bbox["width"]


def split_account(source, numbers=None, *, continued_grid=False):
    """Keep a cooperative and a bank branch distinct, including in split headers."""
    if not source or not source.pages:
        return None
    identities = set()
    incomplete = False
    for page in source.pages:
        if numbers is not None and page.page_number not in numbers:
            continue
        lines = [line for line in page.lines if line.bbox]
        start = min((_y(line) for line in lines if _x(line) < .105 and upper(line.text) == "DATA"), default=None)
        if continued_grid and start is None:
            # An untitled continuation still has the same printed day and
            # value columns. Never search a posting's memo for the owner.
            from app.application.parsers.pdf.statement_row_context import first_cash_row

            start = first_cash_row([(line, upper(line.text)) for line in lines], date_right=.105, value_left=.80)
            if start == float("inf"):
                continue
        if start is None:
            continue
        header = [line for line in lines if _y(line) < start and
                  (not continued_grid or _y(line) + line.bbox["height"] / 2 < start)]
        pair = {}
        for key, role in (("bank_branch", _AGENCY), ("cooperative", _COOPERATIVE), ("account_number", _ACCOUNT)):
            labels = [line for line in header if re.match(rf"^{role}\s*:", upper(line.text))]
            if not labels:
                continue
            message = "Há mais de uma identificação de conta no cabeçalho. Confira a agência e a conta do extrato."
            if len(labels) > 1:
                fail(message)
            label = labels[0]
            text = upper(label.text).split(":", 1)[1].strip()
            if not text:
                cells = [line for line in header if abs(_y(line) - _y(label)) < .005 and _x(line) > _right(label)]
                if len(cells) > 1:
                    fail(message)
                if not cells or _x(label) >= .22:
                    incomplete = True
                    continue
                text = upper(cells[0].text)
            match = re.match(r"(\d{1,12}(?:\.\d{3})*\s*-\s*[\dX])(?:\s*/|\s*$|\s+[A-Z])", text)
            if not match:
                # Finish checking every role on every selected page. A damaged
                # location must not hide a second account in the same header.
                incomplete = True
                continue
            pair[key] = match[1].replace(" ", "")
        if pair:
            if "account_number" not in pair or len(pair) < 2:
                incomplete = True
            identities.add(tuple(pair.items()))
    if len(identities) > 1:
        fail("O extrato apresenta contas diferentes. Confira os dados de cada conta antes de converter.")
    return dict(next(iter(identities))) if identities and not incomplete else None


def reference(parts, anchors, anchor):
    if len(parts) <= 1:
        return parts[0].text if parts else None
    message = "Há mais de uma referência possível para o lançamento. Confira a coluna Documento."
    if len(parts) != 2 or not all(re.fullmatch(r"\d+", cell.text) for cell in parts):
        fail(message)
    first, last = sorted(parts, key=_x)
    if (not 0 < _x(last) - _right(first) <= .022 or _right(last) > .21
            or abs(_y(first) - _y(last)) > .002
            or any(nearest_row(part, anchors, max_distance=.006) is not anchor for part in parts)):
        fail(message)
    # Keep the printed space, and require a separate, intact example of the
    # same format in the reference column of this table. Never join two IDs.
    return first.text + " " + last.text


def check_reference_witnesses(groups):
    for parts in groups:
        if len(parts) != 2:
            continue
        first, last = sorted(parts, key=_x)
        pattern = re.compile(r"\d{%d} \d{%d}" % (len(first.text), len(last.text)))
        if not any(len(other) == 1 and abs(_x(other[0]) - _x(first)) < .008
                   and _right(other[0]) <= .21 and pattern.fullmatch(other[0].text) for other in groups):
            fail("Não foi possível confirmar a referência de um lançamento. Confira a coluna Documento.")


def has_future_heading(page):
    return any(upper(line.text).rstrip(":") == _FUTURE and (
        not line.bbox or not any(other.bbox and abs(_y(other) - _y(line)) < .005
                                 and _x(other) < .105 and _DAY.fullmatch(other.text) for other in page.lines)
    ) for line in page.lines)


def _summary_amounts(lines, end):
    labels = set()
    for amount in lines:
        if _y(amount) < end:
            continue
        text = upper(amount.text)
        if _x(amount) < .105 and re.match(r"^\S{1,2}/\S{1,2}\b", text):
            return False
        if not re.search(NUMBER, text):
            if "R$" in text or (_x(amount) >= .8 and re.search(r"\d[.,][\dO]", text)):
                return False
            continue
        row = [line for line in lines if abs(_y(line) - _y(amount)) < .005 and line is not amount]
        if (len(row) != 1 or _x(row[0]) >= .21 or _x(amount) < .8
                or not re.fullmatch(rf"(?:R\$\s*)?{NUMBER}\s*(?:[CD]\*?|%)", upper(amount.text))):
            return False
        label = upper(row[0].text)
        if not _SUMMARY.fullmatch(label) or label.rstrip(":") in labels:
            return False
        labels.add(label.rstrip(":"))
    return "SALDO EM CONTA" in labels


def terminal_dates(page, *, future):
    """Return the multiset of original dated lines proved to be outside cash."""
    if not page or any(not line.bbox for line in page.lines):
        return Counter()
    lines = split_native_columns(page, [.105, .21, .80]).lines
    headers = [[line for line in lines if upper(line.text) == key] for key in _HEADER]
    summaries = [line for line in lines if upper(line.text) == "RESUMO"]
    if any(len(column) != 1 for column in headers) or len(summaries) != 1:
        return Counter()
    date, document, history, value = [column[0] for column in headers]
    top, end = _y(date), _y(summaries[0])
    if (not _x(date) < .105 <= _x(document) < .21 <= _x(history) < .8 <= _x(value)
            or any(abs(_y(line) - top) > .006 for line in (document, history, value))):
        return Counter()
    boundaries = [line for line in page.lines if _BOUNDARY.match(upper(line.text))]
    if future:
        if (len(boundaries) != 1 or upper(boundaries[0].text).rstrip(":") != _FUTURE
                or _y(boundaries[0]) >= top):
            return Counter()
    elif boundaries:
        return Counter()
    if not _summary_amounts(page.lines, end):
        return Counter()
    for line in page.lines:
        if _y(line) < top - .006 and not (
                _ISSUED.fullmatch(line.text.strip()) or upper(line.text).rstrip(":") in {"SICOOB", _FUTURE}
                or re.fullmatch(r"SICOOB [A-Z]+ INTERNET BANKING", upper(line.text))):
            return Counter()
    for line in lines:
        if top - .006 <= _y(line) <= top + .006 and upper(line.text) not in _HEADER:
            return Counter()
    body = [line for line in lines if top + .006 < _y(line) < end]
    anchors = [line for line in body if _x(line) < .105 and _DAY.fullmatch(line.text)]
    if not anchors:
        return Counter()
    dated = Counter()
    for line in page.lines:
        text = line.text.strip()
        if _y(line) < top and _ISSUED.fullmatch(text):
            dated[text] += 1
        elif re.match(r"\d{2}/\d{2}\b", text) and not top < _y(line) < end:
            return Counter()
        if _y(line) < top and re.search(NUMBER, text):
            return Counter()
    covered = set()
    for anchor in anchors:
        cells = [line for line in body if abs(_y(line) - _y(anchor)) < .005]
        if any(id(line) in covered for line in cells):
            return Counter()
        covered.update(map(id, cells))
        originals = [line for line in page.lines if _x(line) < .105 and abs(_y(line) - _y(anchor)) < .005
                     and line.text.strip().startswith(anchor.text)]
        if len(originals) != 1 or [line for line in cells if _x(line) < .105] != [anchor]:
            return Counter()
        dated[originals[0].text.strip()] += 1
        amounts = [line for line in cells if _x(line) >= .8]
        labels = [upper(line.text) for line in cells if .21 <= _x(line) < .8 and re.search(r"\w", line.text)]
        if len(amounts) != 1 or len(labels) != 1 or any(
                re.search(NUMBER, line.text) for line in cells if _x(line) < .8):
            return Counter()
        label = labels[0]
        if future:
            if label.startswith("SALDO") or _BOUNDARY.match(label):
                return Counter()
        elif label not in {"SALDO BLOQUEADO ANTERIOR", "SALDO ANTERIOR", "SALDO DO DIA"}:
            return Counter()
        sign = r"[CD*]" if label == "SALDO BLOQUEADO ANTERIOR" else "[CD]"
        if not re.fullmatch(rf"R\$\s*{NUMBER}\s*{sign}", upper(amounts[0].text)):
            return Counter()
    if len(covered) != len(body):
        return Counter()
    return dated


def future_count(page):
    dates = terminal_dates(page, future=True)
    if not dates:
        fail("Não foi possível separar os agendamentos dos lançamentos efetivados. Confira a seção de lançamentos futuros.")
    return sum(count for text, count in dates.items() if not _ISSUED.fullmatch(text))
