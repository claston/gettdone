"""Bind printed columns in a simple account grid before generic reader selection."""
import re
from dataclasses import dataclass, replace

from app.application.errors import PdfFinancialValidationError
from app.application.normalization.pdf_amount_tokens import (
    AmountToken,
    find_amount_tokens,
    has_explicit_amount_sign,
    parse_amount_token,
)
from app.application.normalization.pdf_columnar_rules import apply_type_sign_hint, is_transaction_type_hint
from app.application.normalization.pdf_row_match_rules import is_amount_only_row, is_date_only_row, match_tabular_date_prefix
from app.application.normalization.pdf_tabular_rules import SelectedTabularAmount
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import _PdfLine

_VALUE = re.compile(r"DATA (?:HISTORICO|DESCRICAO)(?: (DOCUMENTO|DOC\.?))? (VALOR SALDO|SALDO VALOR)")
_CONTROL = re.compile(r"^(?:SALDO (?:ANTERIOR|INICIAL|FINAL|DO DIA|ATUAL|DISPONIVEL)|S A L D O|SALDO)$")
_DIRECTION = re.compile(r"(?:DATE DESCRIPTION (CREDIT DEBIT|DEBIT CREDIT)|DATA (?:HISTORICO|DESCRICAO) (CREDITO DEBITO|DEBITO CREDITO))")
_SUMMARY = re.compile(r"(?:CURRENT|OPENING|AVAILABLE|BEGINNING|CLOSING|ENDING) BALANCE")


def ambiguous(line: _PdfLine) -> PdfFinancialValidationError:
    return PdfFinancialValidationError(
        f"Não foi possível distinguir o valor ou o sinal de uma movimentação na página {line.page_number}. "
        "Para evitar valores incorretos, a conversão foi interrompida. "
        "Confira as colunas do extrato ou use o OFX da instituição."
    )


@dataclass(frozen=True)
class StatementColumns:
    roles: tuple[str, ...]
    starts: tuple[int, ...]
    document: bool = False
    typed: bool = False

    def select(self, line: _PdfLine, rest: str, tokens: list[AmountToken]) -> SelectedTabularAmount:
        first = tokens[0]
        if rest[tokens[-1].end:].strip() or len(tokens) > len(self.roles):
            raise ambiguous(line)
        if self.typed or "credit" in self.roles:
            if self.typed:
                kind = rest[:first.start].split(maxsplit=1)
                if len(kind) != 2 or not is_transaction_type_hint(kind[0]):
                    raise ambiguous(line)
                direction = "credit" if apply_type_sign_hint(1, kind[0]) > 0 else "debit"
            else:
                direction = self.column(line, first)
                if len(tokens) != 1 or not direction:
                    raise ambiguous(line)
            value = parse_amount_token(first)
            if has_explicit_amount_sign(first.value) and value and (value > 0) != (direction == "credit"):
                raise ambiguous(line)
            return SelectedTabularAmount(first, direction, first.start)
        if len(tokens) == 1:
            # A compact text stream has no coordinates. In a spaced grid a
            # lone observation aligned under Saldo cannot be used as cash.
            if self.starts and self.column(line, first) == "balance":
                raise ambiguous(line)
            return SelectedTabularAmount(first, "amount", first.start)
        if rest[first.end:tokens[1].start].strip():
            raise ambiguous(line)
        amount, balance = tokens if self.roles[0] == "amount" else reversed(tokens)
        return SelectedTabularAmount(amount, "amount", first.start, balance)

    def column(self, line: _PdfLine, token: AmountToken) -> str | None:
        start = line.text.find(token.value, len(line.text) - len(line.text.lstrip()))
        if "  " not in line.text[:start] or not self.starts:
            return None
        distances = [abs(position - start) for position in self.starts]
        if distances[0] == distances[1]:
            raise ambiguous(line)
        return self.roles[distances.index(min(distances))]


def _header(text: str) -> StatementColumns | None:
    normalized = normalize_upper_text(text)
    cleaned = re.sub(r" \(R\$\)", "", normalized)
    if cleaned in {"DATE TYPE DESCRIPTION AMOUNT", "DATE TRANSACTION TYPE DESCRIPTION AMOUNT",
                   "DATA TIPO DESCRICAO VALOR", "DATA TIPO HISTORICO VALOR"}:
        return StatementColumns(("amount",), (), typed=True)
    if _DIRECTION.fullmatch(cleaned):
        roles = ("credit", "debit") if "CRED" in cleaned.split()[-2] else ("debit", "credit")
        starts = tuple(m.start() for m in re.finditer(r"\b(?:cr[eé]dito?|d[eé]bito?)\b", text, re.I))
        return StatementColumns(roles, starts if len(starts) == 2 and "  " in text else ())
    if match := _VALUE.fullmatch(cleaned):
        roles = ("amount", "balance") if match[2].startswith("VALOR") else ("balance", "amount")
        anchors = tuple(m.start() for m in re.finditer(r"\b(?:valor|saldo)\b", text, re.I))
        return StatementColumns(roles, anchors if re.search(r"\s{2,}(?:valor|saldo)\b", text, re.I) else (), bool(match[1]))
    return None


def bind_statement_columns(lines: list[_PdfLine]) -> list[tuple[_PdfLine, StatementColumns, tuple]]:
    """Keep physical anchors across repeats. Never join two dates or cross a page."""
    headers = {i: header for i, line in enumerate(lines) if (header := _header(line.text))}
    if not headers:
        return []
    has_direction = any(h.typed or "credit" in h.roles for h in headers.values())
    bound = []
    columns = None
    index = 0
    while index < len(lines):
        line = lines[index]
        if index in headers:
            columns = headers[index]
            index += 1
            continue
        index += 1
        match = match_tabular_date_prefix(line.text)
        if not match and not is_date_only_row(line.text.strip()):
            continue
        if has_direction and match:
            rest = match["rest"]
            tokens = find_amount_tokens(rest)
            if len(tokens) == 1 and _SUMMARY.fullmatch(normalize_upper_text(rest[:tokens[0].start]).rstrip(":")):
                continue
        if columns is None:
            # A preceding dated ledger must not disappear behind a later header.
            if match and find_amount_tokens(match["rest"]):
                return []
            continue
        fragments = [line]
        while index < len(lines) and index not in headers:
            following = lines[index]
            if following.page_number != line.page_number:
                break
            if not is_amount_only_row(following.text.strip()):
                if (match or is_date_only_row(following.text.strip()) or match_tabular_date_prefix(following.text)):
                    break
            fragments.append(following)
            index += 1
            line = replace(line, text=line.text + " " + following.text.strip())
            match = match_tabular_date_prefix(line.text)
        if not match:
            continue
        rest = match["rest"].strip()
        tokens = find_amount_tokens(rest)
        if not tokens:
            raise ambiguous(line)
        label = normalize_upper_text(rest[:tokens[0].start]).rstrip(":")
        if _CONTROL.fullmatch(label) and label not in {"SALDO ANTERIOR", "SALDO INICIAL"}:
            continue
        refs = tuple((f.page_number, f.line_number) for f in fragments) if len(fragments) > 1 else ()
        bound.append((line, columns, refs))
    return bound
