"""Keep untyped fund observations out of the generic cash readers."""
import re

from app.application.errors import PdfFinancialValidationError, UnsupportedDocumentContentError
from app.application.normalization.pdf_row_match_rules import is_date_only_row, match_tabular_date_prefix
from app.application.normalization.text import normalize_upper_text
from app.application.unsupported_document_detection import INVESTMENT_SUMMARY_DOCUMENT_TYPE, INVESTMENT_SUMMARY_USER_MESSAGE

_TITLE = re.compile(
    r"^(?:EXTRATOS? (?:DE |[-–] )?)?(?:FUNDOS? DE INVESTIMENTOS?|INVESTIMENTOS? (?:EM )?FUNDOS?)"
    r"(?: [-–] MENSAL)?$"
)
_ACCOUNT = re.compile(r"^(?:EXTRATO (?:DE )?CONTA CORRENTE|CONTA CORRENTE|MOVIMENTACOES DA CONTA|ACCOUNT STATEMENT)$")
_CASH_GRID = re.compile(
    r"^(?:DATA (?:HISTORICO|DESCRICAO) (?:DOCUMENTO )?(?:VALOR(?: SALDO)?|SALDO VALOR)|DATE TYPE DESCRIPTION AMOUNT)$"
)
_QUOTE = re.compile(r"\b(?:QUANTIDADE (?:DE )?COTAS|VALOR (?:DA )?COTA|SALDO (?:DE )?COTAS)\b")
_POSITION = re.compile(r"\b(?:POSICAO (?:DISPONIVEL|PATRIMONIAL)|SALDO (?:ATUAL|DISPONIVEL|DE INVESTIMENTO)|RENDIMENTO ACUMULADO)\b")


def cash_pages_outside_funds(pages: list[str]) -> list[str]:
    """Only an independently delimited position section can be removed."""
    if not any("fundo" in page.lower() for page in pages):
        return pages
    output = [page.splitlines() for page in pages]
    lines = [(p, i, normalize_upper_text(line)) for p, page in enumerate(output) for i, line in enumerate(page)]
    boundaries = [i for i, (_, _, line) in enumerate(lines)
                  if _TITLE.fullmatch(line) or _ACCOUNT.fullmatch(line) or _CASH_GRID.match(line)]
    removed = False
    for start, stop in zip(boundaries, [*boundaries[1:], len(lines)]):
        if not _TITLE.fullmatch(lines[start][2]):
            continue
        section = " ".join(text for _, _, text in lines[start:stop])
        if not (_QUOTE.search(section) and _POSITION.search(section)):
            continue
        unknown_posting = any(
            not is_date_only_row(text) and match_tabular_date_prefix(text)
            and not (_POSITION.search(text) or _QUOTE.search(text))
            for _, _, text in lines[start:stop]
        )
        if unknown_posting or re.search(r"\b(?:PIX (?:ENVIADO|RECEBIDO)|APLICACAO EFETIVADA|RESGATE EFETIVADO)\b", section):
            raise PdfFinancialValidationError(
                "Não foi possível separar as movimentações da conta das posições de investimento. "
                "Use o extrato de movimentações da conta para fazer a conversão."
            )
        for page, line, _ in lines[start:stop]:
            output[page][line] = ""
        removed = True
    if not removed:
        return pages
    scoped = ["\n".join(page) for page in output]
    if not any(re.search(r"\d+[,.]\d{2}\b", page) for page in scoped):
        raise UnsupportedDocumentContentError(
            document_type=INVESTMENT_SUMMARY_DOCUMENT_TYPE, message=INVESTMENT_SUMMARY_USER_MESSAGE)
    return scoped
