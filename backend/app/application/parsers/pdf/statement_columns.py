"""Bind printed columns in a simple account grid before generic reader selection."""
import re
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import groupby

from app.application.errors import InvalidFileContentError, PdfFinancialValidationError
from app.application.normalization.date import infer_default_statement_year
from app.application.normalization.pdf_amount_tokens import (
    AmountToken,
    find_amount_tokens,
    has_explicit_amount_sign,
    is_amount_like,
    parse_pdf_amount,
)
from app.application.normalization.pdf_columnar_rules import CREDIT_TYPE_HINTS, DEBIT_TYPE_HINTS
from app.application.normalization.pdf_row_match_rules import is_amount_only_row, is_date_only_row, match_tabular_date_prefix
from app.application.normalization.pdf_tabular_rules import SelectedTabularAmount
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import _PdfLine
from app.application.parsers.posting_authority import section_effect

_BALANCE = r"SALDO(?: ATUAL| DISPONIVEL)?"
_VALUE = re.compile(
    r"DATA (?:HISTORICO|DESCRICAO(?: DA OPERACAO)?|LANCAMENTO(?: DESCRICAO)?)(?: (DOCUMENTO|DOC\.?))? "
    rf"((?:VALOR|MOVIMENTO) {_BALANCE}|{_BALANCE} (?:VALOR|MOVIMENTO))"
)
_TYPED = re.compile(
    r"DATE (?:(?:TRANSACTION )?TYPE DESCRIPTION|DESCRIPTION (?:TRANSACTION )?TYPE) AMOUNT"
    r"|DATA (?:TIPO (?:DESCRICAO|HISTORICO)|(?:DESCRICAO|HISTORICO) TIPO) VALOR"
)
_NOTE = re.compile(r" (?:MEMO|OBSERVACAO|COMPLEMENTO)(?= (?:AMOUNT|VALOR|TIPO|(?:TRANSACTION )?TYPE)\b)")
_DETAILS = re.compile(r"TRANSACTION DETAILS \((\d+) TRANSACTIONS?\)")
_DAY = r"(?:\d{4}-\d\d-\d\d|\d\d/\d\d/\d{4})"
_INTERVAL = re.compile(rf"{_DAY}\s*(?:[-–]|A|TO)\s*{_DAY}")
_TYPE_LABELS = (*CREDIT_TYPE_HINTS, *DEBIT_TYPE_HINTS, "C", "D")
_NEW_GRID = re.compile(r"(?:DATE|DATA) .*\b(?:AMOUNT|VALOR|MOVIMENTO|SALDO|CREDIT|DEBIT)\b.*")
_CONTROL = re.compile(r"^(?:SALDO (?:FINAL|DO DIA|ATUAL|DISPONIVEL|TRANSPORTADO)|S\s*A\s*L\s*D\s*O)$")
_DIRECTION = re.compile(r"(?:DATE DESCRIPTION (CREDIT DEBIT|DEBIT CREDIT)|DATA (?:HISTORICO|DESCRICAO) (CREDITO DEBITO|DEBITO CREDITO))")
_SUMMARY = re.compile(r"(?:CURRENT|OPENING|AVAILABLE|BEGINNING|CLOSING|ENDING) BALANCE")
_PENDING = {"PENDING TRANSACTIONS", "TRANSACTIONS PENDING", "LANCAMENTOS PENDENTES", "LANCAMENTOS FUTUROS"}
ACCOUNT_MOVEMENTS = re.compile(r"(?:MOVIMENTACOES|LANCAMENTOS) (?:DA|EM) CONTA(?: CORRENTE)?")
_POSTED = re.compile(
    r"(?:POSTED|COMPLETED|SETTLED|CLEARED) TRANSACTIONS|TRANSACTIONS (?:POSTED|COMPLETED)"
    r"|LANCAMENTOS (?:EFETIVADOS|REALIZADOS|DO PERIODO)|(?:MOVIMENTACOES|TRANSACOES) (?:EFETIVADAS|REALIZADAS|DO PERIODO)"
)
TYPE_AFTER_AMOUNT = {"DATA HISTORICO VALOR TIPO", "DATA DESCRICAO VALOR TIPO"}
_UNCERTAIN_RETURN = {"ACCOUNT STATEMENT", "BANK STATEMENT", "CHECKING ACCOUNT", "TRANSACTION HISTORY",
                     "CONTA CORRENTE", "EXTRATO DE CONTA CORRENTE"}


def pending_section(heading: str) -> bool | None:
    effect = section_effect(heading)
    if effect is not None:
        return not effect
    title = heading.rstrip(":")
    if title in _PENDING:
        return True
    if _POSTED.fullmatch(title) or ACCOUNT_MOVEMENTS.fullmatch(title):
        return False
    return None


