"""Observe the real pipeline and, for scoped ledgers, the generated files."""

import csv
import re
from dataclasses import replace
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook, load_workbook

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
from app.application.errors import InvalidFileContentError
from app.application.parsers.pdf.infinitepay_ocr import parse_infinitepay
from app.application.pdf_parser import _build_verified_statement_result
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.recovery_acceptance import grid_pdf

from .cases import build
from .oracle import Fact, Observation, Published, judge


def render(fmt, rows):
    if fmt == "ocr" and isinstance(rows[0], str):
        return generate_native_text_pdf((("Synthetic OCR",),) * max(b["Page"] for b in rows[1]))
    if fmt == "ocr" and len(rows[0]) == 4:
        return generate_native_text_pdf((("Synthetic OCR",),) * max(r[0] for r in rows))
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
    if isinstance(cells[0], str):
        from .ownership import gateway_parser

        return gateway_parser(cells)
    if len(cells[0]) == 4:
        from app.application.pdf_parser import _parse_textract_text_pages

        from .ocr_columns import extraction

        return lambda *a, **kw: _parse_textract_text_pages(extraction(cells))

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


def _origin(sheet, i):
    cell = sheet.cell(i, 2)
    note = cell.comment.text if cell.comment else ""
    label = sheet.cell(i, 1).value
    if cell.value is None:
        return "unknown" if not note and label in {"Saldo anterior", "Saldo final"} else "invalid"
    if label == "Saldo final calculado na conversão":
        return "calculated" if not note else "invalid"
    if "manualmente" in note:
        return "manual"
    if "calculado a partir" in note or "calculado na análise" in note:
        return "calculated"
    if "documento" in note:
        return "document"
    return "analysis" if "análise original" in note else "unidentified"


def _published(storage, key, **destination):
    ofx = storage.get_convert_report_path(key, "ofx", **destination).read_text(encoding="cp1252")
    book = load_workbook(storage.get_convert_report_path(key, "xlsx"), data_only=True)
    sheet = book["Resumo"]
    return Published(
        tuple(exact_cents(c.value) if c.value is not None else None for c in sheet["B"][1:3]),
        tuple(exact_cents(v) for v in re.findall(r"<BALAMT>([^<\s]+)", ofx)),
        tuple(f"{v[:4]}-{v[4:6]}-{v[6:8]}" for v in re.findall(r"<DTASOF>([^<\s]+)", ofx)),
        ofx.count("<LEDGERBAL>"),
        tuple(exact_cents(c.value) if c.value is not None else None for c in book["Conversao"]["E"][1:]),
        sheet["B2"].comment is not None and "calculado" in sheet["B2"].comment.text,
        tuple(_origin(sheet, i) for i in (2, 3)),
    )


def inactive_cycle(case):
    from app.application.models import AnalysisData
    from app.application.storage_service import TempAnalysisStorage

    closing = case.original / 100 if case.original is not None else None
    data = AnalysisData("inactive", "pdf", "inactive.pdf", 0, 0, 0, 0, [], [], opening_balance=150,
                        closing_balance=closing, pdf_processing_metrics={"statement_no_activity": 1},
                        original_closing_reference={"date": "2031-05-31", "amount": str(closing)} if case.dated else None)
    with TemporaryDirectory(prefix="h3-inactive-") as directory:
        store = TempAnalysisStorage(Path(directory))
        store.save_analysis(data)
        store.apply_convert_edits(data.analysis_id, [], opening_balance=case.opening / 100,
                                  closing_balance=case.manual / 100 if case.manual is not None else None)
        return _published(store, data.analysis_id), _published(TempAnalysisStorage(Path(directory)), data.analysis_id,
                                                               bank_code="341")


def publication_cycle(data):
    from app.application.storage_service import TempAnalysisStorage

    def read(**destination):
        return _published(storage, data.analysis_id, **destination)

    with TemporaryDirectory(prefix="h3-ledger-") as directory:
        storage = TempAnalysisStorage(Path(directory))
        storage.save_analysis(data)
        initial = read()
        first = next(r for r in data.preview_transactions if r.amount > 0)
        storage.apply_convert_edits(data.analysis_id, [{"row_id": first.transaction_id, "date": first.date,
            "description": "PIX REVISTO", "credit": first.amount}])
        return initial, read(), read(bank_code=data.bank_code)


