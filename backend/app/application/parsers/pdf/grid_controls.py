"""Detached ledger observations in a single cash grid, before rows lose their labels."""
import re
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from app.application.balance_checks import compare_positions, statement_balance_check
from app.application.errors import InvalidFileContentError
from app.application.normalization.balance import posting_bounds
from app.application.normalization.canonical_metrics import build_canonical_quality_metrics
from app.application.normalization.date import parse_statement_date
from app.application.normalization.pdf_amount_tokens import is_amount_like, parse_pdf_amount
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.grouped_controls import CONTROL_NATURE
from app.application.parsers.pdf.statement_columns import single_sign
from app.application.statement_period_history import statement_period_from_text

_DAY = r"\d{1,2}/\d{1,2}(?:/\d{2}(?:\d{2})?)?"
_CONTROL = re.compile(rf"(?:({_DAY}) )?(SALDO (?:INICIAL|ANTERIOR|FINAL)(?: DO PERIODO)?"
                      r"(?: DISPONIVEL| BLOQUEADO| APLICADO| TOTAL)?"
                      rf"|(?:OPENING|BEGINNING|CLOSING|ENDING) BALANCE)(?: EM ({_DAY}))?\s*:?(?:\s+(.+))?")


@dataclass(frozen=True)
class GridControl:
    kind: str
    date: str | None
    amount: str | None
    page: int
    line: int
    label: str
    token: str
    nature: str = "ledger"
    origin: str = "printed"
    label_line: int | None = None
    date_line: int | None = None


def grid_control(lines, index):
    """Require adjacent cells on one page. Never carry a posting date into a control."""
    first = label_cell = value_cell = lines[index]
    text = normalize_upper_text(first.text)
    if re.fullmatch(_DAY, text) and index + 1 < len(lines):
        index += 1
        label_cell = value_cell = lines[index]
        text += " " + normalize_upper_text(label_cell.text)
    match = _CONTROL.fullmatch(text)
    if not match:
        return None
    day, label, after, token = match.groups()
    if day and after:
        return None
    day = day or after
    if not token and index + 1 < len(lines):
        value_cell = lines[index + 1]
        token = normalize_upper_text(value_cell.text)
    if not token or value_cell.page_number != first.page_number or not is_amount_like(token):
        return None
    try:
        observed = parse_statement_date(day, fallback_year=None) if day and day.count("/") == 2 else None
    except InvalidFileContentError:
        observed = None
    side = "closing" if label.startswith(("SALDO FINAL", "CLOSING", "ENDING")) else "opening"
    amount = f"{parse_pdf_amount(token):.2f}" if single_sign(token) else None
    nature = CONTROL_NATURE.get(label.split()[-1], "ledger")
    return GridControl(side, observed, amount, first.page_number, value_cell.line_number, label, token,
                       nature=nature if amount is not None else "unresolved",
                       label_line=label_cell.line_number, date_line=first.line_number if day else None)


def table_controls(lines):
    from app.application.parsers.pdf.layout_specific.business_columns import business_section

    if not any("SALDO" in line.text.upper() or "BALANCE" in line.text.upper() for line in lines):
        return []
    pending = False
    controls = []
    consumed = None
    for index, line in enumerate(lines):
        if consumed and (line.page_number, line.line_number) <= consumed:
            continue
        label = normalize_upper_text(line.text)
        section = business_section(label, False, line.page_number)
        if section is not None:
            pending = section
        elif not pending and (control := grid_control(lines, index)):
            controls.append(control)
            consumed = control.page, control.line
    return controls


def _unique(controls):
    if len({(c.date, c.amount) for c in controls}) == 1 and all(c.nature == "ledger" for c in controls):
        return controls[0]
    return None


