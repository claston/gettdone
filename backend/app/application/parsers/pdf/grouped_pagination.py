"""Bound carry-over to the open, explicitly signed daily cash stream."""

import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from decimal import Decimal
from itertools import groupby

from app.application.normalization.pdf_grouped_date_rules import parse_grouped_date_line
from app.application.normalization.pdf_row_match_rules import is_amount_only_row
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.verified_statements import NUMBER, money

_DAY = re.compile(r"(\d{1,2} DE [A-Z]+ DE \d{4}|\d{1,2} [A-Z]{3} \d{4}|\d{1,2}/\d{1,2}/\d{4})"
                  rf"(?: SALDO DO DIA:?\s*([+-]?)\s*R\$\s*({NUMBER}))?")
_CASH = re.compile(rf"(.+?) ([+-])\s*R\$\s*({NUMBER})$")
_CONTROL = re.compile(rf"(SALDO INICIAL|SALDO FINAL|SALDO DO DIA|(?:TOTAL DE )?ENTRADAS|(?:TOTAL DE )?SAIDAS)"
                      rf"\s*:?\s*([+-]?)\s*R\$\s*([+-]?)\s*({NUMBER})$")
_POSTING = re.compile(r"^(?:PIX|TED|DOC|TRANSFERENCIA|TARIFA|ESTORNO|APLICACAO|RESGATE|DEBITO|CREDITO|"
                      r"COMPRA|PAGAMENTO|RECEBIMENTO|DEPOSITO|SAQUE|RENDIMENTO|BOLETO|JUROS|IOF|SALARIO)\b")
_DETAIL = re.compile(r"(?:REFERENCIA|COMPLEMENTO|DETALHE|FAVORECIDO|PAGADOR)\s*:?\s+[^$]+")
_NOT_EXECUTED = re.compile(
    r"\b(?:AGENDAD[AO]S?|CANCELAD[AO]S?|PENDENTES?|PROGRAMAD[AO]S?|RECUSAD[AO]S?|REJEITAD[AO]S?|"
    r"NAO (?:REALIZAD|EFETIVAD|EFETUAD|CONCLUID|AUTORIZAD|PROCESSAD|APROVAD|LIQUIDAD|COMPENSAD)[AO]S?|"
    r"PRE[- ]?APROVAD[AO]|EM (?:PROCESSAMENTO|ANALISE)|SIMULACAO|AGUARDANDO|COM FALHA|"
    r"PARA AGENDAMENTO|A (?:VENCER|EFETIVAR|PAGAR|RECEBER|PROCESSAR|LIQUIDAR))\b"
)
_STATUS = re.compile(r"(?:STATUS|SITUACAO)\s*:?\s+(.+)")
_POSITION = re.compile(r"^\w+\s+(?:FUTUR[AO]|DISPONIVEL|A LIBERAR|PREVIST[AO]|ESTIMAD[AO]|BLOQUEAD[AO])\b")
_HEADER = re.compile(r"(?:EXTRATO (?:DA |DE )?CONTA CORRENTE|AGENCIA .+ CONTA .+|CONTA [\d.-]+|PERIODO[: ].+)")


def _inactive(description, following):
    # An explicit state under the amount qualifies this payment. A status
    # word inside the beneficiary's name is not itself a payment state.
    status = _STATUS.fullmatch(following)
    if _NOT_EXECUTED.fullmatch(following) or (status and _NOT_EXECUTED.search(status[1])):
        return True
    body = _POSTING.sub("", description, count=1).lstrip(" :-")
    if re.match(r"AGENDAD[AO] (?:EFETIVAD|EFETUAD|CONCLUID|LIQUIDAD)[AO]\b", body):
        return False
    state = re.sub(r"^(?:ENVIAD[AO]|RECEBID[AO])\s+", "", body)
    return bool(_NOT_EXECUTED.match(state) or _POSITION.match(description)
                or any(_NOT_EXECUTED.match(part) for part in re.split(r"\s+-\s+|\bSTATUS:\s*", state)[1:])
                or any(m[0].startswith("NAO ") for m in _NOT_EXECUTED.finditer(state)))