def _typed_boundary(text: str) -> bool:
    label = normalize_upper_text(text)
    if _DETAILS.fullmatch(label) or pending_section(label) is not None:
        return True
    if amounts := find_amount_tokens(label):
        label = label[:amounts[0].start].strip()
    return is_statement_control(label) or label.rstrip(":") in {"TOTAL CREDITS", "TOTAL DEBITS"}


def section_state(heading: str, pending: bool, page: int) -> bool:
    section = pending_section(heading)
    if section is not None:
        return section
    if pending and (heading.rstrip(":") in _UNCERTAIN_RETURN or heading.startswith(
            ("LANCAMENTOS ", "MOVIMENTACOES ", "TRANSACOES ", "EXTRATO ", "CONTA CORRENTE "))):
        raise ambiguous(page)
    return pending


def ambiguous(page: int) -> PdfFinancialValidationError:
    return PdfFinancialValidationError(
        f"Não foi possível distinguir o valor ou o sinal de uma movimentação na página {page}. "
        "Para evitar valores incorretos, a conversão foi interrompida. "
        "Confira as colunas do extrato ou use o OFX da instituição."
    )


def direction_for_type(kind: str, page: int) -> str:
    label = normalize_upper_text(kind)
    if label == "C" or label in CREDIT_TYPE_HINTS:
        return "credit"
    if label == "D" or label in DEBIT_TYPE_HINTS:
        return "debit"
    raise ambiguous(page)


def _sign_text(raw: str) -> str:
    return re.sub(r"^(?:US|R)\$\s*", "", raw.strip().upper().replace("−", "-"))


def check_cell_signs(raw: str, page: int) -> None:
    marks = _sign_text(raw)
    positive = "+" in marks or marks.endswith("C")
    negative = "-" in marks or marks.startswith("(") or marks.endswith("D")
    if positive and negative:
        raise ambiguous(page)


def checked_value(raw: str, page: int) -> float:
    if not is_amount_like(raw):
        raise ambiguous(page)
    check_cell_signs(raw, page)
    return parse_pdf_amount(raw)


def printed_sign(raw: str) -> bool:
    return has_explicit_amount_sign(raw)


def posting_sign_agrees(description: str, raw: str) -> bool:
    """One signed column, with an optional printed operation type."""
    label = normalize_upper_text(description)
    credit = re.match(r"^(?:ENTRADAS?|CREDITO|RECEBIMENTO|PIX RECEBIDO|TRANSFERENCIA RECEBIDA)\b", label)
    debit = re.match(r"^(?:SAIDAS?|DEBITO|PAGAMENTO|TARIFA|SAQUE|PIX ENVIADO|TRANSFERENCIA ENVIADA)\b", label)
    marks = _sign_text(raw)
    negative = "-" in marks or marks.startswith("(") or marks.endswith("D")
    if not single_sign(raw):
        return False
    if credit:
        return not negative
    return negative if debit else printed_sign(raw)


def single_sign(raw: str) -> bool:
    marks = _sign_text(raw)
    return marks.startswith("(") == marks.endswith(")") and len(re.findall(r"[+(-]|[CD]$", marks)) <= 1


def directional_value(raw: str, direction: str, page: int) -> float:
    """A sign can corroborate a structured field, never silently contradict it."""
    value = checked_value(raw, page)
    if printed_sign(raw) and value and (value > 0) != (direction == "credit"):
        raise ambiguous(page)
    return abs(value) if direction == "credit" else -abs(value)


_SHORT_VALUE = re.compile(
    r"(?<!\S)(?:[+−-]? *(?:R\$ *)?|R\$ *[+−-] *)"
    r"(?P<number>\d{1,3}(?:\.\d{3})+,\d|\d+(?:,\d)?)(?: *[CD])?(?!\S)", re.I
)


def _full_precision(match: re.Match) -> str:
    end = match.end("number") - match.start()
    return match[0][:end] + ("0" if "," in match["number"] else ",00") + match[0][end:]


def _compact_pair(rest, roles, page):
    """Only a signed amount or fractional spelling can distinguish a compact pair from a numeric memo."""
    tokens = find_amount_tokens(rest)
    if len(tokens) != 1:
        return None
    position = tokens[0]
    first = roles[0] == "amount"
    if first and rest[position.end:].strip():
        return None
    part = rest[:position.start].rstrip() if first else rest[position.end:]
    raw = next((m for m in _SHORT_VALUE.finditer(part) if m.end() == len(part)), None)
    if not raw or (not first and part[:raw.start()].strip()):
        if first and re.search(r"(?:^|\s)[+−-]?\d+,\d{3,}$", part):
            raise ambiguous(page)
        return None
    if raw[0].strip().isdigit():
        return None
    prefix = part[:raw.start()].rstrip()
    if re.search(r"(?:^|\s)(?:[+−-]|R\$|[+−-]?\d+,\d+)$", prefix):
        raise ambiguous(page)
    start = 0 if first else position.end
    amount = AmountToken(_full_precision(raw).strip(), start + raw.start(), start + raw.end())
    return [amount, position] if first else [position, amount]


