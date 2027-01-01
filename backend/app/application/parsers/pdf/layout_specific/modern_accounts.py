from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.application.errors import InvalidFileContentError, PdfFinancialValidationError
from app.application.normalization.date import STATEMENT_DATE_TOKEN
from app.application.normalization.pdf_amount_tokens import (
    AmountToken,
    find_amount_tokens,
    has_explicit_amount_sign,
    parse_pdf_amount,
)
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import is_amount_only_row, is_date_only_row
from app.application.parsers.pdf.grid_controls import grid_control, table_controls
from app.application.parsers.pdf.layout_specific.business_columns import Grid, business_section, row_words
from app.application.parsers.pdf.layout_specific.contract import (
    LayoutSpecificParseContext,
    LayoutSpecificParseResult,
)
from app.application.parsers.pdf.layout_specific.shared import (
    build_parsed_transaction,
    normalize_text,
)
from app.application.parsers.pdf.models import _ParsedTransaction, _PdfLine
from app.application.parsers.pdf.statement_columns import ambiguous, checked_value, is_statement_control, printed_sign
from app.application.parsers.posting_authority import Execution, PostingScope, execution, include_posting

BRADESCO_EMPRESAS_LAYOUT = "bradesco_empresas_negocios_extrato_lancamentos_v1"
SICREDI_MODERN_LAYOUT = "sicredi_extrato_conta_corrente_moderno_movimentacoes_v1"
PICPAY_GROUPED_LAYOUT = "picpay_extrato_conta_grouped_2025_v1"
NEON_MODERN_LAYOUT = "neon_extrato_por_periodo_moderno_v1"
BANCO_BV_GROUPED_LAYOUT = "banco_bv_extrato_periodo_grouped_v1"
BANCO_BV_CURRENT_ACCOUNT_LAYOUT = "banco_bv_extrato_conta_corrente_saldo_dia_v1"

_ALL_LAYOUTS = frozenset(
    {
        BRADESCO_EMPRESAS_LAYOUT,
        SICREDI_MODERN_LAYOUT,
        PICPAY_GROUPED_LAYOUT,
        NEON_MODERN_LAYOUT,
        BANCO_BV_GROUPED_LAYOUT,
        BANCO_BV_CURRENT_ACCOUNT_LAYOUT,
    }
)
_DATE_AT_START_PATTERN = re.compile(
    rf"^\s*(?P<date>{STATEMENT_DATE_TOKEN})(?=\s|$)(?P<rest>.*)$",
    flags=re.IGNORECASE,
)
_DATE_ANY_PATTERN = re.compile(
    rf"(?<!\d)(?P<date>{STATEMENT_DATE_TOKEN})(?!\d)",
    flags=re.IGNORECASE,
)
_TIME_AT_START_PATTERN = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?\s+")
_SUMMARY_PREFIXES = (
    "SALDO",
    "TOTAL",
    "LIMITE",
    "DISPONIVEL",
    "LANCAMENTOS FUTUROS",
    "MOVIMENTACOES DE",
)
_POSITIVE_DESCRIPTION_HINTS = (
    "CREDITO",
    "PIX RECEBIDO",
    "RECEBIMENTO",
    "DEPOSITO",
    "RESGATE",
    "ESTORNO RECEBIDO",
)
_NEGATIVE_DESCRIPTION_HINTS = (
    "DEBITO",
    "PIX ENVIADO",
    "PAGAMENTO",
    "APLICACAO",
    "TARIFA",
    "ENCARGO",
    "SAIDA",
)


