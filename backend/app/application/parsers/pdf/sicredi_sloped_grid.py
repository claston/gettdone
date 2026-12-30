"""Sicredi browser prints whose repeated headers measure different scan angles."""
import re
from collections import Counter, defaultdict
from dataclasses import replace

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.cash_section import unsettled_heading
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.row_geometry import baseline, nearest_row, row_slope
from app.application.parsers.pdf.sicredi_visual_cash import _VALUE, _value
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, VerifiedStatement, _row, day, fail

_HEADERS = ("DATA", "DESCRICAO", "DOCUMENTO", "VALOR", "SALDO")
_PAGE = re.compile(r"(\d+)/(\d+)")
_LOOSE_SIGNS = {"+", "-", "−", "–", "—", "‐", "‑", "‒"}


def _require(condition):
    if not condition:
        fail()


def _x(word):
    return word.bbox["left"]


def _right(word):
    return _x(word) + word.bbox["width"]


def _key(word):
    return upper(word.text).replace("(R$)", "").strip()


def _heading(page):
    dates = [w for w in page.words if _key(w) == "DATA"]
    _require(len(dates) == 1)
    nearby = [w for w in page.words if abs(baseline(w)-baseline(dates[0])) < .029]
    values = [w for w in nearby if _key(w) == "VALOR"]
    _require(len(values) == 1)
    cells = sorted([w for w in nearby if _key(w) in _HEADERS
                    and (_key(w) != "SALDO" or _x(w) > _x(values[0]))], key=_x)
    _require(tuple(map(_key, cells)) == _HEADERS)
    slope = row_slope(cells)
    top = baseline(dates[0], slope)
    _require(all(abs(baseline(w, slope)-top) < .005 for w in cells))
    _require(all(_right(a) < _x(b) for a,b in zip(cells, cells[1:])))
    return cells, slope, top


def _body(page, count, headings, slope, top):
    body, summary, numbers = [], False, []
    controls, amounts = [], []
    words = {w.id: w for w in page.words}
    # Do not discard LINE-only evidence or count an OCR word twice.
    _require(len(words) == len(page.words) and Counter(i for line in page.lines for i in line.word_ids) == Counter(words.keys()))
    for line in sorted(page.lines, key=lambda c: baseline(c,slope)):
        text = upper(line.text)
        cells = [words[k] for k in line.word_ids]
        _require(cells and "".join(text.split()) == "".join(upper(w.text).replace(" ", "") for w in cells))
        if line.bbox["top"] > .9 and _PAGE.fullmatch(text) and _x(line) > .8:
            numbers.append(text)
            continue
        if line.bbox["top"] > .9 and re.fullmatch(r"https?://\S+", line.text, re.I):
            continue
        if text == "SALDO DA CONTA":
            _require(not summary and page.page_number == count)
            summary = True
            continue
        if summary:
            if re.fullmatch(rf"VALORES ATUALIZADOS EM {DATE}", text):
                continue
            _require(not any(_x(w) < _x(headings[1]) and re.match(DATE, w.text) for w in cells))
            if re.match(r"^(?:SALDO (?:ATUAL|BLOQUEADO|DE INVESTIMENTOS)|LANCAMENTOS A CONFERIR|LIMITE )", text):
                controls.append(line)
            if re.search(r"\d,\d{2}\b", text) and not text.endswith("%"):
                _require(_x(line) > _x(headings[2]) and re.fullmatch(r"[A-Z]\$\s*[-+]?[0-9.]+,\d{2}", text))
                amounts.append(line)
            continue
        if all(baseline(w, slope) < top-.006 for w in cells):
            _require(not unsettled_heading(text))
            _require(not any(_VALUE.fullmatch(w.text) or upper(w.text) in _LOOSE_SIGNS for w in cells))
            _require(not re.fullmatch(DATE, text) and not re.search(r"\d,\d{2}\b", text))
            if page.page_number > 1:
                _require(not re.search(r"\b(?:CONTA|CTA|C\s*[./]?\s*C|AG|AGENCIA|COOPERATIVA|DADOS REFERENTES AO PERIODO)\b", text))
            continue
        for word in cells:
            if abs(baseline(word, slope)-top) <= .006:
                _require(word in headings or upper(word.text) == "(R$)")
            else:
                _require(baseline(word, slope) > top+.006)
                body.append((word,line))
    bound = [nearest_row(line, controls, slope=slope, max_distance=.006) for line in amounts]
    _require(all(bound) and len({line.id for line in bound}) == len(amounts))
    _require(numbers == [f"{page.page_number}/{count}"])
    return body