def _signed_token(token: AmountToken) -> AmountToken:
    # A sign after a currency prefix is not at the start of the raw cell.
    bare = re.sub(r"^(?:US|R)\$\s*", "", token.value, flags=re.I)
    if bare != token.value and has_explicit_amount_sign(bare):
        return replace(token, role_hint="debit" if parse_pdf_amount(bare) < 0 else "credit")
    return token


@dataclass(frozen=True)
class StatementColumns:
    roles: tuple[str, ...]
    starts: tuple[int, ...]
    document: bool = False
    typed: bool = False
    type_last: bool = False
    type_after_amount: bool = False
    type_anchors: tuple[int, ...] = ()
    note_after_type: bool = False
    note_anchors: tuple[int, ...] = ()
    opening: str = ""
    document_start: int | None = None
    compact_document_width: int = 0

    def reference(self, line: _PdfLine, prefix: str) -> str | None:
        suffix = re.search(r"\S+$", prefix.rstrip())
        if not suffix or not any(c.isdigit() for c in suffix[0]):
            return None
        if self.document_start is not None:
            # A number in the narrative remains text even when Documento is empty.
            offset = line.text.index(prefix) + suffix.start()
            if abs(offset - self.document_start) <= 2 and prefix[:suffix.start()].endswith("  "):
                return suffix[0]
        elif self.compact_document_width == len(suffix[0]) and suffix[0].isdigit():
            return suffix[0]
        return None

    @staticmethod
    def _cell(line: _PdfLine, prefix: str, anchor: int) -> str | None:
        start = line.text.index(prefix)
        for cell in re.finditer(r"\S+(?: \S+)*", prefix):
            if abs(start + cell.start() - anchor) <= 2:
                return normalize_upper_text(cell[0])
        return None

    @staticmethod
    def _compact_type(words):
        kinds = [w for w in words[1:] if normalize_upper_text(w[0]) in _TYPE_LABELS]
        return kinds[0] if len(kinds) == 1 else None

    def description_cell(self, line: _PdfLine, prefix: str) -> str | None:
        """Keep the observation out of the control label, but in the published history."""
        if self.note_anchors and "  " in line.text:
            return (self._cell(line, prefix, self.type_anchors[1]) or "").rstrip(":")
        if self.note_after_type and self.type_last:
            if kind := self._compact_type(list(re.finditer(r"\S+", prefix))):
                return normalize_upper_text(prefix[:kind.start()]).rstrip(":")
        return None

    def _typed_direction(self, line: _PdfLine, prefix: str, token: AmountToken) -> str:
        if self.type_after_amount:
            # In a renewed Valor / Tipo grid the tokenizer includes C/D in the amount.
            if not re.search(r"\s[CD]$", token.value, re.I):
                raise ambiguous(line.page_number)
            return direction_for_type(token.value[-1], line.page_number)
        words = list(re.finditer(r"\S+", prefix))
        if not words:
            raise ambiguous(line.page_number)
        kind = words[-1] if self.type_last else words[0]
        if self.note_anchors and "  " in line.text:
            # A lone amount in the note cell cannot supply a missing posting.
            start = line.text.rfind(token.value)
            note, amount = self.note_anchors
            if abs(start - note) <= abs(start - amount):
                raise ambiguous(line.page_number)
            anchor, description = self.type_anchors
            if cell := self._cell(line, prefix, anchor):
                return direction_for_type(cell, line.page_number)
            # Only known descriptive cells may be occupied when Type is blank.
            if printed_sign(token.value) and all(
                min(abs(line.text.index(prefix) + m.start() - p) for p in (description, note)) <= 2
                for m in re.finditer(r"\S+(?: \S+)*", prefix)
            ):
                return "credit" if checked_value(token.value, line.page_number) >= 0 else "debit"
            raise ambiguous(line.page_number)
        if self.note_after_type and self.type_last:
            # With compact text the end of the narrative is not an anchor.
            kind = self._compact_type(words)
            if kind is None:
                raise ambiguous(line.page_number)
        short = kind[0].upper() in {"C", "D"}
        if self.type_anchors and "  " in line.text:
            anchor, description = self.type_anchors
            offset = line.text.index(prefix) + kind.start()
            separated = not self.type_last or prefix[:kind.start()].endswith("  ")
            if not separated or abs(offset - anchor) >= abs(offset - description):
                # Only the description is filled. Its words have no sign authority.
                if printed_sign(token.value):
                    return "credit" if checked_value(token.value, line.page_number) >= 0 else "debit"
                raise ambiguous(line.page_number)
            # A lone letter needs both alignment and a distinct cell boundary.
            if short and (abs(offset - anchor) > 2 or (not self.type_last and not prefix[kind.end():].startswith("  "))):
                raise ambiguous(line.page_number)
        elif short:
            raise ambiguous(line.page_number)
        if len(words) < 2:
            raise ambiguous(line.page_number)
        return direction_for_type(kind[0], line.page_number)

    def monetary_tokens(self, line: _PdfLine, rest: str) -> list[AmountToken]:
        """Read whole cells before the two-decimal tokenizer can discard the posting."""
        tokens = find_amount_tokens(rest)
        if "balance" not in self.roles:
            return tokens
        if not self.starts or "  " not in rest:
            if len(tokens) == 1 and (pair := _compact_pair(rest, self.roles, line.page_number)):
                return pair
            return tokens
        # Layout text is accepted only after agreement with the plain view. Use
        # the current grid's separation, never a page-width cutoff or a delta.
        offset = line.text.index(rest)
        gap = self.starts[1] - self.starts[0]
        fields = [m for m in re.finditer(r"\S+(?: \S+)*", rest)
                  if 2 * (self.starts[0] - offset - m.start()) < gap]
        if not fields or len(fields) > 2:
            return tokens
        found = []
        for field in fields:
            start = field.start() + offset
            distances = [abs(start - anchor) for anchor in self.starts]
            if min(distances) * 2 >= gap:
                return tokens
            role = self.roles[distances.index(min(distances))]
            if found and role == found[0][0]:
                raise ambiguous(line.page_number)
            value = re.sub(r"(?<=\d), (?=\d)", ",", field[0])
            if not is_amount_like(value):
                if not (number := _SHORT_VALUE.fullmatch(value)):
                    raise ambiguous(line.page_number)
                value = _full_precision(number)
            check_cell_signs(value, line.page_number)
            found.append((role, AmountToken(value, field.start(), field.end())))
        if any(t.start < fields[0].start() for t in tokens):
            raise ambiguous(line.page_number)
        if len(found) == 1 and found[0][0] == "balance" and not is_statement_control(rest[:fields[0].start()]):
            raise ambiguous(line.page_number)
        return [token for _, token in found]

    def select(self, line: _PdfLine, rest: str, tokens: list[AmountToken]) -> SelectedTabularAmount:
        first = tokens[0]
        for token in tokens:
            check_cell_signs(token.value, line.page_number)
        if self.document and re.match(r"^\d{1,3}\s+\d{3}[,.]", first.value):
            # The first group could be a short document number.
            raise ambiguous(line.page_number)
        if rest[tokens[-1].end:].strip() or len(tokens) > len(self.roles):
            raise ambiguous(line.page_number)
        if self.typed or "credit" in self.roles:
            if self.typed:
                direction = self._typed_direction(line, rest[:first.start], first)
            else:
                direction = self.column(line, first)
                if len(tokens) != 1 or not direction:
                    raise ambiguous(line.page_number)
            directional_value(first.value, direction, line.page_number)
            return SelectedTabularAmount(replace(first, role_hint=direction), direction, first.start)
        if len(tokens) == 1:
            # A compact text stream has no coordinates. In a spaced grid a
            # lone observation aligned under Saldo cannot be used as cash.
            if self.starts and self.column(line, first) == "balance" and not _opening(rest[:first.start]):
                raise ambiguous(line.page_number)
            return SelectedTabularAmount(_signed_token(first), "amount", first.start)
        if rest[first.end:tokens[1].start].strip():
            raise ambiguous(line.page_number)
        amount, balance = tokens if self.roles[0] == "amount" else reversed(tokens)
        return SelectedTabularAmount(_signed_token(amount), "amount", first.start, balance)

    def column(self, line: _PdfLine, token: AmountToken) -> str | None:
        start = line.text.rfind(token.value)
        if "  " not in line.text[:start] or not self.starts:
            return None
        distances = [abs(position - start) for position in self.starts]
        # A wide number shifted between the two directions may be right-aligned.
        # Do not infer a sign if its leading edge and centre disagree.
        crosses = (2 * start < sum(self.starts) <= 2 * start + len(token.value) - 1)
        if distances[0] == distances[1] or ("credit" in self.roles and min(distances) and crosses):
            raise ambiguous(line.page_number)
        return self.roles[distances.index(min(distances))]