@dataclass(frozen=True, slots=True)
class ModernAccountLayoutParser:
    layout_names: frozenset[str] = _ALL_LAYOUTS

    def parse(
        self,
        *,
        layout_name: str,
        lines: list[_PdfLine],
        context: LayoutSpecificParseContext,
    ) -> LayoutSpecificParseResult | None:
        controls = []
        scope = PostingScope()
        if layout_name == BRADESCO_EMPRESAS_LAYOUT:
            rows = _parse_bradesco_rows(lines, context, controls, scope)
        elif layout_name == SICREDI_MODERN_LAYOUT:
            rows = _parse_sicredi_rows(lines)
        elif layout_name in {PICPAY_GROUPED_LAYOUT, BANCO_BV_GROUPED_LAYOUT}:
            rows = _parse_grouped_long_date_rows(lines)
        elif layout_name == BANCO_BV_CURRENT_ACCOUNT_LAYOUT:
            rows = _parse_bv_current_account_rows(lines)
        elif layout_name == NEON_MODERN_LAYOUT:
            rows = _parse_neon_rows(lines)
        else:
            return None

        if not rows:
            return None
        if layout_name != BRADESCO_EMPRESAS_LAYOUT:
            detached = table_controls(lines)
            if any(c.date for c in detached):
                controls = detached
        return LayoutSpecificParseResult(
            rows=rows,
            selected_parser="layout_specific_modern_accounts",
            selection_reason=f"layout_specific_modern_accounts:{layout_name}",
            ledger_controls=tuple(controls),
            metrics=scope.metrics(),
        )


def _business_control(text):
    label = normalize_text(text).rstrip(":")
    return is_statement_control(label) or label in {
        "TOTAL", "TOTAL DO DIA", "SUBTOTAL", "TOTAL DE CREDITOS", "TOTAL DE DEBITOS", "SALDO TOTAL", "SALDO BLOQUEADO",
    }