@dataclass
class DailyGroups:
    # Only these individual rows may recover a date after a page reset.
    inherited: dict[int, str] = field(default_factory=dict)
    details: dict[int, int] = field(default_factory=dict)
    prefixes: dict[int, int] = field(default_factory=dict)
    skip: set[int] = field(default_factory=set)
    closed: set[int] = field(default_factory=set)
    summary: dict[str, Decimal] = field(default_factory=dict)
    positions: dict[str, Decimal] = field(default_factory=dict)
    conflict: bool = False

    def record(self, label, value, day=None):
        target = self.positions if day else self.summary
        if target.setdefault(day or label, value) != value:
            self.conflict = True

    def inconsistent(self, transactions):
        if not self.summary and not self.positions:
            return False
        flows = defaultdict(Decimal)
        credits = debits = Decimal(0)
        for row in transactions:
            amount = Decimal(str(row.amount))
            flows[row.date] += amount
            if amount > 0:
                credits += amount
            else:
                debits -= amount
        opening = self.summary.get("SALDO INICIAL")
        closing = self.summary.get("SALDO FINAL")
        if (self.conflict or self.summary.get("ENTRADAS", credits) != credits
                or self.summary.get("SAIDAS", debits) != debits):
            return True
        cursor = opening
        for day in sorted(flows.keys() | self.positions.keys()):
            if cursor is not None:
                cursor += flows[day]
            if day in self.positions:
                if cursor is not None and self.positions[day] != cursor:
                    return True
                cursor = self.positions[day]
        return closing is not None and cursor is not None and cursor != closing


def _controls(texts, first, plan):
    """Only a statement summary can assert period-wide directional totals."""
    controls = {}
    for i, text in enumerate(texts):
        match = _CONTROL.fullmatch(text)
        if match:
            label = match[1].removeprefix("TOTAL DE ")
            sign = match[2] + match[3]
            value = money(match[4]) * (-1 if sign == "-" else 1)
            controls[i] = (label, abs(value) if label == "SAIDAS" else value, sign)
    repeated = set()
    for is_summary, indexes in groupby(range(len(texts)), lambda j: j in controls and controls[j][0] != "SALDO DO DIA"):
        if not is_summary:
            continue
        run = list(indexes)
        labels = {controls[j][0] for j in run}
        if run[0] >= first and not {"SALDO INICIAL", "SALDO FINAL"} <= labels:
            # A terminal pair of gross totals can complete a summary whose
            # opening was printed above the first day. Exclude daily subtotals.
            if not (run[-1] == len(texts) - 1 and "SALDO INICIAL" in plan.summary
                    and {"ENTRADAS", "SAIDAS"} <= labels
                    and ("SALDO FINAL" in labels or all(texts[j].startswith("TOTAL DE ") for j in run))):
                continue
        prior = plan.summary.copy()
        for j in run:
            label, value, sign = controls[j]
            plan.record(label, value)
            plan.conflict |= len(sign) > 1 or (label == "SAIDAS" and sign == "+")
        if run[0] >= first:
            plan.closed.update(run)
            if labels == prior.keys() and not plan.conflict:
                repeated.update(run)
    return controls, repeated