def statement_header(text: str) -> StatementColumns | None:
    normalized = normalize_upper_text(text)
    cleaned = re.sub(r" \(R\$\)", "", normalized)
    note = _NOTE.search(cleaned)
    if note and not cleaned[:note.start()].endswith((" DESCRIPTION", " HISTORICO", " DESCRICAO", " TYPE", " TIPO")):
        return None
    core = _NOTE.sub("", cleaned, count=1) if note else cleaned
    if _TYPED.fullmatch(core):
        kind = re.search(r"\b(?:transaction\s+type|type|tipo)\b", text, re.I)
        memo = re.search(r"\b(?:description|descri[cç][aã]o|hist[oó]rico)\b", text, re.I)
        if not kind or not memo:
            return None
        anchors = (kind.start(), memo.start()) if "  " in text else ()
        note_cell = re.search(r"\b(?:memo|observa[cç][aã]o|complemento)\b", text, re.I) if note else None
        amount = re.search(r"\b(?:amount|valor)\b", text, re.I)
        return StatementColumns(
            ("amount",), (), typed=True, type_last=kind.start() > memo.start(), type_anchors=anchors,
            note_after_type=bool(note_cell and note_cell.start() > kind.start()),
            note_anchors=(note_cell.start(), amount.start()) if note_cell and anchors and amount else (),
        )
    if _DIRECTION.fullmatch(cleaned):
        roles = ("credit", "debit") if "CRED" in cleaned.split()[-2] else ("debit", "credit")
        starts = tuple(m.start() for m in re.finditer(r"\b(?:cr[eé]dito?|d[eé]bito?)\b", text, re.I))
        return StatementColumns(roles, starts if len(starts) == 2 and "  " in text else ())
    if match := _VALUE.fullmatch(cleaned):
        roles = ("amount", "balance") if not match[2].startswith("SALDO") else ("balance", "amount")
        anchors = tuple(m.start() for m in re.finditer(r"\b(?:valor|movimento|saldo)\b", text, re.I))
        spaced = re.search(r"\s{2,}(?:valor|movimento|saldo)\b", text, re.I)
        ref = re.search(r"\s{2,}(doc(?:umento)?\.?)\s{2,}", text, re.I)
        return StatementColumns(roles, anchors if spaced else (), bool(match[1]), document_start=ref.start(1) if ref else None)
    return None


