"""Exclude proved portfolio observations while preserving subsequent cash blocks."""
import re

from app.application.errors import PdfFinancialValidationError, UnsupportedDocumentContentError
from app.application.normalization.pdf_amount_tokens import find_amount_tokens
from app.application.normalization.pdf_row_match_rules import is_date_only_row, match_tabular_date_prefix
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.statement_columns import statement_header
from app.application.unsupported_document_detection import INVESTMENT_SUMMARY_DOCUMENT_TYPE, INVESTMENT_SUMMARY_USER_MESSAGE

_TITLE = re.compile(
    r"(?:EXTRATOS? (?:DE |[-–] )?)?(?:FUNDOS? DE INVESTIMENTOS?|INVESTIMENTOS? (?:EM )?FUNDOS?)(?: [-–] MENSAL)?"
    r"|POSICAO (?:PATRIMONIAL|DE INVESTIMENTOS|EM COTAS)|CARTEIRA DE INVESTIMENTOS|SALDO EM FUNDOS"
)
_ACCOUNT = re.compile(
    r"(?:EXTRATO (?:DE )?)?CONTA CORRENTE|(?:MOVIMENTACOES|LANCAMENTOS) (?:DA|EM) CONTA(?: CORRENTE)?|ACCOUNT STATEMENT"
)
_QUOTE = re.compile(r"\b(?:QUANTIDADE (?:DE )?COTAS|VALOR (?:DA )?COTA|SALDO (?:DE )?COTAS)\b")
_POSITION = re.compile(
    r"\b(?:POSICAO (?:DISPONIVEL|PATRIMONIAL|DE INVESTIMENTOS)|SALDO (?:ATUAL|DISPONIVEL|DE INVESTIMENTO|APLICADO)"
    r"|RENDIMENTO ACUMULADO)\b"
)
_ASSET_GRID = re.compile(r"DATA ATIVO (?:VALOR DA POSICAO|POSICAO EM REAIS)")
_UNCERTAIN = (
    "Não foi possível separar as movimentações da conta das posições de investimento. "
    "Use o extrato de movimentações da conta para fazer a conversão."
)


def _cash_start(text: str) -> bool:
    return bool(_ACCOUNT.fullmatch(text) or (text.startswith(("DATA ", "DATE ")) and (
        statement_header(text) or text in {"DATA HISTORICO VALOR", "DATA DESCRICAO VALOR", "DATE DESCRIPTION AMOUNT"}
    )))


def _position_rows(section: list[str]) -> bool:
    """Require a portfolio signature and check each date, including stacked cells."""
    quote_grid = any(text.startswith("DATA ") and _QUOTE.search(text) for text in section)
    asset_grid = any(_ASSET_GRID.fullmatch(text) for text in section)
    if not (asset_grid or quote_grid or (any(map(_QUOTE.search, section)) and any(map(_POSITION.search, section)))):
        return False
    for index, text in enumerate(section):
        if is_date_only_row(text):
            label = section[index + 1] if index + 1 < len(section) else ""
        elif match := match_tabular_date_prefix(text):
            label = match["rest"]
        else:
            continue
        if _POSITION.match(label) or _QUOTE.match(label):
            continue
        cells = find_amount_tokens(label)
        if label.startswith("FUNDO ") and ((asset_grid and len(cells) == 1) or (quote_grid and len(cells) >= 3)):
            continue
        raise PdfFinancialValidationError(_UNCERTAIN)
    return True


def cash_pages_outside_funds(pages: list[str]) -> list[str]:
    if not any(re.search(r"fundo|patrimonial|carteira de investimentos|posi[çc][ãa]o (?:de investimentos|em cotas)", page, re.I)
               for page in pages):
        return pages
    output = [page.splitlines() for page in pages]
    lines = [(p, i, normalize_upper_text(line)) for p, page in enumerate(output) for i, line in enumerate(page) if line.strip()]
    start = None
    removed = False
    for stop in range(len(lines) + 1):
        text = lines[stop][2] if stop < len(lines) else ""
        title = _TITLE.fullmatch(text)
        if start is not None and (stop == len(lines) or _cash_start(text) or (title and "FUNDO" in text)):
            section = lines[start:stop]
            if stop < len(lines) and _cash_start(text) and lines[start][0] != lines[stop][0]:
                # The new account may print its issuer before the cash heading.
                # Keep that page's preamble unless it contains portfolio data.
                first = len(section)
                while first and section[first - 1][0] == lines[stop][0]:
                    first -= 1
                if not any(re.search(r"\d+[,.]\d{2}\b", row) for _, _, row in section[first:]):
                    section = section[:first]
            if _position_rows([row for _, _, row in section]):
                # The issuer printed immediately above a stand-alone appendix
                # belongs to that appendix. Keep the physical source intact.
                if start and lines[start - 1][0] == lines[start][0]:
                    page, line, prior = lines[start - 1]
                    if re.fullmatch(r"BANCO [A-Z ]+", prior) and (stop == len(lines) or lines[stop][0] != page):
                        output[page][line] = ""
                for page, line, _ in section:
                    output[page][line] = ""
                # A same-page resumption heading separates two blocks. Once
                # the position is masked it must not become a memo suffix.
                if (start and _ACCOUNT.fullmatch(text) and lines[start - 1][0] == lines[stop][0]
                        and stop + 1 < len(lines) and is_date_only_row(lines[stop + 1][2])):
                    page, line, _ = lines[stop]
                    output[page][line] = ""
                removed = True
            start = None
        if title and start is None:
            start = stop
    if not removed:
        return pages
    scoped = ["\n".join(page) for page in output]
    if not any(re.search(r"\d+[,.]\d{2}\b", page) for page in scoped):
        raise UnsupportedDocumentContentError(
            document_type=INVESTMENT_SUMMARY_DOCUMENT_TYPE, message=INVESTMENT_SUMMARY_USER_MESSAGE)
    return scoped
