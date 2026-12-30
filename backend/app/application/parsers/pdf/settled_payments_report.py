"""Payment registers have a settlement amount but no bank ledger or original title value."""

import re
from decimal import Decimal

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.generic_title_reports import (
    DATE,
    MONEY,
    Cell,
    _check,
    _date,
    _decimal,
    _document,
    _result,
)
from app.application.parsers.pdf.native_table_source import read_native_table_source
from app.application.source_regions import SourceRegion
from app.application.title_report_detection import PAYABLES, has_payment_register

LABELS = ("NOME DO FUNCIONARIO", "CPF/CNPJ", "TIPO", "AGENCIA", "CONTA", "DATA", "VALOR (R$)", "SITUACAO")
PERIOD = re.compile(r"PERIODO:\s*(\d{2}/\d{2}/\d{4}) A (\d{2}/\d{2}/\d{4}) TIPO DE PAGAMENTO:\s*.+ STATUS:\s*EFETUADO")
TAX_ID = re.compile(r"(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})")
ACCOUNT = re.compile(r"\d+(?:-[\dX])?")


def _require(valid):
    if not valid:
        raise PdfFinancialValidationError(
            "Não foi possível confirmar todos os pagamentos do relatório. Confira as colunas, "
            "o período, as situações e os totais no PDF antes de converter em Excel ou CSV."
        )


def _cells(page):
    for number, line in enumerate(page.lines, 1):
        b = line.bbox
        _require(b and line.text.strip())
        _require(0 <= b["left"] < b["left"] + b["width"] <= 1 and 0 <= b["top"] < b["top"] + b["height"] <= 1)
        yield Cell(line.text.strip(), b["left"], b["top"], b["left"] + b["width"], b["top"] + b["height"], number)


def _columns_match(cells, headers):
    # Printed registers use both centered headings and left-aligned columns.
    for cell, head in zip(cells, headers, strict=True):
        centered = abs(cell.left + cell.right - head.left - head.right) / 2
        _require(min(abs(cell.left - head.left), centered) < 0.025)
    _require(all(a.right <= b.left for a, b in zip(cells, cells[1:])))


def _rows(body, headings):
    anchors = [c for c in body if DATE.fullmatch(c.text)]
    _require(anchors and all(b.top - a.top > 0.016 for a, b in zip(anchors, anchors[1:])))
    groups = [[] for _ in anchors]
    index = 0
    for cell in sorted(body, key=lambda c: c.top):
        # Anchor spacing makes the ownership windows disjoint. Only the name may wrap.
        while index + 1 < len(anchors) and cell.top >= anchors[index].top + 0.008:
            index += 1
        _require(abs(cell.top - anchors[index].top) < 0.008)
        groups[index].append(cell)
    for anchor, group in zip(anchors, groups, strict=True):
        names = sorted((c for c in group if abs(c.left - headings[0].left) < 0.015), key=lambda c: c.top)
        rest = sorted((c for c in group if c not in names), key=lambda c: c.left)
        _require(len(names) in (1, 2) and len(rest) == 7 and rest[4] == anchor)
        _require(all(abs(c.top - anchor.top) < 0.003 for c in rest))
        _require(all(c.right < rest[0].left and re.search(r"[A-Z]", upper(c.text)) and not MONEY.search(c.text) for c in names))
        if len(names) == 2:
            _require(names[0].top < anchor.top < names[1].top)
        else:
            _require(abs(names[0].top - anchor.top) < 0.003)
        _columns_match(rest, headings[1:])
        top, left = min(c.top for c in group), min(c.left for c in group)
        region = SourceRegion(1, left, top, max(c.right for c in group) - left, max(c.bottom for c in group) - top)
        yield anchor.line, [" ".join(c.text for c in names), *(c.text for c in rest)], region


def _check_support(page):
    lines = [upper(c.text) for c in _cells(page)]
    _require(len(lines) == 3 and "COMPROVANTE" in lines[0] and "DUVIDAS" in lines[0] and "SAC" in lines[1] and "OUVIDORIA" in lines[2])
    for line in lines:
        _require(
            not DATE.search(line)
            and not MONEY.search(line)
            and not re.search(r"\b(?:EXTRATO|SALDO|PAGAMENTOS?|EFETUADO|AGENDADO|TOTAL)\b", line)
        )