def check_typed_totals(lines, rows) -> None:
    """Compare a single declared transaction list with its own summary."""
    labels = [normalize_upper_text(line.text) for line in lines]
    details = [(i, match) for i, label in enumerate(labels) if (match := _DETAILS.fullmatch(label))]
    if len(details) != 1 or any(pending_section(label) is True for label in labels):
        return
    index, match = details[0]
    if any(statement_header(label) for label in labels[:index]):
        return
    if any(_INTERVAL.fullmatch(label) or re.match(r"(?:PERIOD|PERIODO|BANK STATEMENT|EXTRATO)\b", label)
           for label in labels[index + 1:]):
        return
    amounts = [Decimal(str(row.transaction.amount)) for row in rows]
    mismatch = len(rows) != int(match[1])
    for label, sign in (("TOTAL CREDITS", 1), ("TOTAL DEBITS", -1)):
        values = [labels[i + 1] for i in range(index) if labels[i] == label and is_amount_only_row(labels[i + 1])]
        if len(values) == 1:
            declared = abs(Decimal(str(checked_value(values[0], lines[index].page_number))))
            mismatch |= declared != sum(abs(value) for value in amounts if value * sign > 0)
    if mismatch:
        raise PdfFinancialValidationError(
            "A quantidade ou os totais do extrato não conferem com as movimentações lidas. "
            "Confira se o extrato está completo ou use o OFX da instituição."
        )


def _opening(label: str) -> bool:
    return normalize_upper_text(label).rstrip(":") in {"SALDO ANTERIOR", "SALDO INICIAL"}


def is_statement_control(description: str) -> bool:
    label = normalize_upper_text(description).rstrip(":")
    return bool(_CONTROL.fullmatch(label) or _SUMMARY.fullmatch(label) or _opening(label))


_PRINT_HEADER = re.compile(
    r"\d{1,2}/\d{1,2}/\d{4},\s*(?:[01]?\d|2[0-3]):[0-5]\d\s+(?P<title>[^\W\d_]+(?:\s+mensal)?)", re.I
)


def _print_header(plain: str, positioned: str, page: int, total: int) -> tuple[int, str] | None:
    """A browser may serialize its visual header immediately before its footer."""
    lines = plain.splitlines()
    indexes = [i for i, line in enumerate(lines) if line.strip()]
    if len(indexes) < 3 or lines[indexes[-1]].split() != ["about:blank", f"{page}/{total}"]:
        return None
    visual = [line for line in positioned.splitlines() if line.strip()]
    if not visual or not _PRINT_HEADER.fullmatch(visual[0].strip()) or visual[-1].split() != lines[indexes[-1]].split():
        return None
    stamp = visual[0].split()
    matches = [i for i in indexes if lines[i].split() == stamp]
    if (len(matches) != 1 or matches[0] not in (indexes[0], indexes[-2])
            or any(line.split() == stamp for line in visual[1:])):
        return None
    return matches[0], " ".join(stamp)