def _parse_bradesco_rows(lines: list[_PdfLine], context: LayoutSpecificParseContext, controls, scope) -> list[_ParsedTransaction]:
    rows = []
    statuses = []
    evidence = row_words(context)
    untyped = Grid(("date", "memo", "value", "balance"), ())
    grid = pending = None
    interrupted = False
    owner = None
    page = 0
    consumed = None
    for index, line in enumerate(lines):
        if consumed and (line.page_number, line.line_number) <= consumed:
            continue
        if page != line.page_number:
            scope.finish_omission()
        if page and line.page_number > page + 1:
            if pending:
                raise ambiguous(page)
            interrupted |= grid is not None
            grid = None
        page = line.page_number
        label = normalize_text(line.text)
        words = evidence.get((page, line.line_number), ())
        account = re.fullmatch(r"(?:AG(?:ENCIA)?[.: ]+([\d-]+)\s*[|/]?\s*)?(?:CONTA(?: CORRENTE)?|CC)[.: ]+([\d.-]+)", label)
        if account:
            scope.finish_omission()
            if pending or ((rows or owner) and owner != account.groups()):
                raise ambiguous(page)
            if (rows and grid and grid.starts and not interrupted and rows[-1].source_page + 1 == page
                    and line.line_number == 1):
                # Repeat of this ledger. Each following field still has to
                # fit the previous page's physical column boundaries.
                continue
            owner = account.groups()
            grid, interrupted = None, bool(rows)
            continue
        if re.fullmatch(r"PAGINA \d+(?:(?: DE | ?/ ?)\d+)?", label):
            scope.finish_omission()
            continue
        section = business_section(label, scope.excluded, page)
        if section is not None:
            if pending:
                raise ambiguous(page)
            scope.transition(label, excluded=section)
            grid, interrupted = None, bool(rows)
            continue
        header = Grid.header(line.text, words, page)
        if header:
            scope.finish_omission()
            if pending and (pending[2].page_number + 1 != page or not grid or header.roles != grid.roles
                            or bool(header.starts) != bool(grid.starts)):
                raise ambiguous(page)
            grid, interrupted = header, False
            continue
        if scope.excluded:
            match = _DATE_AT_START_PATTERN.match(line.text)
            if grid and "status" in grid.roles:
                # Even a future section cannot erase a conflicting status
                # cell. Never treat the document number or amount as a memo.
                cells = grid.cells_for_row(words, page) if grid.starts else None
                if match:
                    fields = grid.positioned(cells, page, None)[1] if cells else grid.compact(match["rest"], page, words)
                    if execution(fields.status) is not Execution.EXCLUDED:
                        raise PdfFinancialValidationError(
                            f"Confira a situação da operação na página {page}. A seção não confirma se houve débito ou crédito."
                        )
                    scope.start_omission(fields.memo)
                elif cells and {role for role, text in cells.items() if text} <= {"memo", "note"}:
                    scope.extend_omission(cells["memo"] + " " + cells.get("note", ""))
                elif not _business_control(label):
                    raise ambiguous(page)
            elif match:
                scope.start_omission(match["rest"])
            else:
                scope.extend_omission(line.text)
            continue

        if observation := grid_control(lines, index):
            if pending:
                raise ambiguous(page)
            controls.append(observation)
            consumed = observation.page, observation.line
            continue
        match = _DATE_AT_START_PATTERN.match(line.text)
        body = match["rest"] if match else line.text
        tokens = find_amount_tokens(body)
        control = normalize_text(_remove_amount_tokens(body, tuple(tokens)))
        if _business_control(control):
            if pending:
                raise ambiguous(page)
            continue
        if not match and not pending and re.match(r"DISPONIVEL EM \d", label):
            continue
        positioned = bool(grid and grid.starts)
        cells = grid.cells_for_row(words, page) if positioned else None
        head = None
        refs = ()
        if pending:
            if match:
                raise ambiguous(page)
            date, start, source, head = pending
            pending = None
            refs = ((source.page_number, source.line_number), (page, line.line_number))
            rest = f"{start} {line.text}"
        else:
            if not match and not positioned and tokens:
                match = _DATE_ANY_PATTERN.search(line.text)
            if not match:
                if grid and tokens:
                    raise ambiguous(page)
                if positioned and rows and words and rows[-1].source_page == page:
                    if {k for k, v in cells.items() if v} == {"memo"}:
                        previous = rows[-1]
                        links = previous.source_line_refs or ((page, previous.source_line),)
                        tx = previous.transaction
                        rows[-1] = replace(previous, transaction=replace(tx, description=tx.description + " " + cells["memo"]),
                                           source_line_refs=(*links, (page, line.line_number)))
                        continue
                if grid:
                    interrupted = True
                    grid = None
                continue
            date = _safe_parse_date(match["date"])
            if not date or interrupted:
                raise ambiguous(page)
            source = line
            rest = (line.text[:match.start("date")] + line.text[match.end("date"):]).strip()
            if (cells is not None and not (cells["value"] or cells.get("balance"))) or (
                    cells is None and not find_amount_tokens(rest)):
                pending = (date, rest, line, cells)
                continue
        if positioned:
            printed_date, fields = grid.positioned(cells, page, head)
            if _safe_parse_date(printed_date) != date:
                raise ambiguous(page)
        else:
            fields = (grid or untyped).compact(rest, page, words)
        if _business_control(fields.memo):
            continue
        if not fields.memo or not fields.value:
            raise ambiguous(page)
        statuses.append(() if fields.status is None else (fields.status,))
        typed = grid and "kind" in grid.roles
        if typed:
            amount = fields.signed_value(page)
            explicit = True
        else:
            amount = checked_value(fields.value, page)
            explicit = printed_sign(fields.value)
            if not explicit:
                token = AmountToken(fields.value, 0, len(fields.value))
                amount, _ = _resolve_signed_amount(token, description=fields.memo)
        rows.append(build_parsed_transaction(
            date=date, description=fields.memo, amount=amount, external_reference_id=fields.document or None,
            running_balance=checked_value(fields.balance, page) if fields.balance else None,
            source_page=source.page_number, source_line=source.line_number, source_line_refs=refs,
            has_explicit_amount_sign=explicit,
        ))
        if typed:
            rows[-1].transaction.confirmed_posting = True
        elif not explicit:
            rows[-1].warnings.append("manual_review_recommended")
    scope.finish_omission()
    if pending or not rows:
        raise ambiguous(page)
    selected = []
    for row, states in zip(rows, statuses, strict=True):
        try:
            if include_posting(row.transaction.description, states):
                selected.append(row)
            else:
                scope.unposted += 1
        except InvalidFileContentError as error:
            raise PdfFinancialValidationError(
                f"Não foi possível confirmar a efetivação de uma operação na página {row.source_page}. "
                "Confira a situação do lançamento no extrato."
            ) from error
    if not selected:
        raise PdfFinancialValidationError("O extrato não apresenta operações com efetivação confirmada.")
    return selected


