"""Timestamped entries with distinct document, payee, cash and position columns."""
import re
from dataclasses import replace
from itertools import pairwise

from app.application.normalization.money import money_float
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import unsettled_heading
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money

LAYOUT = "caixa_timestamped_positions_ocr_v1"
_HEADERS = ("DATA MOV.", "NR. DOC", "HISTORICO/COMPLEMENTO", "FAVORECIDO", "CPF/CNPJ", "VALOR", "SALDO")
_ACCOUNT = re.compile(r"(\d{4})\s*/\s*\d{3,4}\.(\d{8,20}-\d)")
_ENTRY = re.compile(rf"({DATE})\s+(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d")
_SIGNED = re.compile(rf"({NUMBER})\s*([CD])")
_CONTACT = re.compile(r"(?:ALO CAIXA|SAC CAIXA|OUVIDORIA|(?:DEFICIENTE|DEFICIENTES|PARA|ATENDIMENTO|PESSOAS?) [A-Z /]+):"
                      r"\s*[\d ]+(?:\s*\([A-Z ]+\))?")


def account_pair(source):
    # Recover the validated row by geometry, independent of OCR serialization order.
    # The field after the slash starts with the operation code, outside the account.
    if not source or not source.pages:
        return None, None, None
    pairs = [(*m.groups(), re.sub(r"\s+", "", m[0])) for cells in _grid(source.pages[0].lines)
             if len(cells) == 2 and upper(cells[0].text) == "CONTA"
             and (m := _ACCOUNT.fullmatch(cells[1].text.strip()))]
    return pairs[0] if len(pairs) == 1 else (None, None, None)


def _require(valid):
    if not valid:
        fail("Não foi possível separar os lançamentos, os documentos e os saldos da conta Caixa. "
             "Confira as colunas e os indicadores de crédito e débito no extrato.")


def _money(cell, *, opening=False):
    text = upper(cell.text)
    match = _SIGNED.fullmatch(re.sub(r"^R\$\s*", "", text) if opening else text)
    _require(match)
    value = money(match[1]) * (-1 if match[2] == "D" else 1)
    money_float(value)
    return value


def _x(cell):
    return cell.bbox["left"]


def _y(cell):
    return cell.bbox["top"] + cell.bbox["height"]/2


def _weak(page, cells):
    ids = {key for cell in cells for key in cell.word_ids}
    return any(c.confidence is not None and c.confidence < 85
               for c in [*cells, *(w for w in page.words if w.id in ids)])


def _consensus(page):
    words = {w.id: w for w in page.words}
    _require(len(words) == len(page.words))
    used = set()
    for line in page.lines:
        if not line.word_ids:
            continue
        cells = []
        for key in line.word_ids:
            word = words.get(key)
            _require(word and word.bbox and key not in used and word.page_number == line.page_number)
            used.add(key)
            _require(_x(line)-.003 <= _x(word) and _x(word)+word.bbox["width"] <= _x(line)+line.bbox["width"]+.003
                     and abs(_y(word)-_y(line)) <= line.bbox["height"]*.6)
            cells.append(word)
        merged = "".join(upper(cell.text) for cell in sorted(cells, key=_x))
        _require(re.sub(r"\s+", "", upper(line.text)) == re.sub(r"\s+", "", merged))
    _require(not any(k not in used and (re.search(NUMBER, w.text) or re.search(DATE, w.text))
                     for k, w in words.items()))


def _grid(lines):
    ordered = sorted(lines, key=lambda c: (_y(c), _x(c)))
    groups = []
    for cell in ordered:
        if not groups or _y(cell)-_y(groups[-1][0]) > .006:
            groups.append([])
        groups[-1].append(cell)
    for group in groups:
        group.sort(key=_x)
        _require(all(_x(a) < _x(b) for a, b in pairwise(group)))
    return groups


def _header(groups, page):
    titles = [i for i, row in enumerate(groups) if [upper(c.text) for c in row] == list(_HEADERS)]
    _require(len(titles) == 1)
    index = titles[0]
    _require(index >= 4 and [upper(c.text) for c in groups[index-1]] == ["LANCAMENTOS"])
    heads = groups[index]
    xs = [_x(c) for c in heads]
    _require(all(b-a > .04 for a,b in pairwise(xs)))
    prefix = groups[:index-1]
    fields = {}
    # A logo is taller than the adjacent site mark. Their top edges align,
    # even when the centers are on different baselines.
    logo = next((c for group in prefix for c in group if upper(c.text) == "CAIXA"), None)
    _require(logo is not None and prefix[0][0].bbox["top"] <= logo.bbox["top"] + .004)
    marks = [cell for group in prefix for cell in group if _x(cell) > .8
             and abs(cell.bbox["top"] - logo.bbox["top"]) < .004 and re.fullmatch("#[A-Z]+", upper(cell.text))]
    _require(len(marks) <= 1)
    for row in prefix:
        row = [cell for cell in row if cell not in marks]
        if not row:
            continue
        key = upper(row[0].text)
        _require(key not in fields)
        if key == "CAIXA":
            _require(len(row) == 1)
        elif key == "EXTRATO POR PERIODO":
            _require(len(row) == 1)
        else:
            _require(len(row) == 2 and key in {"CLIENTE", "CONTA", "DATA", "MES", "PERIODO DOS LANCAMENTOS", "SALDO ANTERIOR"})
            if key == "SALDO ANTERIOR":
                _require(abs(_x(row[1])-xs[-1]) < .02)
            else:
                _require(_x(row[1]) < xs[-2] and not re.search(NUMBER, row[1].text))
        fields[key] = row[-1]
    _require(fields.keys() >= {"CAIXA", "CONTA", "PERIODO DOS LANCAMENTOS", "SALDO ANTERIOR", "EXTRATO POR PERIODO"})
    account = _ACCOUNT.fullmatch(fields["CONTA"].text.strip())
    dates = re.fullmatch(rf"({DATE})\s+ATE\s+({DATE})", upper(fields["PERIODO DOS LANCAMENTOS"].text))
    _require(account and dates and not _weak(page, [fields["CONTA"], fields["PERIODO DOS LANCAMENTOS"]]))
    period = tuple(map(day, dates.groups()))
    _require(period[0] <= period[1])
    return xs, period, _money(fields["SALDO ANTERIOR"], opening=True), groups[index+1:]