def _check_printed_dates(body: list[str]) -> None:
    # Neither the printing date nor the machine clock establishes a year.
    if infer_default_statement_year([line for page in body for line in page.splitlines()]) is not None:
        return
    for page, text in enumerate(body, 1):
        for line in text.splitlines():
            match = match_tabular_date_prefix(line.strip())
            date = match["date"] if match else line.strip()
            if is_date_only_row(date) and not re.search(r"\d{4}|[./-]\s*\w+\s*[./-]\s*\d{2}$", date):
                raise ambiguous(page)


def _check_visual_balances(layout: list[str]) -> None:
    """Even when wrapping prevents alignment, a lone balance cannot become cash."""
    columns = None
    for page, text in enumerate(layout, 1):
        for number, line in enumerate(text.splitlines(), 1):
            if header := statement_header(line):
                columns = header
                continue
            if not columns or "balance" not in columns.roles or not columns.starts or "  " not in line.strip():
                continue
            match = match_tabular_date_prefix(line.strip())
            if match and len(tokens := find_amount_tokens(match["rest"])) == 1:
                token = tokens[0]
                if (not is_statement_control(match["rest"][:token.start])
                        and columns.column(_PdfLine(line, page, number), token) == "balance"):
                    raise ambiguous(page)


def _separate_print_headers(pages: list[str], layout: list[str]) -> list[str]:
    headers = [_print_header(plain, view, i, len(pages))
               for i, (plain, view) in enumerate(zip(pages, layout, strict=True), 1)]
    if not any(headers):
        return pages
    # A continuation may start with an incomplete timed operation. An opaque
    # browser title needs corroboration from the first page and a repetition.
    first = headers[0][1] if headers[0] else None
    repeated = first if any(other and other[1] == first for other in headers[1:]) else None
    body = pages.copy()
    for i, header in enumerate(headers):
        if not header:
            continue
        index, stamp = header
        if stamp != repeated:
            title = normalize_upper_text(_PRINT_HEADER.fullmatch(stamp)["title"])
            if title not in {"EXTRATO", "RELATORIO", "IMPRESSAO", "RELATORIO MENSAL", "EXTRATO MENSAL"}:
                continue
            if not any(statement_header(line) for line in pages[i].splitlines()):
                continue
        # Keep source line numbers and compare the same body in both views.
        lines = pages[i].splitlines()
        lines[index] = ""
        body[i] = "\n".join(lines)
        layout[i] = "\n".join(layout[i].strip().splitlines()[1:])
    if body != pages:
        _check_printed_dates(body)
    return body


def native_column_spacing(raw: bytes, pages: list[str]) -> list[str]:
    """Use the layout view only if it preserves every physical line and word."""
    from app.application.parsers.pdf.text_extraction import read_layout_native_pdf_page_texts

    headers = [header for page in pages for line in page.splitlines()
               if line.lstrip().upper().startswith(("DATE ", "DATA ")) and (header := statement_header(line))]
    needs_spacing = any(not h.type_anchors and not h.starts for h in headers)
    browser_print = any("about:blank" in page for page in pages)
    if not headers or not (needs_spacing or browser_print):
        return pages
    try:
        layout = read_layout_native_pdf_page_texts(raw)
    except InvalidFileContentError:
        return pages
    if len(layout) != len(pages):
        return pages
    if browser_print:
        pages = _separate_print_headers(pages, layout)
        # The footer may remain when the timestamp is disabled. Protect the
        # same sparse grid in both cases, even if object order prevents alignment.
        _check_visual_balances(layout)
    if not needs_spacing:
        return pages
    aligned = []
    for plain, positioned in zip(pages, layout, strict=True):
        lines = plain.splitlines()
        indexes = [i for i, line in enumerate(lines) if line.strip()]
        padded = [line for line in positioned.splitlines() if line.strip()]
        if len(indexes) != len(padded):
            return pages
        for i, candidate in zip(indexes, padded, strict=True):
            if lines[i].split() != candidate.split():
                return pages
            lines[i] = candidate
        aligned.append("\n".join(lines))
    return aligned


def _headers(lines: list[_PdfLine]):
    for index, line in enumerate(lines):
        text = line.text.strip()
        if not text.upper().startswith(("DATA", "DATE")):
            continue
        if header := statement_header(line.text):
            yield index, header
        elif text.upper() in {"DATA", "DATE"}:
            # Separate text objects. Only join fields on the same page.
            for cell in lines[index + 1:index + 6]:
                if cell.page_number != line.page_number:
                    break
                text += " " + cell.text.strip()
                if header := statement_header(text):
                    # The ordinary stacked Valor / Saldo layout belongs to
                    # the grouped reader, including its detached controls.
                    if header.typed or header.roles != ("amount", "balance"):
                        yield index, header
                    break


