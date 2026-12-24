"""Require independently legible postings to survive a generic account reading."""
import re
from collections import Counter

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.pdf_amount_tokens import find_amount_tokens, has_explicit_amount_sign
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import match_tabular_date_prefix
from app.application.normalization.pdf_text_rules import should_skip_transaction_description
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import PdfParseResult
from app.application.parsers.pdf.statement_columns import ambiguous, checked_value, directional_value, is_statement_control

_GRID = re.compile(r"DATA (?:DESCRICAO|HISTORICO)(?: DOCUMENTO)? (CREDITO DEBITO|DEBITO CREDITO) SALDO")
_ACCOUNT = re.compile(r"^EXTRATO (?:DE )?CONTA CORRENTE\b")


def require_generic_statement_coverage(result: PdfParseResult) -> None:
    """Audit before publication. Do not manufacture missing rows or rewrite the reader's amounts."""
    metrics = result.parse_metrics or {}
    if (metrics.get("selected_parser") not in {"grouped", "inline", "tabular"}
            or metrics.get("parser_selection_reason") == "printed_statement_columns"):
        return
    available = Counter((row.source_page, row.date, row.amount) for row in result.canonical_transactions or ())
    account = False
    directions = None
    for page, text in enumerate(getattr(result, "source_page_texts", None) or (), 1):
        for line in text.splitlines():
            label = normalize_upper_text(line)
            if _ACCOUNT.match(label):
                account = result.layout.layout_name == "generic_statement_ptbr"
                directions = None
                continue
            if label.startswith("DATA "):
                grid = _GRID.fullmatch(label.replace(" (R$)", ""))
                directions = grid[1].split() if grid else None
                continue
            if not (account or directions):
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
            elif account and not directions and len(tokens) == 1 and has_explicit_amount_sign(tokens[0].value):
                value = checked_value(tokens[0].value, page)
            else:
                continue
            key = (page, parse_row_date(match["date"], fallback_year=None), value)
            if not available[key]:
                raise PdfFinancialValidationError(
                    f"Não foi possível confirmar todas as movimentações da página {page}. "
                    "A conversão foi interrompida para evitar valores incorretos. "
                    "Confira as datas e colunas do extrato ou use o OFX da instituição."
                )
            available[key] -= 1