def _parse_sicredi_rows(lines: list[_PdfLine]) -> list[_ParsedTransaction]:
    from app.application.parsers.pdf.modern_movement_blocks import parse_modern_movement_lines

    return parse_modern_movement_lines(lines).rows


def _parse_grouped_long_date_rows(lines: list[_PdfLine]) -> list[_ParsedTransaction]:
    current_date: str | None = None
    rows: list[_ParsedTransaction] = []
    for line in lines:
        normalized = normalize_text(line.text)
        date_match = _DATE_AT_START_PATTERN.match(line.text)
        if date_match is not None and (
            not date_match.group("rest").strip() or "SALDO AO FINAL DO DIA" in normalized
        ):
            current_date = _safe_parse_date(date_match.group("date"))
            continue
        if current_date is None or _TIME_AT_START_PATTERN.match(line.text) is None:
            continue
        without_time = _TIME_AT_START_PATTERN.sub("", line.text, count=1)
        amount_tokens = tuple(find_amount_tokens(without_time))
        if not amount_tokens:
            continue
        amount_token = amount_tokens[-1]
        description = _remove_amount_tokens(without_time, amount_tokens)
        if _should_skip_description(description):
            continue
        amount, forced_sign = _resolve_signed_amount(amount_token, description=description)
        rows.append(
            _build_row(
                date=current_date,
                description=description,
                amount=amount,
                amount_token=amount_token,
                source=line,
                forced_sign=forced_sign,
            )
        )
    return rows


def _parse_bv_current_account_rows(lines: list[_PdfLine]) -> list[_ParsedTransaction]:
    rows: list[_ParsedTransaction] = []
    pages: dict[int, list[_PdfLine]] = {}
    for line in lines:
        pages.setdefault(line.page_number, []).append(line)

    current_date: str | None = None
    for page_lines in pages.values():
        page_rows, page_date = _parse_bv_columnar_page(
            page_lines,
            previous_date=current_date,
        )
        if page_rows:
            rows.extend(page_rows)
            current_date = page_date or current_date
            continue
        page_rows, current_date = _parse_bv_inline_page(
            page_lines,
            current_date=current_date,
        )
        rows.extend(page_rows)
    return rows


def _parse_bv_columnar_page(
    lines: list[_PdfLine],
    *,
    previous_date: str | None,
) -> tuple[list[_ParsedTransaction], str | None]:
    normalized = [normalize_text(line.text) for line in lines]
    document_start = next(
        (
            index
            for index, line in enumerate(lines)
            if re.fullmatch(r"\d{5,}", line.text.strip())
        ),
        None,
    )
    if document_start is None:
        return [], None

    transaction_dates = [
        parsed
        for line in lines[:document_start]
        if (parsed := _extract_bv_transaction_date(line.text)) is not None
    ]
    if not transaction_dates:
        return [], None

    description_header = next(
        (index for index, value in enumerate(normalized[:document_start]) if value == "LANCAMENTO"),
        None,
    )
    first_date_index = next(
        (
            index
            for index, line in enumerate(lines[:document_start])
            if _extract_bv_transaction_date(line.text) is not None
        ),
        None,
    )
    if first_date_index is None:
        return [], None
    description_start = description_header + 1 if description_header is not None else first_date_index
    descriptions = _group_bv_descriptions(lines[description_start:document_start])
    documents = [
        line.text.strip()
        for line in lines[document_start:]
        if re.fullmatch(r"\d{5,}", line.text.strip())
    ]
    amount_lines = [
        line
        for line in lines[document_start:]
        if is_amount_only_row(line.text)
    ]
    if not descriptions or len(descriptions) != len(amount_lines):
        return [], None

    balances: dict[str, float] = {}
    date_index = 0
    current_date = previous_date
    for (description_line, inline_date), amount_line in zip(descriptions, amount_lines, strict=True):
        description = description_line.text.strip()
        if inline_date is not None:
            current_date = inline_date
        elif normalize_text(description).startswith("SALDO DO DIA"):
            if len(transaction_dates) == 1:
                current_date = transaction_dates[0]
            else:
                if date_index >= len(transaction_dates):
                    return [], None
                current_date = transaction_dates[date_index]
                date_index += 1
        if normalize_text(description).startswith("SALDO DO DIA"):
            if current_date is None:
                return [], None
            balances[current_date] = parse_pdf_amount(amount_line.text.strip())

    rows: list[_ParsedTransaction] = []
    dates_seen: set[str] = set()
    current_date = previous_date
    date_index = 0
    document_index = 0
    for (description_line, inline_date), amount_line in zip(descriptions, amount_lines, strict=True):
        description = description_line.text.strip()
        if inline_date is not None:
            current_date = inline_date
        elif normalize_text(description).startswith("SALDO DO DIA"):
            if len(transaction_dates) == 1:
                current_date = transaction_dates[0]
            else:
                current_date = transaction_dates[date_index]
                date_index += 1
        if normalize_text(description).startswith("SALDO DO DIA") or current_date is None:
            continue
        if _should_skip_description(description):
            continue
        amount_token = AmountToken(
            value=amount_line.text.strip(),
            start=0,
            end=len(amount_line.text.strip()),
        )
        amount, forced_sign = _resolve_signed_amount(amount_token, description=description)
        external_reference_id = documents[document_index] if document_index < len(documents) else None
        document_index += 1
        running_balance = balances.get(current_date) if current_date not in dates_seen else None
        dates_seen.add(current_date)
        rows.append(
            _build_row(
                date=current_date,
                description=description,
                amount=amount,
                amount_token=amount_token,
                source=description_line,
                running_balance=running_balance,
                external_reference_id=external_reference_id,
                forced_sign=forced_sign,
            )
        )
    return rows, transaction_dates[-1]


