"""A text export with descending postings, not fixed X columns.

A wrapped history opens above its date and continues below the amount.
A page break is permitted only between its opening and the dated line.
"""
import re
from dataclasses import replace
from decimal import Decimal
from statistics import median

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.followup_ocr import _source
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money

_HEADER = "DATAHISTORICODOCUMENTOVALOR(R$)SALDO(R$)"
_ROW = re.compile(rf"({DATE})\s+(?:(.*?)\s+)?([+-]?\s*{NUMBER})\s+([+-]?{NUMBER})")
_PERIOD = re.compile(rf"PERIODOS?\s*:\s*({DATE})\s+A\s+({DATE})(?=\s|$)")
_SECTION = re.compile(r"^(?:DATA|SALDOS?|AGENCIA|CONTA|DOCUMENTO|PERIODOS?|TOTAL|RESUMO|LANCAMENTOS?|EXTRATO|HISTORICO)\b")
_OPERATION = re.compile(r"\b(?:PIX|TED|DOC|DEBITO|CREDITO|TRANSFERENCIA|ESTORNO|DEVOLUCAO|DEPOSITO|PAGAMENTO|"
                        r"SAQUE|TARIFA|COMPRA|APLICACAO|RESGATE|RECEBIMENTO|BOLETO|CANCELAMENTO)\b")
_AMBIGUOUS = "Não foi possível vincular cada histórico ao respectivo valor no extrato Santander. Confira a tabela completa."


def _top(line):
    return line.bbox["top"]


def _summary(lines):
    # The cost breakdown may show a timestamp, numbered controls and a
    # wrapped amount. A second posting grid must never disappear into it.
    seen = False
    previous = ""
    for line in lines:
        text = upper(line.text)
        if text.startswith("ENTENDA A COMPOSICAO"):
            seen = True
        numbers = re.findall(NUMBER, text)
        if (len(numbers) > 1 or re.match(r"\d{1,2}/\d{1,2}\b", text) or numbers and re.search(DATE, text)
                or any(token in text for token in ("APLICATIVO SANTANDER", "AGENCIA:", "LANCAMENTOS", "HISTORICO"))
                or re.search(r"\b(?:PIX|TED|TRANSFERENCIA|ESTORNOS?|DEVOLUCAO|PAGAMENTO|SAQUE|ANEXO|CONTINUACAO)\b", text)):
            fail(_AMBIGUOUS)
        if numbers:
            if re.fullmatch(rf"[+-]?{NUMBER}", text):
                if "SALDO DISPONIVEL" not in previous or "CONTA CORRENTE" not in previous or re.search(NUMBER, previous):
                    fail(_AMBIGUOUS)
            elif not re.search(r"\b(?:SALDO|ENCARGOS|JUROS|IOF|LIMITE|CHEQUE|EM \d+|EM MAIS DE)\b", text):
                fail(_AMBIGUOUS)
        previous = text
    if not seen:
        fail(_AMBIGUOUS)


def _checked_amount(text):
    value = money(text.replace(" ", ""))
    if not value.is_finite() or Decimal(str(float(value))) != value:
        fail(_AMBIGUOUS)
    return value


def _record(source, line, date, label, amount, balance, ref, witnesses):
    row = _row(line.page_number, line.line_index, date, label, amount, balance, ref)
    proof = [_source(row, source.pages[cell.page_number-1], [cell]) for cell in witnesses]
    return replace(row, source_regions=tuple(r for item in proof for r in item.source_regions),
                   source_line_refs=tuple(r for item in proof for r in item.source_line_refs))


def _history(head, anchor, tail, gaps):
    before, after = upper(head.text), upper(tail.text)
    if (_SECTION.match(before) or _SECTION.match(after) or _OPERATION.search(after)
            or re.search(r"\b(?:EST\.|ESTORN|TARIF|PAGTO|CANC|TRANSF|DEVOL|CRED\.|DEB\.)", after)
            or max(c.bbox["left"] for c in (head, anchor, tail))-min(c.bbox["left"] for c in (head, anchor, tail)) > .006
            or re.search(rf"{NUMBER}|{DATE}", before+" "+after)
            or not re.search("[A-Z]", before) or not re.search("[A-Z]", after)
            or len(after.split()) > 3 or len(before.split()) < 2):
        fail(_AMBIGUOUS)
    gap = _top(tail)-_top(anchor)
    if tail.page_number != anchor.page_number or not .009 <= gap <= .065:
        fail(_AMBIGUOUS)
    if head.page_number == anchor.page_number:
        if not .35*gap <= _top(anchor)-_top(head) <= .65*gap:
            fail(_AMBIGUOUS)
    elif head.page_number+1 != anchor.page_number or _top(head) < .80 or _top(anchor) > .18:
        fail(_AMBIGUOUS)
    gaps.append(gap)
    return head.text.strip()+" "+tail.text.strip()