def daily_groups(lines, structural):
    """A page break is neutral only along a chain of compatible records.

    Unknown text, another scope or a closed day ends the chain. Never use
    a running balance or a difference to supply an amount, sign or date.
    """
    plan = DailyGroups()
    if not any("R$" in line.text and ("+" in line.text or "-" in line.text) for line in lines):
        return None
    texts = [upper(line.text) for line in lines]
    first = next((i for i, text in enumerate(texts) if _DAY.fullmatch(text)), None)
    if first is None:
        return None
    headers = {t for t in texts[:first] if _HEADER.fullmatch(t)}
    controls, repeated = _controls(texts, first, plan)
    if (not any(t.startswith(("EXTRATO ", "AGENCIA ", "CONTA ")) for t in headers)
            and not {"SALDO INICIAL", "SALDO FINAL", "ENTRADAS", "SAIDAS"} <= plan.summary.keys()):
        return None
    day = anchor = None
    carrying = prefix = False
    for i, (line, text) in enumerate(zip(lines, texts, strict=True)):
        if i and line.page_number != lines[i-1].page_number:
            if line.page_number != lines[i-1].page_number + 1:
                day = anchor = None
            carrying = prefix = bool(day)
        if i in structural or re.fullmatch(r"PAGINA \d+ (?:DE|/) \d+", text):
            continue
        if prefix and (text in headers or i in repeated):
            plan.closed.discard(i)
            plan.skip.add(i)
            continue
        prefix = False
        if title := _DAY.fullmatch(text):
            date = parse_grouped_date_line(title[1], inferred_year=None)
            new_day = date.date if date else None
            if not carrying or day != new_day:
                anchor = None
            day = new_day
            if day and title[3]:
                plan.record("SALDO DO DIA", money(title[3]) * (-1 if title[2] == "-" else 1), day)
            carrying = False
            continue
        if i in controls:
            label, value, sign = controls[i]
            if label == "SALDO DO DIA" and day:
                plan.record(label, value, day)
                plan.conflict |= len(sign) > 1
                if anchor is None or (i and _DAY.fullmatch(texts[i - 1])):
                    # A position printed beside/below a title precedes its rows.
                    plan.skip.add(i)
                    continue
                plan.closed.add(i)
            day = anchor = None
            continue
        if not day or i in plan.skip:
            continue
        cash = _CASH.fullmatch(text)
        if cash and _POSTING.match(text) and not re.search(r"\d+,\d{2}|R\$", cash[1]):
            following = texts[i + 1] if i + 1 < len(texts) else ""
            if _inactive(cash[1], following):
                plan.skip.add(i)
                if _STATUS.fullmatch(following) or _NOT_EXECUTED.fullmatch(following):
                    plan.skip.add(i + 1)
                anchor = None
                continue
            if carrying:
                plan.inherited[i] = day
            anchor = i
        elif anchor is not None and _DETAIL.fullmatch(text) and not re.search(r"\d+,\d{2}", text):
            # A named party may introduce the next payment. Preserve the
            # ordinary forward buffer unless it is an explicit trailing detail.
            if (text.startswith(("FAVORECIDO", "PAGADOR")) and i + 1 < len(texts)
                    and _CASH.fullmatch(texts[i + 1])):
                if (carrying or lines[i + 1].page_number != line.page_number) and _POSTING.match(texts[i + 1]):
                    plan.prefixes[i + 1] = i
                anchor = None
            else:
                plan.details[i] = anchor
        elif i - 1 in plan.details and is_amount_only_row(line.text):
            # The standalone value may own the buffered description. Leave
            # the entire run with the split-row reader. Only an explicitly
            # signed row within this dated page can keep its group open.
            start = i
            while start - 1 in plan.details:
                start -= 1
                del plan.details[start]
            if (carrying or lines[start].page_number != line.page_number
                    or not re.fullmatch(rf"[+-]\s*R\$\s*{NUMBER}", text)):
                day = anchor = None
            else:
                anchor = i
        else:
            day = anchor = None
    return plan


def attach_detail(transactions, anchor, detail):
    if not transactions:
        return False
    row = transactions[-1]
    source = (anchor.page_number, anchor.line_number)
    if (row.source_page, row.source_line) != source:
        return False
    refs = row.source_line_refs or (source,)
    transactions[-1] = replace(
        row, transaction=replace(row.transaction, description=f"{row.transaction.description} {detail.text.strip()}"),
        source_line_refs=(*refs, (detail.page_number, detail.line_number)),
    )
    return True
