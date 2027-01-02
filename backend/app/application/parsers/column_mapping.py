import re
import unicodedata

from app.application.errors import InvalidFileContentError

REQUIRED_FIELDS = {"date", "description", "amount"}
DIRECTION_FIELDS = ("type", "operation_type", "nature", "direction")


FIELD_ALIASES = {
    "document_number": {"document_number", "document number", "documento", "document", "numero documento", "num doc", "n documento"},
    "date": {
        "date",
        "data",
        "data_movimento",
        "data_pgto",
        "dt",
        "dt_lancamento",
        "dt_movimento",
        "transaction_date",
        "posted_at",
    },
    "description": {
        "description",
        "descricao",
        "descricao_lancamento",
        "historico",
        "historico_lanc",
        "memo",
        "narrativa",
    },
    "amount": {
        "amount",
        "value",
        "valor",
        "valor_bruto",
        "valor_liquido",
        "valor_total",
        "vlr",
        "vlr_bruto",
        "vlr_liquido",
    },
    "debit": {
        "debit",
        "debito",
        "débito",
        "valor_debito",
        "valor_debito_total",
        "vlr_debito",
        "vlr_débito",
    },
    "credit": {
        "credit",
        "credito",
        "crédito",
        "valor_credito",
        "valor_credito_total",
        "vlr_credito",
        "vlr_crédito",
    },
    "type": {"type", "tipo"},
    "operation_type": {"operation type", "transaction type"},
    "nature": {"natureza"},
    "direction": {"direcao", "direction", "sinal"},
}

# These roles must match the entire title, including any qualifier.
# Substrings like Crédito in Cartão de crédito do not identify an amount.
_SUBJECT = r"(?:operacao|transacao|trans|movimento|movimentacao|mov|lancamento|lanc)"
_QUALIFIER = rf" ?(?:(?:de|da|do) )?{_SUBJECT}(?: bancaria| conta)?"
_PAIR = (r"(?:d ?c|c ?d|dr cr|cr dr|deb cred|cred deb|debito (?:ou )?credito|credito (?:ou )?debito|"
         r"debit credit|credit debit|entrada saida|saida entrada|e s|s e)")
_TITLE = rf"(?:tipo|natureza)(?:{_QUALIFIER})?|(?:(?:operation|transaction) ?)?type"
_ROLE_HEADERS = {
    "direction": rf"(?:(?:ind|indicador|movimento|{_TITLE}) )?{_PAIR}(?: {_PAIR}|{_QUALIFIER}| r)?",
    "type": r"tipo|type",
    "nature": rf"natureza(?:{_QUALIFIER})?",
    "operation_type": rf"tipo{_QUALIFIER}|(?:operation|transaction) ?type",
    "debit": r"(?:debits?|debitos?|saidas?|outflows?)(?: d)?",
    "credit": r"(?:credits?|creditos?|entradas?|inflows?)(?: c)?",
}


def financial_role(header: str) -> str | None:
    for role, pattern in _ROLE_HEADERS.items():
        if role in ("debit", "credit"):
            pattern = rf"(?:(?:valor|vlr|montante|total) ?(?:(?:de|do|da|dos|das) )?)?{pattern}(?: total)?(?: (?:em )?(?:r|brl))?"
        if header in FIELD_ALIASES[role] or re.fullmatch(pattern, header):
            return role
    return None


def bind_directions(field_map: dict[str, str], role: str, headers: list[str]) -> None:
    """Keep independent columns for comparison. Identical names lose row identity in DictReader."""
    if len(set(headers)) != len(headers):
        raise InvalidFileContentError("Há colunas de direção com o mesmo título. Confira os cabeçalhos do arquivo.")
    for i, header in enumerate(headers):
        field_map[role if not i else f"{role}:{i}"] = header


