"""Dated balances from the authorized statement and its immutable extraction."""

import logging
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from pypdf import PdfReader

from app.application.canonical_movements import exact_amount
from app.application.conversion.contracts.documents import ConversionDocumentReference
from app.application.parsers.pdf.layout_specific.nubank_daily import nubank_header_period
from app.application.statement_period_history import normalize_statement_period, statement_period_from_parts

logger = logging.getLogger(__name__)
DAY = timedelta(days=1)
ZERO = Decimal("0.00")


def _money(value):
    try:
        return exact_amount(value)
    except ValueError:
        return None


def _read_legacy_period(store, document):
    # The old reader validated these controls but did not persist their dates.
    # Read only the preserved header. A missing original leaves dated points usable.
    if store is None or not document:
        return None
    try:
        reference = ConversionDocumentReference(**document)
        if reference.file_type == "pdf":
            original = store.load(reference)
            page = PdfReader(BytesIO(original.raw_bytes)).pages[0]
            period = nubank_header_period(page.extract_text(extraction_mode="layout").splitlines())
            if period:
                return tuple(date.fromisoformat(value) for value in period)
    except Exception as exc:
        logger.info("financial_statement_header_unavailable", extra={"error_class": type(exc).__name__})
    return None


def _period(parts, metrics):
    period = statement_period_from_parts(parts)
    if metrics.get("statement_period_start") and metrics.get("statement_period_end"):
        period = normalize_statement_period({
            "start_date": metrics["statement_period_start"], "end_date": metrics["statement_period_end"],
            "basis": "document_metadata",
        }) or period
    if period:
        return date.fromisoformat(period["start_date"]), date.fromisoformat(period["end_date"])
    return None


def _point(document, value, day, page=None, kind="reported"):
    source = {key: document[key] for key in ("analysis_id", "batch_id", "job_id", "filename")}
    return {"amount": str(value), "date": day.isoformat(), "kind": kind, "source": {**source, "page": page}}


def _unique(points):
    if points and len({p["amount"] for p in points}) == 1:
        return points[0]
    return None


def _latest(points, start, end):
    eligible = [p for p in points if start.isoformat() <= p["date"] <= end.isoformat()]
    if not eligible:
        return None
    last = max(p["date"] for p in eligible)
    return _unique([p for p in eligible if p["date"] == last])


def _reported(point, boundary):
    return point if point is None or point["date"] == boundary.isoformat() else {**point, "kind": "last_reported"}