def _posting_keys(data):
    from app.application.storage_service import TempAnalysisStorage

    with TemporaryDirectory(prefix="h3-clock-") as directory:
        storage = TempAnalysisStorage(Path(directory))
        storage.save_analysis(data)
        ofx = storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")
        return tuple(zip(re.findall(r"<DTPOSTED>([0-9]{8})", ofx), re.findall(r"<FITID>([^<\s]+)", ofx), strict=True))


def observe(fmt, rows, *, publish=False, posting_keys=False):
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
    metrics = out.pdf_processing_metrics or {}
    selected = result.publication.by_sequence if result.publication else ()
    parts = out.document_parts or []
    blocks = (out.ofx_evidence or {}).get("blocks", {})
    owner = next(iter(blocks.values())) if len(blocks) == 1 else {}
    query = next((part.get("requested_period") or part.get("period") or {} for part in parts
                  if part.get("included_in_statement")), {})
    day_boxes = ()
    if fmt == "ocr" and rows[0] == "text":
        days = {(b["Page"], box["Left"], box["Top"]) for b in rows[1] if re.fullmatch(r"\d{2}", b.get("Text", ""))
                for box in [b["Geometry"]["BoundingBox"]]}
        day_boxes = tuple(tuple((r.page, r.left, r.top) for r in row.source_regions if (r.page, r.left, r.top) in days)
                          for row in out.preview_transactions)
        day_boxes = tuple(matches[0] if len(matches) == 1 else matches or None for matches in day_boxes)
    return Observation(
        facts(out.preview_transactions),
        tuple(Fact(r.date, exact_cents(r.amount), r.description, r.reference or "") for r in selected if r is not None),
        out.account_number or "",
        (out.pdf_processing_metrics or {}).get("export_recommendation", ""),
        opening=exact_cents(out.opening_balance) if out.opening_balance is not None else None,
        closing=exact_cents(out.closing_balance) if out.closing_balance is not None else None,
        checks=metrics.get("printed_balance_checks", 0),
        balance_alerts=tuple(i for i, row in enumerate(out.preview_transactions)
                             if "balance_consistency_failed" in row.warning_types),
        scheduled=metrics.get("scheduled_entries_excluded", 0),
        warnings=tuple(tuple(row.warning_types) for row in out.preview_transactions),
        differences=metrics.get("printed_interval_discrepancies"),
        validated=bool(metrics.get("financial_controls_validated")),
        published=publication_cycle(out) if publish else (),
        posting_keys=_posting_keys(out) if posting_keys else (),
        opening_source=out.original_opening_inferred_from,
        pages=tuple(row.source_page for row in out.preview_transactions),
        positions=tuple(exact_cents(row.running_balance) if row.running_balance is not None else None
                        for row in out.preview_transactions),
        bank=(out.bank_code, out.bank_branch, *owner.get("currencies", ())),
        requested=(query.get("start_date"), query.get("end_date")),
        cells=tuple((row.source_page, row.source_line) for row in out.preview_transactions), day_boxes=day_boxes,
        excluded=tuple((row["date"], row["page"]) for part in out.document_parts or []
                       if part.get("included_in_statement") is False and (
                           part.get("reason") == "post_period_entries" and part.get("requires_review")
                           or part.get("reason") == "separate_table_after_period_totals" and part.get("role") == "recent")
                       for row in part["occurrences"]),
        mismatch="financial_validation_failed" in (out.pdf_processing_metrics or {}).get("canonical_warning_types_list", []),
    )


def check(case):
    doc = build(case)
    if "PF35" in doc.properties:
        from .clocks import clock

        with clock(0):
            peer = observe(case.fmt, doc.rows, posting_keys=True)
        with clock(case.variant):
            out = observe(case.fmt, doc.rows, posting_keys=True)
        return judge(doc, out, peer)
    peer = None
    if case.variant and (case.kind != "binding" or "PF04" in doc.properties):
        control = build(replace(case, variant=0))
        if (control.expected != doc.expected or control.account != doc.account
                or getattr(control, "bounds", None) != getattr(doc, "bounds", None)
                or getattr(control, "mismatch", None) != getattr(doc, "mismatch", None)):
            raise ValueError("neutral transformation changed the reference")
        peer = observe(case.fmt, control.rows)
    out = observe(case.fmt, doc.rows, publish="PF22" in doc.properties)
    if "PF33" in doc.properties:
        out = replace(out, inactive=inactive_cycle(doc.witness))
    return judge(doc, out, peer)