def has_statement_columns(lines: list[_PdfLine]) -> bool:
    return next(_headers(lines), None) is not None


def _only_signed_inline_movements(lines: list[_PdfLine]) -> bool:
    """A later header alone does not invalidate an existing signed ledger."""
    found = False
    for line in lines:
        if is_amount_only_row(line.text.strip()) or is_date_only_row(line.text.strip()):
            return False
        match = match_tabular_date_prefix(line.text)
        if not match:
            continue
        tokens = find_amount_tokens(match["rest"])
        if (len(tokens) != 1 or not has_explicit_amount_sign(tokens[0].value)
                or _compact_pair(match["rest"], ("amount", "balance"), line.page_number)):
            return False
        found = True
    return found


def _check_sparse_cells(compact, variable):
    """A sign alone is ambiguous when both compact columns can carry it."""
    pairs = [(amount, position) for _, amount, position in compact if position is not None]
    if not pairs:
        return
    distinct = all(has_explicit_amount_sign(a) and not has_explicit_amount_sign(b) for a, b in pairs)
    previous = None
    for i, (line, amount, position) in enumerate(compact):
        if position is None:
            if variable or not has_explicit_amount_sign(amount):
                raise ambiguous(line.page_number)
            if distinct:
                if i == 0:
                    # No previous position anchors this first row. Require a
                    # named operation and no competing trailing number.
                    from app.application.parsers.pdf.grouped_pagination import _POSTING

                    rest = match_tabular_date_prefix(line.text)["rest"]
                    memo = normalize_upper_text(rest[:find_amount_tokens(rest)[0].start])
                    if (not _POSTING.match(memo) or not posting_sign_agrees(memo, amount)
                            or re.search(r"(?:^| )[+-]?\d+$", memo)):
                        raise ambiguous(line.page_number)
                continue
            if previous is None or i == len(compact) - 1:
                raise ambiguous(line.page_number)
        elif not distinct:
            if previous is not None and i > previous + 1:
                # Check an entire gap in either physical order. Never solve for
                # a missing value or change a printed sign to make it close.
                gap = compact[previous:i + 1]
                values = [Decimal(str(checked_value(a, row.page_number))) for row, a, _ in gap]
                left = Decimal(str(checked_value(gap[0][2], gap[0][0].page_number)))
                right = Decimal(str(checked_value(position, line.page_number)))
                if right - left != sum(values[1:]) and left - right != sum(values[:-1]):
                    raise ambiguous(gap[1][0].page_number)
            previous = i


def _confirm_compact_references(bound):
    """A lone numeric suffix is not a cell. Require a repeated fixed-width
    code field with a visible break before the amount, within this header."""
    offset = 0
    for _, group in groupby(bound, key=lambda item: id(item[1])):
        rows = list(group)
        columns = rows[0][1]
        if columns.document and not columns.starts:
            codes = []
            for line, _, refs in rows:
                token = find_amount_tokens(line.text)[0]
                prefix = line.text[:token.start]
                if not (refs or prefix.endswith("  ")):
                    break
                code = re.search(r"\s(0\d+)$", prefix.rstrip())
                if not code:
                    break
                codes.append(code[1])
            if len(codes) == len(rows) and len(set(codes)) > 1 and len(set(map(len, codes))) == 1:
                confirmed = replace(columns, compact_document_width=len(codes[0]))
                for i, (line, header, refs) in enumerate(rows, offset):
                    bound[i] = (line, confirmed, refs)
        offset += len(rows)


