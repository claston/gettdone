"""Require independently legible postings to survive a generic account reading."""
import re
from collections import Counter

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.pdf_amount_tokens import find_amount_tokens, has_explicit_amount_sign
from app.application.normalization.pdf_row_date_rules import parse_row_date
from app.application.normalization.pdf_row_match_rules import is_date_only_row, match_tabular_date_prefix
from app.application.normalization.pdf_text_rules import should_skip_transaction_description
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import PdfParseResult
from app.application.parsers.pdf.statement_columns import ambiguous, checked_value, directional_value, is_statement_control

_GRID = re.compile(r"DATA (?:DESCRICAO|HISTORICO)(?: DOCUMENTO)? (CREDITO DEBITO|DEBITO CREDITO) SALDO")
_ACCOUNT = re.compile(r"^EXTRATO (?:DE )?CONTA CORRENTE\b")


# These signatures depend only on the source. Neither selection of a reader
# nor successful binding of its headers is evidence that every row survived.
_SPARSE = re.compile(
    r"DATA (?:HISTORICO|DESCRICAO) (?:MOVIMENTO SALDO(?: ATUAL| DISPONIVEL)?|VALOR SALDO (?:ATUAL|DISPONIVEL)"
    r"|SALDO(?: ATUAL| DISPONIVEL)? MOVIMENTO|SALDO (?:ATUAL|DISPONIVEL) VALOR)"
)
_RESUME = re.compile(r"(?:MOVIMENTACOES|LANCAMENTOS) (?:DA|EM) CONTA(?: CORRENTE)?")
_OPERATION = re.compile(r"(?:TED|PIX|TRANSFERENCIA|TARIFA|ESTORNO|APLICACAO|RESGATE|DEBITO)\b")


def require_generic_statement_coverage(result: PdfParseResult) -> None:
    """Audit before publication. Do not manufacture missing rows or rewrite the reader's amounts."""
    metrics = result.parse_metrics or {}
    generic = (metrics.get("selected_parser") in {"grouped", "inline", "tabular"}
               and metrics.get("parser_selection_reason") != "printed_statement_columns")
    pages = getattr(result, "source_page_texts", None) or ()
    if not generic and not any(re.search(r"movimento|saldo|movimenta[çc]|lan[çc]amentos", p, re.I) for p in pages):
        return
    available = Counter((row.source_page, row.date, row.amount) for row in result.canonical_transactions or ())
    account = False
    directions = None
    sparse = resumed = False
    for page, text in enumerate(pages, 1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for index, line in enumerate(lines):
            label = normalize_upper_text(line)
            if _RESUME.fullmatch(label):
                resumed = True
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
            if not (account or directions or sparse or resumed):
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
                value = checked_value(tokens[-1 if reversed_roles else 0].value, page)
            elif ((account and not directions) or (resumed and _OPERATION.match(normalize_upper_text(memo)))) and (
                    len(tokens) == 1 and has_explicit_amount_sign(tokens[0].value)):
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