def parse_compact_rows(source):
    if source.provider != "native_pdfium_text" or not source.pages:
        return None
    lines = [line for page in source.pages for line in page.lines]
    headers = [i for i, line in enumerate(lines) if upper(line.text).replace(" ", "") == _HEADER]
    if not headers:
        return None
    if len(headers) != 1 or any(not line.bbox for line in lines):
        fail(_AMBIGUOUS)
    start = headers[0]
    prefix = [upper(line.text) for line in lines[:start]]
    if not any(text.startswith("APLICATIVO SANTANDER EMPRESAS") for text in prefix):
        return None
    periods = [match.groups() for text in prefix if (match := _PERIOD.match(text))]
    if len(periods) != 1 or any((re.search(DATE, text) and not _PERIOD.match(text))
                                or (re.search(NUMBER, text) and not text.startswith("SALDO DISPONIVEL"))
                                or len(re.findall(NUMBER, text)) > 1 for text in prefix):
        fail(_AMBIGUOUS)
    low, high = map(day, periods[0])
    if low > high:
        fail(_AMBIGUOUS)
    counters, body, summary = [], [], []
    for line in lines[start+1:]:
        if counters and counters[-1][0] == counters[-1][1]:
            fail(_AMBIGUOUS)
        text = upper(line.text)
        if page := re.fullmatch(r"(\d+)\s*/\s*(\d+)", text):
            counters.append(tuple(map(int, page.groups())))
        elif summary or text.startswith("SALDO DE CONTAMAX"):
            summary.append(line)
        else:
            body.append(line)
    if counters != [(i+1, len(counters)) for i in range(len(counters))] or not body:
        fail(_AMBIGUOUS)
    _summary(summary)
    if any(abs(line.bbox["left"]-lines[start].bbox["left"]) > .012 for line in body):
        fail(_AMBIGUOUS)

    records, gaps = [], []
    index = 0
    while index < len(body):
        head = body[index]
        wrapped = not re.match(DATE, upper(head.text))
        if wrapped and index+2 >= len(body):
            fail(_AMBIGUOUS)
        anchor = body[index+int(wrapped)]
        token = " ".join(anchor.text.split())
        match = _ROW.fullmatch(token)
        if not match or len(re.findall(NUMBER, token)) != 2:
            fail(_AMBIGUOUS)
        date, middle, raw_amount, raw_balance = match.groups()
        middle = (middle or "").strip()
        label, ref = middle, None
        if wrapped:
            if middle and (not middle.isdigit() or not raw_amount.strip().startswith(("+", "-"))):
                fail(_AMBIGUOUS)
            tail = body[index+2]
            label = _history(head, anchor, tail, gaps)
            if index+3 < len(body):
                following = body[index+3]
                if (following.page_number == tail.page_number and re.match(DATE, following.text)
                        and _top(following)-_top(tail) <= .65*gaps[-1]):
                    fail(_AMBIGUOUS)
            ref = middle or None
        elif (not re.fullmatch(r"[A-Z][A-Z /]*[A-Z]", upper(middle)) or _SECTION.match(upper(middle))
              or re.search(r"\b[CD]$", upper(middle))):
            fail(_AMBIGUOUS)
        count = 3 if wrapped else 1
        amount, balance = _checked_amount(raw_amount), _checked_amount(raw_balance)
        if (not amount or amount > 0 and re.match(r"^(?:PIX ENVIADO|DEBITO)\b", upper(label))
                or amount < 0 and re.match(r"^(?:PIX RECEBIDO|CREDITO)\b", upper(label))):
            fail(_AMBIGUOUS)
        row = _record(source, anchor, day(date), label, amount, balance, ref, body[index:index+count])
        records.append((row, amount, balance))
        index += count
    typical = median(gaps) if gaps else 0
    if len(gaps) < 3 or any(abs(gap-typical) > .2*typical for gap in gaps):
        fail(_AMBIGUOUS)
    # This layout's downstream balance and export contracts are descending.
    for (current, amount, balance), (previous, _, position) in zip(records, records[1:]):
        if previous.transaction.date > current.transaction.date or position+amount != balance:
            fail("A ordem ou os saldos impressos do extrato Santander não conferem. Confira os lançamentos no original.")
    rows = [row for row, _, _ in records]
    outside = any(not low <= row.transaction.date <= high for row in rows)
    rows = [replace(row, warnings=[*row.warnings, "manual_review_recommended", "posting_outside_period"])
            if not low <= row.transaction.date <= high else row for row in rows]
    return VerifiedStatement(rows, "santander_aplicativo_empresas_conta_corrente_extrato_v1", None, None,
                             partial=outside, balance_period_mismatch=outside, balance_bounds_unavailable=True,
                             candidate_rows=len(rows), printed_balance_checks=len(rows)-1, balance_checkpoints={},
                             posting_currency="BRL", document_period=None if outside else (low, high))
