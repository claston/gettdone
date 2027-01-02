"""Require independently legible postings to survive a generic account reading."""
import re
from collections import Counter

from app.application.errors import PdfFinancialValidationError
from app.application.monetary_trace import observe
from app.application.normalization.pdf_amount_tokens import find_amount_tokens, has_explicit_amount_sign
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import is_date_only_row, match_tabular_date_prefix
from app.application.normalization.pdf_text_rules import should_skip_transaction_description
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import PdfParseResult
from app.application.parsers.pdf.statement_columns import (
    ACCOUNT_MOVEMENTS,
    ambiguous,
    checked_value,
    directional_value,
    is_statement_control,
    pending_section,
    printed_sign,
)

_GRID = re.compile(r"DATA (?:DESCRICAO|HISTORICO)(?: DOCUMENTO)? (CREDITO DEBITO|DEBITO CREDITO) SALDO")
_ACCOUNT = re.compile(r"^EXTRATO (?:DE )?CONTA CORRENTE\b")


# These signatures depend only on the source. Neither selection of a reader
# nor successful binding of its headers is evidence that every row survived.
_SPARSE = re.compile(
    r"DATA (?:HISTORICO|DESCRICAO) (?:MOVIMENTO SALDO(?: ATUAL| DISPONIVEL)?|VALOR SALDO (?:ATUAL|DISPONIVEL)"
    r"|SALDO(?: ATUAL| DISPONIVEL)? MOVIMENTO|SALDO (?:ATUAL|DISPONIVEL) VALOR)"
)
_OPERATION = re.compile(r"(?:TED|PIX|TRANSFERENCIA|TARIFA|ESTORNO|APLICACAO|RESGATE|DEBITO)\b")
_RECEIPT = re.compile(r"(?:PIX|TED|TRANSFERENCIA) RECEBID[OA]\b")


def _missing(page: int) -> PdfFinancialValidationError:
    observe("incomplete_coverage", veto=True, page=page)
    return PdfFinancialValidationError(
        f"Não foi possível confirmar todas as movimentações da página {page}. "
        "A conversão foi interrompida para evitar valores incorretos. "
        "Confira as datas e colunas do extrato ou use o OFX da instituição."
    )


def require_generic_statement_coverage(result: PdfParseResult) -> None:
    """Audit before publication. Do not manufacture missing rows or rewrite the reader's amounts."""
    metrics = result.parse_metrics or {}
    if metrics.get("unconfirmed_statement_year_count"):
        raise PdfFinancialValidationError(
            "Não foi possível confirmar o ano dos lançamentos. Confira o período e as datas no extrato."
        )
    bound = metrics.get("parser_selection_reason") == "printed_statement_columns"
    generic = metrics.get("selected_parser") in {"grouped", "inline", "tabular"} and not bound
    pages = getattr(result, "source_page_texts", None) or ()
    if not generic and not any(re.search(r"movimento|saldo|movimenta[çc]|lan[çc]amentos", p, re.I) for p in pages):
        return
    available = Counter((row.source_page, row.date, row.amount) for row in result.canonical_transactions or ())
    unsigned = Counter()
    pending = False
    account = False
    directions = None
    sparse = resumed = False
    for page, text in enumerate(pages, 1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for index, line in enumerate(lines):
            label = normalize_upper_text(line)
            if ACCOUNT_MOVEMENTS.fullmatch(label):
                resumed = True
                pending = False
                continue
            if bound or metrics.get("selected_parser") == "textract_table":
                if (section := pending_section(label)) is not None:
                    pending = section
                    continue
            if _ACCOUNT.match(label):
                sparse = resumed = False
                account = generic and result.layout.layout_name == "generic_statement_ptbr"
                directions = None
                continue
            if label.startswith(("DATA ", "DATE ")):
                header = label.replace(" (R$)", "")
                sparse = bool(_SPARSE.fullmatch(header))
                reversed_roles = " SALDO " in header and header.endswith((" MOVIMENTO", " VALOR"))
                grid = generic and _GRID.fullmatch(header)
                directions = grid[1].split() if grid else None
                continue
            if pending or not (account or directions or sparse or resumed):
                continue
            if resumed and is_date_only_row(line) and index + 2 < len(lines):
                if not _OPERATION.match(normalize_upper_text(lines[index + 1])):
                    continue
                line = " ".join(lines[index:index + 3])
            if not line[0].isdigit() and not generic:
                continue
            match = match_tabular_date_prefix(line)
            if not match or not re.search(r"\b\d{4}\b", match["date"]):
                continue
            rest = match["rest"]
            tokens = find_amount_tokens(rest)
            if not tokens or rest[tokens[-1].end:].strip():
                continue
            memo = rest[:tokens[0].start].strip()
            if is_statement_control(memo) or should_skip_transaction_description(memo):
                continue
            if directions and len(tokens) == 3:
                # The third field is a position. The other side must be an explicit zero.
                active = [(role, cell) for role, cell in zip(directions, tokens[:2], strict=True)
                          if checked_value(cell.value, page)]
                if len(active) != 1:
                    raise ambiguous(page)
                role, cell = active[0]
                value = directional_value(cell.value, "credit" if role == "CREDITO" else "debit", page)
            elif sparse and len(tokens) in (1, 2) and _OPERATION.match(normalize_upper_text(memo)):
                raw = tokens[-1 if reversed_roles else 0].value
                value = checked_value(raw, page)
                # A declared receipt must not be inverted by a later word
                # such as "pagamento" in the payer's narrative.
                if not printed_sign(raw) and not _RECEIPT.match(normalize_upper_text(memo)):
                    unsigned[page, parse_row_date(match["date"], fallback_year=None), value] += 1
                    continue
            elif ((account and not directions) or (resumed and _OPERATION.match(normalize_upper_text(memo)))) and (
                    len(tokens) == 1 and has_explicit_amount_sign(tokens[0].value)):
                value = checked_value(tokens[0].value, page)
            else:
                continue
            key = (page, parse_row_date(match["date"], fallback_year=None), value)
            if not available[key]:
                raise _missing(page)
            available[key] -= 1

    # Spend signed occurrences first, even when they come after an unsigned
    # amount of the same size. A copied source row cannot cover a second one.
    if unsigned and bound:
        seen = set()
        for row in result.canonical_transactions or ():
            key = (row.source_page, row.date, abs(row.amount))
            source = (*key, row.source_line)
            if key in unsigned and row.source_line is not None:
                if source in seen:
                    raise _missing(row.source_page)
                seen.add(source)
    for (page, date, magnitude), count in unsigned.items():
        remaining = available[page, date, magnitude]
        if magnitude:
            remaining += available[page, date, -magnitude]
        if remaining < count:
            raise _missing(page)