def _columns(group, anchor, headings):
    date, _, doc, value, balance = headings
    mid = (_x(date)+_right(date))/2
    origin = (_x(anchor)+_right(anchor))/2
    # Dates and document codes drift sideways together on tilted scans.
    doc_start = _x(doc)-mid+origin-.016
    history, refs, amounts = [], [], []
    for word in sorted(group, key=_x):
        if word is anchor:
            continue
        _require(_x(word) > _right(anchor) and upper(word.text) not in _LOOSE_SIGNS and not re.fullmatch(DATE, word.text))
        if _VALUE.fullmatch(word.text):
            amounts.append(word)
        elif _x(word) < doc_start-.004:
            _require(_right(word) < doc_start+.004 and not re.search(r"\d,\d", word.text))
            history.append(word)
        else:
            _require(doc_start+.004 <= _x(word) <= _right(doc)-mid+origin and not re.search(r"\d,\d", word.text))
            refs.append(word)
    _require(len(amounts) == 2 and history and len(refs) <= 1)
    a, b = amounts
    _require(_right((refs or history)[-1]) < _x(a) and _right(a) < _x(b))
    _require(abs(_right(a)-_right(value)) < .035 and abs(_right(b)-_right(balance)) < .035)
    _require(abs((_right(b)-_right(a))-(_x(balance)-_x(value))) < .018)
    return history, refs, a, b


def _weak(words):
    return any(w.confidence is None or w.confidence < 85 for w in words)


def parse_sloped_grid(source):
    if not any(w.bbox and w.bbox["top"] > .90 and _PAGE.fullmatch(w.text) for p in source.pages for w in p.words):
        return None
    text = upper("\n".join(c.text for c in source.pages[0].lines))
    dates = re.findall(rf"DADOS REFERENTES AO PERIODO\s+({DATE})\s+A\s+({DATE})", text)
    _require(len(dates) == 1)
    period = tuple(map(day, dates[0]))
    opening = previous = None
    rows, differences = [], 0
    for number, page in enumerate(source.pages, 1):
        _require(page.page_number == number and all(w.bbox and 0 <= _x(w) < _right(w) <= 1 for w in page.words))
        headings, slope, top = _heading(page)
        cells = _body(page, len(source.pages), headings, slope, top)
        anchors = [w for w,line in cells if _x(w) < _x(headings[1]) and re.fullmatch(DATE, w.text)]
        anchors.sort(key=lambda w: baseline(w, slope))
        _require(anchors and all(abs((_x(w)+_right(w)-_x(headings[0])-_right(headings[0]))/2) < .04 for w in anchors))
        if number == 1:
            seeds = [w for w,line in cells if upper(w.text) == "SALDO" and baseline(w,slope) < baseline(anchors[0],slope)]
            _require(len(seeds) == 1)
            anchors.insert(0, seeds[0])
        _require(all(baseline(b,slope)-baseline(a,slope) > .012 for a,b in zip(anchors,anchors[1:])))
        groups, parents = defaultdict(list), {}
        for word, line in cells:
            anchor = nearest_row(word, anchors, slope=slope, max_distance=.0055)
            _require(anchor is not None)
            groups[anchor.id].append(word)
            parents.setdefault(anchor.id, {})[line.id] = line
        if number == 1:
            seed = anchors.pop(0)
            seed_cells = [w for w in groups[seed.id] if w is not seed]
            _require(len(seed_cells) == 1 and abs(_right(seed_cells[0])-_right(headings[-1])) < .035)
            opening = previous = _value(seed_cells[0])
            if _weak(seed_cells):
                financial_mismatch()
        for anchor in anchors:
            history, refs, value, position = _columns(groups[anchor.id], anchor, headings)
            current = day(anchor.text)
            _require(period[0] <= current <= period[1] and (not rows or rows[-1].transaction.date <= current))
            amount, balance = _value(value), _value(position)
            warnings = []
            if _weak([anchor, value, position]):
                financial_mismatch()
            if previous+amount != balance:
                financial_mismatch()
                differences += 1
                warnings.append("balance_consistency_failed")
            if _weak(history):
                warnings.append("ocr_description_confidence_unconfirmed")
            if _weak(refs):
                warnings.append("ocr_reference_confidence_unconfirmed")
            evidence = list(parents[anchor.id].values())
            line = next(c for c in evidence if anchor.id in c.word_ids)
            row = _row(number, line.line_index, current, " ".join(w.text for w in history), amount, balance,
                       refs[0].text if refs else None)
            rows.append(_source(replace(row, warnings=warnings), page, evidence))
            previous = balance
    return VerifiedStatement(rows, "sicredi_visual_signed_cash_v1", opening, previous, balances_are_printed=True,
        printed_balance_checks=len(rows), document_period=period, posting_currency="BRL", closing_from_posting=True,
        validation_failed=bool(differences), printed_interval_discrepancies=differences)
