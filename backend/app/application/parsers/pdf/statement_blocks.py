"""Parse repeated statement scopes independently without losing physical provenance."""

import calendar
import re
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO

from app.application.document_type_classifier import BANK_STATEMENT, classify_document_type
from app.application.errors import PdfFinancialValidationError
from app.application.normalization.canonical_metrics import build_canonical_quality_metrics
from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.models import PdfParseResult
from app.application.parsers.pdf.sales_sections import VERIFIED_CASH_SECTION
from app.application.parsers.pdf.statement_owner import common_owner
from app.application.pdf_document_segmentation import _statement_header, segment_pdf_pages
from app.application.statement_period_history import statement_period_from_text

_DATE = r"\d{2}/\d{2}/\d{4}"
_MONTHS = "JAN FEV MAR ABR MAI JUN JUL AGO SET OUT NOV DEZ".split()
_FULL_MONTHS = "JANEIRO FEVEREIRO MARCO ABRIL MAIO JUNHO JULHO AGOSTO SETEMBRO OUTUBRO NOVEMBRO DEZEMBRO".split()
_COVER_MONTH = re.compile(r"\bEXTRATO (?:CONSOLIDADO(?: INTELIGENTE)?|MENSAL)\s+(" +
                          "|".join(_FULL_MONTHS) + r")\s*/\s*(20\d{2})\b")
_PAGE_FIELDS = {"page", "page_number", "source_page", "reference_page"}


@dataclass(frozen=True)
class StatementBlock:
    start: int
    stop: int
    period: tuple[str, str] | None


def document_period(text):
    # A standalone print timestamp is not a movement or the statement period.
    period_header = "\n".join(line for line in text.splitlines()
                              if not re.fullmatch(rf"\s*{_DATE}\s+\d{{2}}:\d{{2}}(?::\d{{2}})?\s*", line))
    header = _statement_header(period_header)
    period = statement_period_from_text(re.sub(r"\bATE\b", "A", re.sub(r"PERIODO\s*:\s*DE\s+", "PERIODO: ", header)))
    if period:
        return period["start_date"], period["end_date"]
    short = re.search(r"PERIODO:\s*(\d{2})\s+A\s+(\d{2})/(\d{2})/(\d{4})\b", header)
    try:
        if "EXTRATO CONSOLIDADO" in upper(text):
            initial = re.search(rf"SALDO INICIAL NO DIA ({_DATE}):?", upper(text))
            final = re.search(rf"SALDO FINAL NO DIA ({_DATE}):?", upper(text))
            if initial and final:
                return tuple(date.fromisoformat("-".join(reversed(match[1].split("/")))).isoformat()
                             for match in (initial, final))
        movement_period = re.search(rf"(?m)^\s*MOVIMENTACOES\s+DE\s+({_DATE})\s+A\s+({_DATE})\b",
                                    "\n".join(upper(line) for line in text.splitlines()))
        if movement_period:
            return tuple(date.fromisoformat("-".join(reversed(value.split("/")))).isoformat()
                         for value in movement_period.groups())
        labelled_month = re.search(r"\bPERIODO:\s*(" + "|".join(_FULL_MONTHS + _MONTHS) + r")/(20\d{2})\b", header)
        if labelled_month:
            names = _FULL_MONTHS if labelled_month[1] in _FULL_MONTHS else _MONTHS
            number, year = names.index(labelled_month[1])+1, int(labelled_month[2])
            return date(year, number, 1).isoformat(), date(year, number, calendar.monthrange(year, number)[1]).isoformat()
        if short:
            start, end, month, year = map(int, short.groups())
            return date(year, month, start).isoformat(), date(year, month, end).isoformat()
        # A monthly cover heading is scope evidence. Historical month tables
        # inside investments are not: require the statement title immediately
        # before the full month, within the pre-ledger header.
        cover_month = _COVER_MONTH.search(header)
        if cover_month:
            number, year = _FULL_MONTHS.index(cover_month[1])+1, int(cover_month[2])
            return date(year, number, 1).isoformat(), date(year, number, calendar.monthrange(year, number)[1]).isoformat()
        for line in text.splitlines():
            month = re.fullmatch(r"(?:EXTRATO MENSAL\s+)?(" + "|".join(_MONTHS) + r")[ /]+(20\d{2})", upper(line))
            if month:
                number, year = _MONTHS.index(month[1]) + 1, int(month[2])
                return date(year, number, 1).isoformat(), date(year, number, calendar.monthrange(year, number)[1]).isoformat()
    except ValueError:
        # Invalid evidence belongs to the reader's validation, never an invented scope.
        return None
    return None