def bind_statement_columns(lines: list[_PdfLine], *, single_value_profile: bool) -> list[tuple[_PdfLine, StatementColumns, tuple]]:
    """Keep physical anchors across repeats. Never join two dates or cross a page."""
    headers = dict(_headers(lines))
    if not headers:
        return []
    if all(h.roles == ("amount", "balance") and not h.starts for h in headers.values()):
        # A compact repeated heading can sit between vertically stacked
        # groups. Their trailing details belong to the grouped reader.
        if not any(not is_date_only_row(line.text.strip()) and match_tabular_date_prefix(line.text)
                   for line in lines):
            return []
        if _only_signed_inline_movements(lines):
            return []
    requires_binding = single_value_profile or any(
        h.typed or h.roles != ("amount", "balance") or h.document or h.starts for h in headers.values())
    counts = set()
    compact = []
    short_pair_page = None
    bound = []
    columns = None
    pending = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if index in headers:
            columns = headers[index]
            index += 1
            continue
        index += 1
        heading = normalize_upper_text(line.text)
        new_pending = section_state(heading, pending, line.page_number)
        if new_pending != pending:
            pending = new_pending
            requires_binding = True
            continue
        if columns and columns.typed and heading in TYPE_AFTER_AMOUNT:
            columns = StatementColumns(("amount",), (), typed=True, type_after_amount=True)
            continue
        if columns and _NEW_GRID.fullmatch(heading):
            raise ambiguous(line.page_number)
        if columns and columns.typed and _INTERVAL.fullmatch(heading):
            continue
        match = match_tabular_date_prefix(line.text)
        if not match and not is_date_only_row(line.text.strip()):
            continue
        if pending:
            continue
        if columns is None:
            # A preceding dated ledger must not disappear behind a later header.
            if match and (tokens := find_amount_tokens(match["rest"])):
                label = normalize_upper_text(match["rest"][:tokens[0].start]).rstrip(":")
                if not (_SUMMARY.fullmatch(label) or _opening(label)):
                    raise ambiguous(line.page_number)
            continue
        fragments = [line]
        seen_amount = bool(match and find_amount_tokens(match["rest"]))
        while index < len(lines) and index not in headers:
            following = lines[index]
            if following.page_number != line.page_number:
                break
            if is_date_only_row(following.text.strip()) or match_tabular_date_prefix(following.text):
                break
            if seen_amount and not is_amount_only_row(following.text.strip()):
                break
            if columns.typed and not seen_amount and _typed_boundary(following.text):
                raise ambiguous(line.page_number)
            fragments.append(following)
            index += 1
            seen_amount |= bool(find_amount_tokens(following.text))
        if len(fragments) > 1:
            line = replace(line, text=" ".join(f.text.strip() for f in fragments))
            match = match_tabular_date_prefix(line.text)
        if not match:
            raise ambiguous(line.page_number)
        rest = match["rest"].strip()
        tokens = columns.monetary_tokens(line, rest)
        if not tokens:
            raise ambiguous(line.page_number)
        label = normalize_upper_text(rest[:tokens[0].start]).rstrip(":")
        if columns.typed:
            # A direction on an opening or carried balance does not turn it into cash.
            memo = label
            if not columns.type_after_amount:
                parts = label.rsplit(" ", 1) if columns.type_last else label.split(" ", 1)
                kind = parts[-1] if columns.type_last else parts[0]
                if kind in _TYPE_LABELS:
                    memo = parts[0] if columns.type_last else parts[-1]
            memo = columns.description_cell(line, rest[:tokens[0].start]) or memo
            if is_statement_control(memo):
                if len(tokens) != 1:
                    raise ambiguous(line.page_number)
                if _opening(memo) and (columns.note_anchors or columns.note_after_type):
                    bound.append((line, replace(columns, opening=memo), ()))
                continue
        if columns.typed and columns.type_anchors and label in {"TOTAL CREDITS", "TOTAL DEBITS"}:
            # A total in Description with a physically empty Type cell.
            if abs(line.text.index(rest) - columns.type_anchors[1]) <= 2:
                continue
        if _CONTROL.fullmatch(label) or _SUMMARY.fullmatch(label):
            if len(tokens) != 1:
                raise ambiguous(line.page_number)
            if label == "SALDO TRANSPORTADO" and columns.starts and columns.column(line, tokens[0]) != "balance":
                raise ambiguous(line.page_number)
            continue
        if not _opening(label):
            if "balance" in columns.roles and not columns.starts:
                if len(tokens) == 2:
                    amount, position = tokens if columns.roles[0] == "amount" else reversed(tokens)
                    compact.append((line, amount.value, position.value))
                    if any(t.value != rest[t.start:t.end] for t in tokens):
                        short_pair_page = line.page_number
                        requires_binding = True
                elif len(tokens) == 1:
                    if re.search(r"(?:^| )[+\-]?[0-9OIL]+[,.][0-9OIL]+$", label):
                        raise ambiguous(line.page_number)
                    compact.append((line, tokens[0].value, None))
            counts.add(len(tokens))
            requires_binding |= (len(tokens) > 2 or len(fragments) > 1
                                 or (len(tokens) == 2 and not has_explicit_amount_sign(tokens[0].value)))
        refs = tuple((f.page_number, f.line_number) for f in fragments) if len(fragments) > 1 else ()
        bound.append((line, columns, refs))
    if 2 in counts and 1 in counts:
        _check_sparse_cells(compact, short_pair_page is not None)
    if not bound and requires_binding:
        raise ambiguous(lines[next(iter(headers))].page_number)
    if any(h.document and not h.starts for h in headers.values()):
        _confirm_compact_references(bound)
    # Uniform signed rows already have an unambiguous reader, including
    # its detached controls. Override only for a competing binding.
    return bound if requires_binding or len(counts) > 1 else []