def bind_amount_qualifier(field_map: dict[str, str], headers: list[str]) -> None:
    # A lone "Valor D/C" can be the amount itself. Only a separate amount
    # column lets the adjacent field corroborate it as a direction.
    if "amount" in field_map:
        extra = [h for h in headers if h != field_map["amount"]
                 and re.fullmatch(rf"(?:valor|vlr|amount) {_PAIR}", normalize_header(h))]
        if extra:
            bind_directions(field_map, "direction", [v for k, v in field_map.items() if k.startswith("direction")] + extra)


_KEYWORD_HINTS = {
    "date": {"data", "date", "dt", "lancamento", "movimento", "posted", "pgto"},
    "description": {"descricao", "description", "historico", "memo", "hist", "narrativa"},
    "amount": {"valor", "amount", "vlr", "liquido", "bruto", "total", "value"},
}


def normalize_header(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.strip().lower())
    no_accents = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", no_accents)
    return re.sub(r"\s+", " ", cleaned).strip()


POSTING_DATES = {"data", "date", "dt", "data movimento", "data do movimento", "data de movimento", "dt movimento",
                 "data lancamento", "data do lancamento", "data de lancamento", "dt lancamento", "transaction date", "posted at"}


def resolve_sheet_field_map(fieldnames: list[str]) -> dict[str, str]:
    candidates: dict[str, list[tuple[int, str]]] = {}
    for canonical, aliases in FIELD_ALIASES.items():
        matches: list[tuple[int, str]] = []
        for raw_header in fieldnames:
            if not raw_header or not str(raw_header).strip():
                continue
            score = _score_header_for_field(str(raw_header), aliases, canonical)
            if score > 0:
                matches.append((score, str(raw_header)))

        if matches:
            matches.sort(key=lambda item: item[0], reverse=True)
            candidates[canonical] = matches

    field_map: dict[str, str] = {}
    for canonical, matches in candidates.items():
        best_score = matches[0][0]
        top_matches = [header for score, header in matches if score == best_score]
        # The parser checks *all* equivalent date columns by physical index.
        if canonical == "date" and all(normalize_header(h) in POSTING_DATES for h in top_matches):
            field_map[canonical] = top_matches[0]
            continue
        if canonical in DIRECTION_FIELDS:
            bind_directions(field_map, canonical, top_matches)
            continue
        if len(top_matches) > 1:
            raise InvalidFileContentError(
                f"Sheet has ambiguous column mapping for '{canonical}': {sorted(top_matches)}."
            )
        field_map[canonical] = matches[0][1]

    bind_amount_qualifier(field_map, fieldnames)
    return field_map


def _score_header_for_field(raw_header: str, aliases: set[str], canonical: str) -> int:
    header_norm = normalize_header(raw_header)
    header_compact = header_norm.replace(" ", "")
    if not header_norm or header_norm.startswith(("status ", "situacao ", "estado ")):
        return 0

    # Never infer financial direction by substring (e.g. Tipo de documento).
    role = financial_role(header_norm)
    if role or canonical in _ROLE_HEADERS:
        return 100 if role == canonical else 0
    if canonical == "document_number" and set(header_norm.split()) & {"tipo", "type", "natureza"}:
        return 0
    if canonical == "amount":
        if set(header_norm.split()) & {
            "documento", "document", "doc", "historico", "descricao", "description", "referencia", "ref", "memo", "tipo", "natureza",
            "debit", "debito", "credit", "credito", "entrada", "saida", "inflow", "outflow", "saldo", "data", "codigo",
        }:
            return 0

    best = 0
    for alias in aliases:
        alias_norm = normalize_header(alias)
        alias_compact = alias_norm.replace(" ", "")
        if header_norm == alias_norm:
            best = max(best, 100)
            continue
        if header_compact == alias_compact:
            best = max(best, 95)
            continue
        if alias_norm and alias_norm in header_norm:
            best = max(best, 80)

    header_tokens = set(header_norm.split(" "))
    keyword_overlap = len(header_tokens & _KEYWORD_HINTS.get(canonical, set()))
    if keyword_overlap > 0:
        best = max(best, 60 + min(keyword_overlap * 5, 15))
    return best