def statement_blocks(pages, *, validate_identity=True, cash_periods=None):
    if len(pages) < 2:
        return []
    from app.application.parsers.pdf.positional_monthly_statements import positional_kind

    blocks, start, current, opening, positional_month = [], 0, None, None, None
    daily_header = None
    for index, text in enumerate(pages):
        normalized = upper(text)
        match = re.search(rf"({_DATE})\s+SALDO\s+(?:ANTERIOR|INICIAL)\b", normalized)
        opening_date = match[1] if match else None
        first_dated = next((upper(line) for line in text.splitlines() if re.match(rf"^\s*{_DATE}\b", line)), "")
        opening_starts_ledger = bool(re.match(rf"{_DATE}\s+SALDO\s+(?:ANTERIOR|INICIAL)\b", first_dated))
        positional = positional_kind(text)
        is_statement = (classify_document_type("page.pdf", b"", extracted_text=text).document_type == BANK_STATEMENT
                        or bool(positional) or bool(_COVER_MONTH.match(normalized)))
        if cash_periods is not None:
            period = cash_periods.get(index + 1)
        else:
            period = document_period(text) if is_statement else None
        if "NUBANK" in normalized and "MOVIMENTACOES" in normalized:
            from app.application.parsers.pdf.layout_specific.nubank_daily import daily_statement_header

            if daily := daily_statement_header(text):
                period, header = daily
                if validate_identity and daily_header is not None and header != daily_header:
                    raise PdfFinancialValidationError(
                        "Não foi possível confirmar se os lançamentos são da mesma conta. Confira os dados das contas no extrato."
                    )
                daily_header = header
        lot_date = re.search(r"(?m)^\s*\d{6,8}\s+\d{3}#?\s+(\d{2}/\d{2}/(?:\d{4}|\d{2}))\b",
                             "\n".join(upper(line) for line in text.splitlines()))
        month_key = lot_date[1][3:] if positional == "lot_origin" and lot_date else None
        positional_reset = month_key and positional_month and month_key != positional_month
        # An explicit entry without a range is an independent ledger after
        # a summary. Absence from the map still means ordinary continuation.
        new_ledger = (cash_periods is not None and index + 1 in cash_periods
                      and (period is None or (current is None and start + 1 in cash_periods)))
        changed = period is not None and current is not None and period != current
        # A recent section belongs to its own query. Its title *after*
        # a fresh monthly opening cannot invalidate that opening.
        heading = normalized[:match.start()] if match else ""
        new_query = ("EXTRATO DE:" in heading and "ENTRE " in heading
                     and "ULTIMOS LANCAMENTOS" not in heading)
        dated_reset = (period is None and current is None and opening_date and opening
                       and opening_date != opening and opening_starts_ledger
                       and ("ULTIMOS LANCAMENTOS" not in normalized or new_query))
        if index and opening_starts_ledger and (changed or dated_reset):
            from app.application.parsers.pdf.bradesco_monthly import SIGNED_GRID

            # A control with a movement AND a position cannot silently
            # open a headerless block and lose its conflicting amount.
            if (len(re.findall(r"\d,\d{2}\s*[CD]\b", first_dated)) >= 2
                    and any(SIGNED_GRID.fullmatch(upper(s)) for s in pages[start].splitlines())):
                raise PdfFinancialValidationError(
                    "Não foi possível distinguir o saldo inicial de um lançamento. Confira os valores no extrato.")
        if index and (changed or dated_reset or positional_reset or new_ledger):
            blocks.append(StatementBlock(start, index, current))
            start, opening = index, None
        if period or new_ledger:
            current = period
        if opening_date:
            opening = opening_date
        if month_key:
            positional_month = month_key
    if not blocks:
        return []
    blocks.append(StatementBlock(start, len(pages), current))
    # Owner identity and annex rules remain independent of document periods.
    if validate_identity:
        segment_pdf_pages(pages)
    return blocks