def _positions(entries, opening):
    """Select only a direction witnessed by the opening and all daily checkpoints."""
    options = []
    for reverse, ordered in ((False, entries), (True, entries[::-1])):
        position, previous, gaps, unconfirmed = opening, None, [], []
        previous_date = None
        for row, amount, printed, current, weak in ordered:
            if row is None:
                if previous is None or position != printed:
                    break
                if current != previous_date or weak:
                    unconfirmed.append(previous)
                continue
            if position + amount != printed:
                if previous is None:
                    break
                gaps.append((previous, row))
            previous, position, previous_date = row, printed, current
        else:
            options.append((gaps, reverse, unconfirmed))
    _require(len(options) == 1)
    return options[0]


def parse_timestamped_positions(source):
    first = source.pages[0]
    labels = {upper(line.text) for line in first.lines}
    if not ({"CAIXA", "EXTRATO POR PERIODO"} <= labels and
            {"HISTORICO/COMPLEMENTO", "CPF/CNPJ", "FAVORECIDO"} <= labels):
        return None
    _require(all(c.bbox for page in source.pages for c in page.lines))
    for page in source.pages[1:]:
        _require(page.lines and all(upper(c.text) == "CAIXA" or _CONTACT.fullmatch(upper(c.text)) for c in page.lines))
    _consensus(first)
    xs, period, opening, body = _header(_grid(first.lines), first)
    rows, entries = [], []
    contact = False
    for cells in body:
        if len(cells) == 1 and _CONTACT.fullmatch(upper(cells[0].text)):
            contact = True
            continue
        _require(not contact and 5 <= len(cells) <= 7)
        slots = {}
        for cell in cells:
            candidates = [i for i,x in enumerate(xs) if abs(x-_x(cell)) < .018]
            _require(len(candidates) == 1 and candidates[0] not in slots)
            slots[candidates[0]] = cell
        _require(slots.keys() >= {0, 1, 2, 5, 6})
        anchor, ref, memo, value, balance = (slots[i] for i in (0, 1, 2, 5, 6))
        stamp = _ENTRY.fullmatch(anchor.text.strip())
        _require(stamp and ref.text.isdecimal())
        current = day(stamp[1])
        _require(period[0] <= current <= period[1])
        amount, printed = _money(value), _money(balance)
        if upper(memo.text) == "SALDO DIA":
            _require(amount == 0 and len(cells) == 5)
            entries.append((None, amount, printed, current, _weak(first, [anchor, value, balance])))
            continue
        history = cells[2:-2]
        label = " ".join(c.text.strip() for c in history)
        status = re.sub("[^A-Z0-9]+", " ", upper(memo.text)).strip()
        _require(not re.search(r"\b(?:SUBTOTAL|AGENDAD[OA]S?|AGENDAMENTO|PROGRAMAD[OA]S?|FUTUR[OA]S?|"
                               r"PENDENTES?|PREVIST[OA]S?|RECUSAD[OA]|CANCELAD[OA]|NAO \w+|"
                               r"EM (?:PROCESSAMENTO|ANALISE|APROVACAO)|A (?:CONFIRMAR|EFETIVAR))\b", status))
        _require(amount and re.search("[A-Z]", status) and not unsettled_heading(label)
                 and not re.match(r"^(?:SALDO|LIMITE|TOTAL|RESUMO|EXTRATO|CONTA)\b", upper(label))
                 and not re.search(NUMBER, label))
        row = _row(first.page_number, anchor.line_index, current, label, amount, printed, ref.text)
        warnings = list(row.warnings)
        for group, field in (([ref], "reference"), (history, "description"), ([value], "amount"), ([balance], "control")):
            if _weak(first, group):
                warnings.append(f"ocr_{field}_confidence_unconfirmed")
        _require(not _weak(first, [anchor]))
        entries.append((len(rows), amount, printed, current, False))
        rows.append(_source(replace(row, warnings=warnings), first, cells))
    _require(rows and len(entries) > len(rows))
    gaps, reverse, unconfirmed = _positions(entries, opening)
    for index in set(unconfirmed):
        rows[index] = replace(rows[index], warnings=[*rows[index].warnings, "daily_position_date_unconfirmed"])
    if gaps:
        financial_mismatch()
        for index in {i for gap in gaps for i in gap}:
            rows[index] = replace(rows[index], warnings=[*rows[index].warnings, "position_interval_mismatch"])
    return VerifiedStatement(rows, LAYOUT, opening, None, balances_are_printed=True, reverse_position_checks=reverse,
                             printed_balance_checks=len(entries)-len(unconfirmed), document_period=period,
                             validation_failed=bool(gaps), printed_interval_discrepancies=len(gaps))