def _scoped_controls(result, controls, rows):
    """A selected movement, an appendix and another currency cannot supply cash controls."""
    posted = {(row.source_page, row.source_line) for row in rows}
    posted.update(ref for row in rows for ref in row.source_line_refs)
    source = {(c.page, c.line): c for c in controls
              if not any((c.page, n) in posted for n in (c.line, c.label_line, c.date_line) if n)}
    from app.application.parsers.pdf.ofx_evidence import declared_currencies

    units = declared_currencies(result.source_page_texts)
    portfolio = False
    for page, text in enumerate(result.source_page_texts, 1):
        for line, value in enumerate(text.splitlines(), 1):
            label = normalize_upper_text(value)
            if (page, line) in posted:
                continue
            if re.match(r"(?:(?:EXTRATO|RESUMO|POSICAO|CONTA|SALDO) (?:DE )?)?"
                        r"(?:INVESTIMENTOS?|FUNDOS? DE INVESTIMENTOS?|APLICACOES|POUPANCA|CARTEIRA|POSICAO CONSOLIDADA)\b", label):
                portfolio = True
            elif re.fullmatch(r"(?:EXTRATO (?:DE )?)?CONTA CORRENTE", label):
                portfolio = False
            control = source.get((page, line))
            if control:
                if portfolio:
                    yield replace(control, nature="investment")
                elif (("US$" in control.token and units != {"USD"})
                      or ("R$" in control.token and units and units != {"BRL"})):
                    # A currency sign on the control alone cannot establish
                    # the currency of the posted movements in these grids.
                    yield replace(control, nature="unresolved")
                else:
                    yield control


def with_grid_controls(result, controls):
    """Bind observations only to the selected grid. Never use a position to resolve a conflict."""
    rows = result.canonical_transactions
    if not rows:
        return result
    if controls:
        controls = list(_scoped_controls(result, controls, rows))
    cash = [c for c in controls if c.nature in {"ledger", "unresolved"}]
    ends = [c for c in cash if c.kind == "closing"]
    starts = [c for c in cash if c.kind == "opening"]
    other_close = any(c.kind == "closing" for c in controls) and not ends
    metrics = dict(result.parse_metrics)
    positions = sum(r.running_balance is not None for r in rows)
    # A labelled cash grid can have comparable interior positions even
    # without either endpoint. Leave other readers' own checkpoints intact.
    interior = positions >= 2 and (metrics.get("selected_parser") == "layout_specific_modern_accounts"
                                   or metrics.get("parser_selection_reason") == "printed_statement_columns")
    if not ends and not other_close and not (starts and positions) and not interior:
        return result
    period = statement_period_from_text(result.extracted_text)
    # A lone opening without a documented window cannot establish the
    # scope of a period summary. Keep the existing posting projection.
    if not period and not any(c.kind == "closing" for c in controls):
        return result
    start, end = _unique(starts), _unique(ends)
    first, last = min(r.date for r in rows), max(r.date for r in rows)
    anchors = [(r.source_page, r.source_line) for r in rows if r.source_page and r.source_line]
    if anchors:
        low, high = min(anchors), max(anchors)
    if end and anchors and any(low < (c.page, c.line) < high for c in ends):
        end = None
    if start and anchors and any(low < (c.page, c.line) < high for c in starts):
        start = None
    if start and not start.date:
        # A single opening label before the entire grid belongs to its
        # documented window. Never infer a day or accept an invalid date.
        if not period or not anchors or any(c.date_line or (c.page, c.line) >= low for c in starts):
            start = None
    elif start and (start.date > first or period and
                    date.fromisoformat(period["start_date"]) - date.fromisoformat(start.date) not in (
                        timedelta(), timedelta(days=1))):
        start = None
    if end and (not end.date or end.date < last or period and end.date > period["end_date"]):
        end = None
    part = {
        "id": "statement-1", "document_type": "bank_statement", "included_in_statement": True,
        "pages": [i for i, text in enumerate(result.source_page_texts, 1) if text.strip()],
        "balance_controls": [asdict(c) for c in controls], "period": period, "grid_controls": True,
        "opening_origin": "printed" if start else None, "requires_review": False,
    }
    if start:
        metrics["printed_opening_balance"] = float(start.amount)
    elif starts:
        metrics.pop("printed_opening_balance", None)
        metrics["opening_balance_ambiguous"] = 1
    if end:
        part["closing_origin"] = "printed"
        metrics.update(printed_closing_balance=float(end.amount), ledger_date=end.date, ledger_amount=end.amount)
    elif ends or (other_close and not positions):
        part["closing_origin"] = None
        metrics["closing_balance_unavailable"] = 1

    if (period and (first < period["start_date"] or last > period["end_date"])) or (starts and not start) or (ends and not end):
        metrics["balance_period_mismatch"] = 1
    if (metrics.get("balance_period_mismatch") or not start or not period or not end or end.date != period["end_date"]):
        part["requires_review"] = True
        metrics.update(financial_controls_validated=0, balance_validation_status="review_required",
                       export_recommendation="review_recommended", export_recommendation_reason="unconfirmed_balance_scope")
    return replace(result, document_parts=[part], parse_metrics=metrics)