def _group_bv_descriptions(
    lines: list[_PdfLine],
) -> list[tuple[_PdfLine, str | None]]:
    grouped: list[tuple[_PdfLine, str | None]] = []
    continuation_prefixes = ("REDE BANCARIA", "CORRESP BANCARIO", "COBRANCA PROPRIA")
    for line in lines:
        value = line.text.strip()
        normalized = normalize_text(value)
        if (
            not value
            or normalized in {"DATA", "LANCAMENTO"}
            or "DOCUMENTO" in normalized
            or is_date_only_row(value)
        ):
            continue
        inline_date = _extract_bv_transaction_date(value)
        if inline_date is not None and "SALDO DO DIA" in normalized:
            date_match = _DATE_AT_START_PATTERN.match(value)
            description = date_match.group("rest").strip() if date_match is not None else value
            grouped.append(
                (
                    _PdfLine(
                        text=description,
                        page_number=line.page_number,
                        line_number=line.line_number,
                    ),
                    inline_date,
                )
            )
            continue
        if normalized.startswith(continuation_prefixes) and grouped:
            previous_line, previous_date = grouped[-1]
            combined = _PdfLine(
                text=f"{previous_line.text.strip()} {value}",
                page_number=previous_line.page_number,
                line_number=previous_line.line_number,
            )
            grouped[-1] = (combined, previous_date)
            continue
        grouped.append((line, None))
    return grouped


def _parse_bv_inline_page(
    lines: list[_PdfLine],
    *,
    current_date: str | None,
) -> tuple[list[_ParsedTransaction], str | None]:
    rows: list[_ParsedTransaction] = []
    pending_description: list[str] = []
    pending_balance: float | None = None
    for line in lines:
        date = _extract_bv_transaction_date(line.text)
        if date is not None:
            current_date = date
        amount_tokens = tuple(find_amount_tokens(line.text))
        normalized = normalize_text(line.text)
        if date is not None and "SALDO DO DIA" in normalized and amount_tokens:
            pending_balance = parse_pdf_amount(amount_tokens[-1].value)
            pending_description.clear()
            continue
        if not amount_tokens:
            if _looks_like_bv_transaction_description(normalized):
                pending_description.append(line.text.strip())
            continue
        if current_date is None:
            continue

        amount_token = amount_tokens[-1]
        raw_description = _remove_amount_tokens(line.text, amount_tokens)
        raw_description = _DATE_AT_START_PATTERN.sub("", raw_description, count=1).strip()
        external_reference_match = re.search(r"\b(\d{5,})\s*$", raw_description)
        external_reference_id = (
            external_reference_match.group(1) if external_reference_match is not None else None
        )
        if external_reference_match is not None:
            raw_description = raw_description[: external_reference_match.start()].strip()
        description = " ".join((*pending_description, raw_description)).strip()
        pending_description.clear()
        if _should_skip_description(description):
            continue
        amount, forced_sign = _resolve_signed_amount(amount_token, description=description)
        rows.append(
            _build_row(
                date=current_date,
                description=description,
                amount=amount,
                amount_token=amount_token,
                source=line,
                running_balance=pending_balance,
                external_reference_id=external_reference_id,
                forced_sign=forced_sign,
            )
        )
        pending_balance = None
    return rows, current_date