def shift_pages(value, offset):
    if is_dataclass(value):
        return replace(value, **{field.name: getattr(value, field.name) + offset
            if field.name in _PAGE_FIELDS and isinstance(getattr(value, field.name), int)
            else shift_pages(getattr(value, field.name), offset) for field in fields(value)})
    if isinstance(value, dict):
        return {key: item + offset if key in _PAGE_FIELDS and isinstance(item, int)
                else shift_pages(item, offset) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return type(value)(shift_pages(item, offset) for item in value)
    return value


def slice_extraction(extraction, block):
    return replace(extraction, pages=[shift_pages(page, -block.start) for page in sorted(
        extraction.pages, key=lambda p: p.page_number) if block.start < page.page_number <= block.stop])


def parse_cash_continuation(pages, block, periods, *, source=None, raw=None):
    """A split must not discard the columns proved on the preceding pages."""
    if not block.start or not periods or block.start + 1 not in periods:
        return None
    from app.application.parsers.pdf.reviewed_cash_columns import (
        parse_reviewed_cash,
        reviewed_cash_kind,
        supports_reviewed_cash_columns,
    )

    local = pages[block.start:block.stop]
    kind = reviewed_cash_kind("\n".join(local))
    if not kind or kind != reviewed_cash_kind("\n".join(pages)):
        return None
    if source is None:
        from app.application.parsers.pdf.native_table_source import read_native_table_source

        source = read_native_table_source(raw)
    if supports_reviewed_cash_columns(source, kind):
        return None
    # A different printed layout cannot inherit the old one.
    if any(upper(line.text) in {"DATA", "DOCUMENTO", "HISTORICO", "VALOR"} for line in source.pages[0].lines):
        return None
    from app.application.parsers.pdf.statement_review import apply_statement_review, statement_review_attempt
    from app.application.pdf_parser import _build_verified_statement_result

    with statement_review_attempt():
        result = apply_statement_review(_build_verified_statement_result(parse_reviewed_cash(source, kind), local))
    return replace(result, source_extraction=source, source_layout_lines=tuple(tuple(page.lines) for page in source.pages),
                   parse_metrics={**result.parse_metrics, "physical_row_order": 1})


def parse_native_blocks(raw, pages, parse):
    from app.application.parsers.pdf.reviewed_cash_columns import cash_block_periods

    periods = cash_block_periods(pages, raw=raw)
    blocks = statement_blocks(pages, cash_periods=periods)
    if not blocks:
        return None
    from pypdf import PdfWriter

    from app.application.parsers.pdf.reader import open_pdf_reader

    reader = open_pdf_reader(BytesIO(raw))
    from app.application.parsers.pdf.native_cash_columns import BRADESCO_MONTHLY, _kind, parse_native_cash_columns

    inherited_kind = _kind(pages)
    if inherited_kind == BRADESCO_MONTHLY:
        from app.application.parsers.pdf.bradesco_monthly import section_transition

        # Do not split a title from its own opening before the grid can
        # distinguish an independent section from a continuation.
        grouped = [blocks[0]]
        for block in blocks[1:]:
            if section_transition(pages[block.start - 1], pages[block.start]):
                grouped[-1] = replace(grouped[-1], stop=block.stop)
            else:
                grouped.append(block)
        if len(grouped) == 1:
            return None
        blocks = grouped
    results = []
    for block in blocks:
        writer = PdfWriter()
        for page in reader.pages[block.start:block.stop]:
            writer.add_page(page)
        if reader.metadata:
            writer.add_metadata({key: value for key, value in reader.metadata.items() if isinstance(value, str)})
        buffer = BytesIO()
        writer.write(buffer)
        local_pages = pages[block.start:block.stop]
        continued_cash = parse_cash_continuation(pages, block, periods, raw=buffer.getvalue())
        if continued_cash is not None:
            results.append(continued_cash)
        elif block.start and inherited_kind == BRADESCO_MONTHLY and _kind(local_pages) is None:
            # The original document proves the account/layout. A continued
            # ledger need not repeat its bank title, but must retain its columns.
            from app.application.pdf_parser import _build_verified_statement_result

            continued = parse_native_cash_columns(buffer.getvalue(), local_pages, inherited_kind=inherited_kind)
            if continued is None:
                raise PdfFinancialValidationError("Não foi possível associar as colunas do bloco de continuação.")
            statement, source = continued
            results.append(_build_verified_statement_result(statement, source))
        else:
            results.append(parse(buffer.getvalue()))
    if inherited_kind == BRADESCO_MONTHLY and (
            any("ULTIMOS LANCAMENTOS" in upper(pages[b.start]) for b in blocks[1:])
            or any(p.get("reason") == "post_period_entries" for result in results for p in result.document_parts or [])):
        from app.application.parsers.pdf.bradesco_monthly import verify_monthly_owners

        verify_monthly_owners(results)
    return combine_statement_results(results, blocks, pages, document_hash=sha256(raw).hexdigest())


def _bounds(result):
    metrics = result.parse_metrics
    if metrics.get("balance_bounds_unavailable") or metrics.get("opening_balance_ambiguous"):
        return None
    for prefix in ("verified", "printed", "native_cash"):
        if f"{prefix}_opening_balance" in metrics and f"{prefix}_closing_balance" in metrics:
            return Decimal(str(metrics[f"{prefix}_opening_balance"])), Decimal(str(metrics[f"{prefix}_closing_balance"]))
    return None


def combine_verified_blocks(statement, pages, build):
    """Reuse continuity policy for scopes within pages, without shifting sources."""
    results, blocks = [], []
    for part, period in statement.blocks:
        result = build(part, pages)
        result = replace(result, document_parts=[{
            "id": "ledger", "included_in_statement": True,
            "pages": sorted({row.source_page for row in part.rows}),
        }])
        results.append(result)
        blocks.append(StatementBlock(0, len(pages), period))
    combined = combine_statement_results(results, blocks, pages)
    # All scopes refer to the same original extraction, not copied PDF pages.
    return replace(combined, extracted_text=statement.visual_text or "\n".join(pages),
                   source_page_texts=tuple(pages), source_layout_lines=None)


def combine_statement_results(results, blocks, pages, *, original_extraction=None, document_hash=""):
    if any(result.financial_document is not None for result in results):
        raise PdfFinancialValidationError("Os blocos têm representações financeiras diferentes e precisam de conferência de escopo.")
    canonical, transactions, parts, source_pages, source_lines, extracted_pages = [], [], [], [], [], []
    for index, (result, block) in enumerate(zip(results, blocks, strict=True), 1):
        shifted = shift_pages(result, block.start)
        for row in shifted.canonical_transactions or []:
            canonical.append(replace(row, source_sequence=len(canonical)+1,
                source_line_refs=tuple((page + block.start, line) for page, line in row.source_line_refs)))
        transactions.extend(result.transactions)
        source_pages.extend(result.source_page_texts or pages[block.start:block.stop])
        source_lines.extend(shifted.source_layout_lines or [()] * (block.stop-block.start))
        if shifted.source_extraction:
            extracted_pages.extend(shifted.source_extraction.pages)
        parts.append({"id": f"statement-{index}", "document_type": "bank_statement",
            "pages": sorted({page + block.start for part in result.document_parts or []
                             if part.get("included_in_statement") for page in part["pages"]})
                     if result.document_parts else list(range(block.start+1, block.stop+1)), "included_in_statement": True,
            "requires_review": result.parse_metrics.get("export_recommendation") == "review_recommended",
            "period": {"start_date": block.period[0], "end_date": block.period[1], "basis": "document_metadata"} if block.period else None,
            "opening_balance": float(_bounds(result)[0]) if _bounds(result) else None,
            "closing_balance": float(_bounds(result)[1]) if _bounds(result) else None})
        if result.parse_metrics.get("opening_inferred_from"):
            parts[-1].update(opening_origin="inferred", opening_inferred_from=result.parse_metrics["opening_inferred_from"])
        controls = [control for part in shifted.document_parts or [] for control in part.get("balance_controls", [])
                    if control.get("origin") == "printed"]
        if controls:
            parts[-1]["balance_controls"] = controls
        for annex in result.document_parts or []:
            if not annex.get("included_in_statement"):
                if annex.get("reason") in {"post_period_entries", "separate_table_after_period_totals"}:
                    annex = shift_pages(annex, block.start)
                parts.append({**annex, "id": f"statement-{index}-{annex['id']}",
                              "pages": [page + block.start for page in annex["pages"]]})
    metrics = dict(results[0].parse_metrics)
    if original_extraction and all(result.parse_metrics.get("physical_row_order") for result in results):
        from app.application.parsers.pdf.statement_completeness import validate_statement_completeness

        # Rechecking the concatenated LINE stream can erase a proven month
        # boundary and mistake two independent 1/1 counters for missing pages.
        metrics["document_coverage_validated"] = int(not any(
            validate_statement_completeness(pages[block.start:block.stop]) for block in blocks))
    for key in set().union(*(result.parse_metrics for result in results)):
        if key.endswith(("_count", "_transactions_count", "_candidates_count")) or key in {
                "balance_consistency_checked", "balance_consistency_failed", "printed_balance_checks",
                "scheduled_entries_excluded", "non_cash_entries_excluded", "ocr_unresolved_rows"}:
            values = [result.parse_metrics.get(key, 0) for result in results]
            if all(isinstance(value, (int, float)) for value in values):
                metrics[key] = sum(values)
    for key in ("partial_statement", "statement_validation_failed", "opening_balance_ambiguous", "document_period_unavailable",
                "textract_used", "textract_attempted", "native_text_detected"):
        metrics[key] = max(int(result.parse_metrics.get(key, 0)) for result in results)
    # The first block's selection reason alone can hide a later sales exclusion.
    if metrics.get("sales_rows_excluded_count"):
        metrics["parser_selection_reason"] = VERIFIED_CASH_SECTION
    balances = [_bounds(result) for result in results]
    contiguous = (all(block.period and block.period[0] <= block.period[1] for block in blocks) and all(balances)
                  and all(result.parse_metrics.get("financial_controls_validated") for result in results))
    if contiguous:
        contiguous = all(date.fromisoformat(right.period[0]) == date.fromisoformat(left.period[1]) + timedelta(days=1)
            and balances[i][1] == balances[i+1][0] for i, (left, right) in enumerate(zip(blocks, blocks[1:])))
    for key in ("ledger_date", "ledger_amount", "document_start", "document_end",
                "verified_opening_balance", "verified_closing_balance", "printed_opening_balance", "printed_closing_balance",
                "terminal_posting_balance", "closing_balance_unavailable",
                "derived_opening_balance", "opening_inferred_from", "native_cash_opening_balance", "native_cash_closing_balance"):
        metrics.pop(key, None)
    metrics.update(statement_blocks_count=len(blocks), page_count=len(pages),
        statement_no_activity=int(not transactions and all(result.parse_metrics.get("statement_no_activity") for result in results)),
        extracted_char_count=sum(map(len, pages)), flattened_line_count=sum(len(page.splitlines()) for page in pages),
        financial_controls_validated=int(contiguous and all(
            result.parse_metrics.get("financial_controls_validated") for result in results)),
        statement_rows_expected=len(canonical), statement_rows_parsed=len(canonical), statement_row_coverage_rate=1.0,
        balance_bounds_unavailable=int(not contiguous))
    excluded = sum(len(part["occurrences"]) for part in parts if part.get("reason") == "post_period_entries")
    if excluded:
        expected = len(canonical) + excluded
        metrics.update(statement_rows_expected=expected, statement_row_coverage_rate=len(canonical) / expected)
    if contiguous:
        metrics.update(verified_opening_balance=float(balances[0][0]), verified_closing_balance=float(balances[-1][1]))
        last = results[-1].parse_metrics
        if last.get("ledger_date") and "ledger_amount" in last:
            metrics.update(ledger_date=last["ledger_date"], ledger_amount=last["ledger_amount"])
        if any(result.parse_metrics.get("export_recommendation") == "review_recommended" for result in results):
            metrics.update(export_recommendation="review_recommended", export_recommendation_reason=next(
                result.parse_metrics.get("export_recommendation_reason", "statement_block_review")
                for result in results if result.parse_metrics.get("export_recommendation") == "review_recommended"))
    else:
        if canonical:
            canonical[0] = replace(canonical[0], warnings=list(dict.fromkeys([
                *canonical[0].warnings, "manual_review_recommended", "statement_blocks_not_contiguous"])))
        metrics.update(export_recommendation="review_recommended", export_recommendation_reason="statement_blocks_not_contiguous",
                       balance_validation_status="review_required", confidence_band="low")
        for part in parts:
            part["requires_review"] = True
    metrics.update(build_canonical_quality_metrics(canonical))
    extraction = original_extraction
    if extraction is None and len(extracted_pages) == len(pages) and results[0].source_extraction:
        extraction = replace(results[0].source_extraction, document_hash=document_hash, pages=extracted_pages)
    # Retain the reader's partition before aggregate metrics discard local
    # observations. Counts refer to unfiltered transactions, never edited rows.
    evidence = tuple({
        "count": len(result.transactions),
        "document_start": result.parse_metrics.get("document_start"),
        "document_end": result.parse_metrics.get("document_end"),
        **({"posting_currency": result.parse_metrics["posting_currency"]} if result.parse_metrics.get("posting_currency") else {}),
        "validated": bool(result.parse_metrics.get("financial_controls_validated")
                          and not result.parse_metrics.get("statement_validation_failed")),
        "ledger_date": result.parse_metrics.get("ledger_date"),
        "ledger_amount": result.parse_metrics.get("ledger_amount"),
    } for result in results)
    return PdfParseResult(transactions=transactions, canonical_transactions=canonical, layout=results[0].layout,
        block_evidence=evidence, statement_owner=common_owner(results),
        extracted_text="\n".join(result.extracted_text for result in results), source_page_texts=tuple(source_pages),
        source_layout_lines=tuple(source_lines) if any(source_lines) else None, source_extraction=extraction,
        parse_metrics=metrics, document_parts=parts)