def parse_native_payment_report(raw, pages):
    if not pages or not has_payment_register(pages[0]):
        return None
    source = read_native_table_source(raw, preserve_text_objects=True)
    _require(len(source.pages) == len(pages) and len(pages) in (1, 2))
    if len(pages) == 2:
        _check_support(source.pages[1])
    cells = list(_cells(source.pages[0]))
    _require(len(cells) >= 21)
    payer, period, *rest = cells
    _require(
        re.fullmatch(r"AGENCIA:\s*\d+(?:-[\dX])? / CONTA:\s*\d+(?:-[\dX])? NOME DO PAGADOR:\s*.+", upper(payer.text.replace("•", " ")))
        and not MONEY.search(payer.text)
        and not DATE.search(payer.text)
    )
    span = PERIOD.fullmatch(upper(period.text.replace("•", " ")))
    _require(span and not MONEY.search(period.text) and len(DATE.findall(period.text)) == 2)
    start, end = map(_date, span.groups())
    heads, body, footer = rest[:8], rest[8:-3], rest[-3:]
    _require(tuple(upper(c.text) for c in heads) == LABELS)
    _require(all(a.right < b.left for a, b in zip(heads, heads[1:])))
    _require(max(c.top for c in heads) - min(c.top for c in heads) < 0.003)
    _require(min(c.top for c in body) > max(c.top for c in heads) and max(c.top for c in body) < min(c.top for c in footer))
    total, amount, count = footer
    _require(upper(total.text) == "TOTAL" and re.fullmatch(r"R\$\s*[\d.]+,\d{2}", amount.text))
    _require(max(c.top for c in footer) - min(c.top for c in footer) < 0.003 and total.right < amount.left)
    _columns_match(footer[1:], heads[-2:])
    quantity = re.fullmatch(r"(\d+) PAGAMENTOS?", upper(count.text))
    _require(quantity)
    document = _document(PAYABLES, pages)
    notice = (
        "Relatório de pagamentos efetuados. Os pagamentos informados não comprovam débito na conta bancária. "
        "Confira os beneficiários e os valores no Excel ou CSV. OFX não se aplica a este relatório."
    )
    document["notice"] = document["export"]["reason"] = notice
    document["evidence"] = ["settled_payment_columns", "printed_payment_count", "printed_payment_total"]
    regions = []
    for line, values, region in _rows(body, heads):
        name, tax_id, kind, branch, account, date, raw_amount, status = values
        _require(TAX_ID.fullmatch(tax_id) and ACCOUNT.fullmatch(upper(branch)) and ACCOUNT.fullmatch(upper(account)))
        _require(re.search("[A-Z]", upper(kind)) and not MONEY.search(kind) and upper(status) == "EFETUADO")
        _require(MONEY.fullmatch(raw_amount) and raw_amount[0].isdigit())
        when, value = _date(date), _decimal(raw_amount)
        _require(start <= when <= end and value > 0)
        document["events"].append(
            {
                "event_id": f"payment_p1_l{line}",
                "event_type": "payable_title",
                "status": "settled",
                "reference": None,
                "counterparty": name,
                "dates": {"payment": when},
                "amounts": {"settled": str(value)},
                "amount": str(value),
                "amount_basis": "settled",
                "currency": "BRL",
                "cash_effect": None,
                "description": name,
                "source_refs": [{"page": 1, "line": line}],
                "attributes": {
                    "source_fields": {c.text: v for c, v in zip(heads, values, strict=True)},
                    "raw_row": " ".join(values),
                    "reported_status": status,
                    "tax_id": tax_id,
                },
            }
        )
        regions.append(region)
    events = document["events"]
    actual = sum(Decimal(ev["amount"]) for ev in events)
    document["validations"] = [
        _check("settled_payment_count", len(events), int(quantity[1]), [{"page": 1, "line": count.line}]),
        _check("settled_payment_total", actual, _decimal(amount.text), [{"page": 1, "line": amount.line}]),
    ]
    _require(all(check["status"] == "passed" for check in document["validations"]))
    return _result(document, pages, regions, native=True)