def grid_order(rows, metrics):
    dates = [r.date for r in rows]
    descending = dates[0] > dates[-1]
    if dates != sorted(dates, reverse=descending):
        return None
    from app.application.parsers.pdf.layout_specific.modern_accounts import BRADESCO_EMPRESAS_LAYOUT

    if metrics.get("parser_selection_reason") == f"layout_specific_modern_accounts:{BRADESCO_EMPRESAS_LAYOUT}":
        # The reader maintains forward postings inside each day.
        return sorted(range(len(rows)), key=lambda i: dates[i])
    if len(rows) > 1 and dates[0] == dates[-1]:
        chain = posting_bounds(rows)
        if chain:
            descending = chain.descending
    return list(reversed(range(len(rows)))) if descending else list(range(len(rows)))


def project_grid_controls(part, metrics, preview, report, canonical, credits, outflows):
    """Compare the independent endpoints and each local interval without filling blank cells."""
    from app.application.parsers.pdf.statement_review import BALANCE_DEPENDENCIES

    part["printed_position_sequences"] = [r.source_sequence for r in report if r.running_balance is not None]
    order = grid_order(report, metrics)
    incomplete = ("balance_period_mismatch", "partial_statement", "ocr_unresolved_rows",
                  "invalid_date_candidates_skipped", "statement_validation_failed")
    if (order is None or any(metrics.get(key) for key in incomplete)
            or any(BALANCE_DEPENDENCIES.intersection(row.warning_types) for row in report)):
        part["requires_review"] = True
        metrics.update(financial_controls_validated=0, balance_validation_status="review_required",
                       export_recommendation="review_recommended", export_recommendation_reason="unconfirmed_balance_scope")
        return None
    opening = metrics.get("printed_opening_balance") if part.get("opening_origin") == "printed" else None
    closing = metrics.get("printed_closing_balance") if part.get("closing_origin") == "printed" else None
    if part.get("dated_reader_control"):
        opening = metrics.get("printed_opening_balance")
        closing = float(metrics["ledger_amount"])
    part["accounting_order"] = [report[i].source_sequence for i in order]
    ordered = [report[i] for i in order]
    local, terminal, checked = compare_positions(ordered, [r.running_balance for r in ordered], opening, closing)
    start = next((c for c in part["balance_controls"] if c["kind"] == "opening" and c["nature"] == "ledger"), None)
    for index, discrepancy in zip(order, local, strict=True):
        if discrepancy and not discrepancy.reference_line and start:
            discrepancy = replace(discrepancy, reference_date=start["date"], reference_line=start["line"],
                                  reference_page=start["page"])
        targets = [(preview[index], preview[index].warning_types), (report[index], report[index].warning_types)]
        if canonical is not None:
            targets.append((canonical[index], canonical[index].warnings))
        for row, codes in targets:
            row.balance_check = discrepancy
            if "balance_consistency_failed" in codes:
                codes.remove("balance_consistency_failed")
            if discrepancy:
                codes.append("balance_consistency_failed")
    if terminal:
        part["closing_interval_check"] = asdict(terminal)
    check = statement_balance_check(opening, credits, outflows, closing, len(report))
    if opening is not None:
        part["calculated_closing_balance"] = float(Decimal(str(opening)) + Decimal(str(credits)) + Decimal(str(outflows)))
        if check and start:
            check = replace(check, reference_date=start["date"], reference_page=start["page"], reference_line=start["line"])
    failures = sum(bool(c) for c in local)
    if canonical is not None:
        metrics.update(build_canonical_quality_metrics(canonical))
    metrics.update(balance_consistency_checked=checked,
                   balance_consistency_failed=failures + int(bool(terminal)),
                   printed_balance_checks=checked + int(opening is not None and closing is not None),
                   printed_interval_discrepancies=failures + int(bool(terminal)))
    if failures or terminal or check:
        part["requires_review"] = True
        metrics.update(financial_controls_validated=0, balance_validation_status="review_required",
                       export_recommendation="review_recommended",
                       export_recommendation_reason="printed_summary_balance_mismatch" if check else "inconsistent_printed_balances")
    return check