def _extract_bv_transaction_date(value: str) -> str | None:
    match = _DATE_AT_START_PATTERN.match(value)
    if match is None or len(match.group("date")) != 10:
        return None
    return _safe_parse_date(match.group("date"))


def _looks_like_bv_transaction_description(normalized: str) -> bool:
    return normalized.startswith(("TARIFA", "RETE", "CORRESP BANCARIO", "CONVEY"))


def _parse_neon_rows(lines: list[_PdfLine]) -> list[_ParsedTransaction]:
    rows: list[_ParsedTransaction] = []
    for line in lines:
        date_match = _DATE_ANY_PATTERN.search(line.text)
        if date_match is None:
            continue
        date = _safe_parse_date(date_match.group("date"))
        if date is None:
            continue
        tail = line.text[date_match.end() :]
        tail_without_empty_card = re.sub(r"\s+-\s*$", "", tail)
        amount_tokens = tuple(find_amount_tokens(tail_without_empty_card))
        if not amount_tokens:
            continue
        amount_token = amount_tokens[0]
        balance_token = amount_tokens[1] if len(amount_tokens) > 1 else None
        description = " ".join(line.text[: date_match.start()].strip(" -|:").split())
        if _should_skip_description(description):
            continue
        amount, forced_sign = _resolve_signed_amount(amount_token, description=description)
        rows.append(
            _build_row(
                date=date,
                description=description,
                amount=amount,
                amount_token=amount_token,
                source=line,
                running_balance=(
                    parse_pdf_amount(balance_token.value) if balance_token is not None else None
                ),
                forced_sign=forced_sign,
            )
        )
    return rows


def _resolve_signed_amount(amount_token: AmountToken, *, description: str) -> tuple[float, bool]:
    raw_amount = parse_pdf_amount(amount_token.value)
    if has_explicit_amount_sign(amount_token.value):
        return raw_amount, False

    normalized_description = normalize_text(description)
    if any(token in normalized_description for token in _NEGATIVE_DESCRIPTION_HINTS):
        return -abs(raw_amount), True
    if any(token in normalized_description for token in _POSITIVE_DESCRIPTION_HINTS):
        return abs(raw_amount), True
    return raw_amount, False


def _remove_amount_tokens(text: str, amount_tokens: tuple[AmountToken, ...]) -> str:
    value = text
    for token in sorted(amount_tokens, key=lambda item: item.start, reverse=True):
        value = value[: token.start] + " " + value[token.end :]
    value = re.sub(r"(?:^|\s)[+\-]?\s*R\$\s*$", " ", value, flags=re.IGNORECASE)
    return " ".join(value.strip(" -|:").split())


def _should_skip_description(description: str) -> bool:
    normalized = normalize_text(description)
    return not normalized or normalized.startswith(_SUMMARY_PREFIXES)


def _safe_parse_date(raw_date: str) -> str | None:
    try:
        return parse_row_date(raw_date, fallback_year=None)
    except InvalidFileContentError:
        return None


def _build_row(
    *,
    date: str,
    description: str,
    amount: float,
    amount_token: AmountToken,
    source: _PdfLine,
    running_balance: float | None = None,
    external_reference_id: str | None = None,
    forced_sign: bool = False,
) -> _ParsedTransaction:
    return build_parsed_transaction(
        date=date,
        description=description,
        amount=amount,
        source_page=source.page_number,
        source_line=source.line_number,
        running_balance=running_balance,
        external_reference_id=external_reference_id,
        has_explicit_amount_sign=forced_sign or has_explicit_amount_sign(amount_token.value),
    )