def _windows(start, end):
    yield None, start, end
    current = start
    while current <= end:
        next_month = (current.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield current.strftime("%Y-%m"), current, min(end, next_month - DAY)
        current = next_month


def balance_summaries(conn, prefix, accessible, params, account, start, end, reports, store, incomplete):
    # Identify documents with one unambiguous account, using the same visibility
    # snapshot as the movement totals. Do not read JSON movement ledgers.
    documents = conn.execute(f'''WITH authorized AS ({accessible})
        SELECT a.analysis_id, a.job_id, a.batch_id, a.filename, a.currency, j.document,
            a.baseline->'pdf_processing_metrics' AS metrics, a.baseline->'document_parts' AS parts, movements.*
        FROM authorized a JOIN {prefix}conversion_jobs j ON j.job_id=a.job_id
        JOIN LATERAL (
            SELECT min(m.movement_date) AS first_movement, max(m.movement_date) AS last_movement,
                sum(m.amount) FILTER (WHERE NOT m.is_deleted) AS net,
                bool_or(m.baseline IS NULL OR m.is_deleted OR m.movement_date::text IS DISTINCT FROM m.baseline->>'date'
                    OR m.amount IS DISTINCT FROM (m.baseline->>'amount')::numeric) AS changed
            FROM {prefix}bank_movements m WHERE m.analysis_id=a.analysis_id
            HAVING bool_and(m.account_id IS NOT DISTINCT FROM %(balance_account)s)
        ) movements ON TRUE
        WHERE a.read_enabled AND a.ui_enabled AND (%(currency)s='' OR a.currency=%(currency)s)
            AND a.metadata->'canonical_import'->>'kind' IS DISTINCT FROM 'legacy_snapshot'
        ORDER BY a.analysis_id''', {**params, "balance_account": account}).fetchall()
    prepared = []
    legacy = []
    for document in documents:
        metrics = document["metrics"] or {}
        if metrics.get("financial_controls_validated") not in (1, "1") or metrics.get("partial_statement") in (1, "1"):
            continue
        bounds = _period(document["parts"], metrics)
        opening = _money(metrics.get("printed_opening_balance"))
        closing = _money(metrics.get("printed_closing_balance"))
        net_yield = _money(metrics.get("printed_net_yield"))
        entry = (document, bounds, opening, closing, net_yield)
        prepared.append(entry)
        if (bounds is None and net_yield is not None and opening is not None and closing is not None
                and document["first_movement"] <= end and document["last_movement"] >= start - timedelta(days=31)):
            legacy.append(len(prepared) - 1)
    # Older Nubank PDFs have no stored bounds. Bound the original reads per
    # summary; all their saved daily points remain available in larger selections.
    for index in legacy[:4]:
        document, _, opening, closing, net_yield = prepared[index]
        prepared[index] = (document, _read_legacy_period(store, document["document"]), opening, closing, net_yield)
    if not prepared:
        return []

    source_params = {"analyses": [document["analysis_id"] for document, *_ in prepared]}
    daily = conn.execute(f'''SELECT analysis_id, movement_date, sum(amount) AS net
        FROM {prefix}bank_movements
        WHERE analysis_id=ANY(%(analyses)s) AND NOT is_deleted
        GROUP BY analysis_id, movement_date''', source_params).fetchall()
    original = conn.execute(f'''SELECT DISTINCT ON (analysis_id, baseline->>'date')
            analysis_id, (baseline->>'date')::date AS date, baseline->'running_balance' AS balance,
            baseline->'source_page' AS page, baseline->'source_regions'->-1->'page' AS last_region
        FROM {prefix}bank_movements
        WHERE analysis_id=ANY(%(analyses)s) AND baseline IS NOT NULL
        ORDER BY analysis_id, baseline->>'date', (baseline->>'source_sequence')::integer DESC NULLS LAST,
            (baseline->>'source_subsequence')::integer DESC NULLS LAST, ordinal DESC''', source_params).fetchall()
    by_document = defaultdict(list)
    for row in daily:
        by_document[row["analysis_id"]].append(row)
    original_by_document = defaultdict(list)
    for row in original:
        original_by_document[row["analysis_id"]].append(row)

    summaries = []
    currencies = sorted({document["currency"] for document, *_ in prepared})
    for currency in currencies:
        entries = [entry for entry in prepared if entry[0]["currency"] == currency]
        bank_opening, bank_closing, daily_points = [], [], []
        for document, bounds, opening, closing, net_yield in entries:
            if bounds is not None:
                first, last = bounds
                if opening is not None:
                    bank_opening.append(_point(document, opening, first, 1 if net_yield is not None else None))
                if closing is not None:
                    bank_closing.append(_point(document, closing, last, 1 if net_yield is not None else None))
            for row in original_by_document[document["analysis_id"]]:
                if (value := _money(row["balance"])) is not None:
                    page = (row["last_region"] or row["page"]) if net_yield is not None else row["page"]
                    daily_points.append(_point(document, value, row["date"], page))
        summary_dates = {(p["source"]["analysis_id"], p["date"]) for p in bank_closing}
        closings = bank_closing + [p for p in daily_points if (p["source"]["analysis_id"], p["date"]) not in summary_dates]
        for month, first, last in _windows(start, end):
            selected = [r for r in reports if r["currency"] == currency and (month is None or r["month"] == month)]
            net = sum((Decimal(r["net"]) for r in selected), ZERO)
            previous_day = first - DAY
            opening = _unique([p for p in bank_opening if p["date"] == first.isoformat()])
            closing = _reported(_latest(closings, first, last), last)
            covering = [entry for entry in entries if entry[1] and entry[1][0] <= first <= last <= entry[1][1]]
            competing = [d for d in documents if d["currency"] == currency
                         and d["first_movement"] <= last and d["last_movement"] >= first
                         and (not covering or d["analysis_id"] != covering[0][0]["analysis_id"])]
            single_source = len(covering) == 1 and not competing
            if opening is None:
                opening = _reported(_latest(closings, first.replace(day=1) - timedelta(days=31), previous_day), previous_day)
            if not incomplete and single_source:
                document, bounds, initial, final, net_yield = covering[0]
                if (initial is not None and final is not None and net_yield == ZERO and not document["changed"]
                        and document["net"] is not None and initial + document["net"] == final):
                    movements = by_document[document["analysis_id"]]
                    if not opening or opening["kind"] == "last_reported":
                        value = initial + sum((row["net"] for row in movements if row["movement_date"] < first), ZERO)
                        opening = _point(document, value, first, kind="calculated")
                    if not closing or closing["kind"] == "last_reported":
                        value = initial + sum((row["net"] for row in movements if row["movement_date"] <= last), ZERO)
                        closing = _point(document, value, last, kind="calculated")
            period_yield = (covering[0][4] if single_source and covering[0][1] == (first, last)
                            and opening and closing and opening["source"]["analysis_id"] == closing["source"]["analysis_id"]
                            == covering[0][0]["analysis_id"] and closing["kind"] == "reported" else None)
            movement_closing = difference = None
            if not incomplete and opening and opening["kind"] != "last_reported":
                movement_closing = Decimal(opening["amount"]) + net + (period_yield or ZERO)
                if (closing and closing["kind"] != "last_reported" and single_source
                        and opening["source"]["analysis_id"] == closing["source"]["analysis_id"] == covering[0][0]["analysis_id"]):
                    difference = Decimal(closing["amount"]) - movement_closing
            summaries.append({"month": month, "start": first.isoformat(), "end": last.isoformat(), "currency": currency,
                              "opening": opening, "closing": closing, "yield": str(period_yield) if period_yield else None,
                              "undated_yield": bool(single_source and covering[0][4] and period_yield is None),
                              "movement_closing": str(movement_closing) if movement_closing is not None else None,
                              "difference": str(difference) if difference is not None else None})
    return summaries
