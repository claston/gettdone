"""Observe the real pipeline up to preview. Only the OCR input is simulated."""

import csv
from dataclasses import replace
from decimal import Decimal
from io import BytesIO, StringIO

from openpyxl import Workbook

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.infinitepay_ocr import parse_infinitepay
from app.application.pdf_parser import _build_verified_statement_result
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.recovery_acceptance import grid_pdf

from .cases import build
from .oracle import Fact, Observation, judge


def render(fmt, rows):
    if fmt == "csv":
        stream = StringIO()
        csv.writer(stream, delimiter=";").writerows(rows)
        return stream.getvalue().encode()
    if fmt == "xlsx":
        book = Workbook()
        for row in rows:
            book.active.append(row)
        data = BytesIO()
        book.save(data)
        return data.getvalue()
    if fmt == "pdf":
        if any(isinstance(row, tuple) for page in rows for row in page):
            from tests.fixtures.positioned_cash_statements import positioned_pdf

            from .statements import positioned

            return positioned_pdf(positioned(rows))
        return generate_native_text_pdf(rows)
    return grid_pdf([rows])


def ocr_parser(cells):
    lines = [
        ExtractedLine(f"h3-{i}", 1, i, t, 99.0, {"top": y, "left": x, "height": 0.009, "width": 0.05})
        for i, (t, x, y) in enumerate(sorted(cells, key=lambda c: (c[2], c[1])), 1)
    ]
    source = RawDocumentExtraction("synthetic", "h3", [ExtractedPage(1, lines)], {})

    def parse(*args, **kwargs):
        result = _build_verified_statement_result(parse_infinitepay(source), ["\n".join(line.text for line in lines)])
        return replace(result, source_extraction=source)

    return parse


def exact_cents(amount):
    cents = Decimal(str(amount)) * 100
    if not cents.is_finite() or cents != cents.to_integral_value():
        raise AssertionError(f"not exact cents: {amount}")
    return int(cents)


def facts(transactions):
    rows = []
    for tx in transactions:
        rows.append(Fact(tx.date, exact_cents(tx.amount), tx.description, tx.document_number or ""))
    return tuple(rows)


def observe(fmt, rows):
    raw = render(fmt, rows)
    options = {"pdf_parser": ocr_parser(rows)} if fmt == "ocr" else {}
    ext = fmt if fmt in ("csv", "xlsx") else "pdf"
    try:
        result = build_default_conversion_pipeline().run(filename=f"h3.{ext}", raw_bytes=raw, analysis_id="h3", **options)
    except InvalidFileContentError:
        return Observation(blocked=True)
    out = result.analysis_data
    # Mixed tables still contain controls at parse time. Observe eligible S2
    # occurrences separately from both the independent facts and the preview.
    selected = result.publication.by_sequence if result.publication else ()
    return Observation(
        facts(out.preview_transactions),
        tuple(Fact(r.date, exact_cents(r.amount), r.description, r.reference or "") for r in selected if r is not None),
        out.account_number or "",
        (out.pdf_processing_metrics or {}).get("export_recommendation", ""),
        opening=exact_cents(out.opening_balance) if out.opening_balance is not None else None,
    )


def check(case):
    doc = build(case)
    peer = None
    if case.variant:
        control = build(replace(case, variant=0))
        if control.expected != doc.expected or control.account != doc.account:
            raise ValueError("neutral transformation changed the reference")
        peer = observe(case.fmt, control.rows)
    return judge(doc, observe(case.fmt, doc.rows), peer)
