"""Explicit period scopes and signed monetary columns precede generic heuristics."""

import re
from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.statement_review import financial_mismatch
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, VerifiedStatement, _row, day, fail, money

SAFRA = "banco_safra_extrato_movimentacao_lancamentos_realizados_v1"
C6 = "c6_bank_extrato_mensal_tabela_tipo_descricao_valor_v1"


def identify_period_signed_table(text):
    text = upper(text)
    if "BANCO SAFRA" in text and "LANCAMENTOS REALIZADOS" in text and "VALOR (R$)" in text:
        return SAFRA
    if is_two_date_statement(text):
        return C6
    return None


def is_two_date_statement(text):
    lower = text.lower()
    if "contabil" not in lower and "contábil" not in lower and "c6" not in lower and "cheque especial" not in lower:
        return False
    text = upper(text)
    issuer = "C6" in text or "CHEQUE ESPECIAL CONTRATADO" in text
    summary = "ENTRADAS:" in text and "SAIDAS:" in text
    header = all(s in text for s in ("CONTABIL", "LANCAMENTO", "TIPO", "DESCRICAO", "VALOR"))
    return (header and (issuer or summary)) or (issuer and summary and (
        "CONTABIL" in text or bool(re.search(r"\b\d\d/\d\d \d\d/\d\d\b", text))))


def _date_in_period(short, start, end):
    candidates = []
    for year in range(int(start[:4]), int(end[:4]) + 1):
        try:
            value = date(year, int(short[3:]), int(short[:2])).isoformat()
        except ValueError:
            continue
        if start <= value <= end:
            candidates.append(value)
    if len(candidates) != 1:
        fail("A data do movimento não tem um único ano confirmado pelo período impresso.")
    return candidates[0]


def _period(a, b):
    start, end = day(a), day(b)
    if start > end:
        fail("O período impresso tem início posterior ao fim.")
    return start, end


def parse_period_signed_table(pages, kind, extraction=None):
    return _safra(pages) if kind == SAFRA else parse_two_date_statement(pages, extraction)


def _safra(pages):
    rows, pending, period = [], None, None
    checks = 0
    previous_balance = None
    since_control = Decimal(0)

    def flush():
        nonlocal pending, previous_balance, since_control, checks
        if pending is None:
            return
        page, line, short, pieces = pending
        if period is None:
            fail("Falta o período necessário para interpretar o ano dos movimentos.")
        dated = _date_in_period(short, *period)
        body = " ".join(pieces)
        values = list(re.finditer(rf"(?<![\d.,])([+-]?{NUMBER})(?![\d.,])", body))
        if len(values) != 1:
            fail("Não foi possível associar um único valor à linha da tabela de movimentos.")
        value = money(values[0][1])
        description = body[: values[0].start()].strip()
        if description.startswith("SALDO TOTAL"):
            if previous_balance is not None:
                if previous_balance + since_control != value:
                    financial_mismatch("Os saldos diários não conferem com os movimentos impressos.")
                checks += 1
            previous_balance, since_control = value, Decimal(0)
        else:
            if not description or "SALDO" in description:
                fail("Uma linha da tabela não possui papel financeiro inequívoco.")
            rows.append(_row(page, line, dated, description, value))
            since_control += value
        pending = None

    for page, text in enumerate(pages, 1):
        for line, raw in enumerate(text.splitlines(), 1):
            normalized = upper(raw)
            match = re.search(rf"PERIODO DE\s+({DATE})\s+A\s+({DATE})", normalized)
            if match:
                flush()
                scope = _period(*match.groups())
                if period and period != scope:
                    fail("Os períodos independentes precisam ser separados antes da leitura da tabela.")
                period = scope
                continue
            if re.match(r"^\d{2}/\d{2}/\d{4}\s+\d{2}:", normalized):
                continue
            match = re.match(r"^(\d{2}/\d{2})\s+(.+)", normalized)
            if match:
                flush()
                pending = (page, line, match[1], [match[2]])
            elif (
                pending
                and normalized
                and not re.match(r"BANCO SAFRA|PAGINA |CNPJ:|EXTRATO |LAN[CÇ]AMENTOS REALIZADOS|DATA\s+LAN|SALDO \+|R\$", normalized)
            ):
                # Only descriptions/identifiers may wrap. Page headers cannot supply a value.
                if not re.search(r"\b(?:AG:|CONTA:|LIMITE CHEQUE|COBRANCA D[01])", normalized):
                    pending[3].append(normalized)
    flush()
    if not rows:
        fail()
    return VerifiedStatement(
        rows, SAFRA, None, None, printed_balance_checks=checks, candidate_rows=len(rows), balance_bounds_unavailable=True
    )


_DAY = r"\d{2}/\d{2}(?:/\d{4})?"
_PAIR = re.compile(rf"({_DAY}) ({_DAY}) (.+)")
_POSITION = re.compile(r"^(?:\d\d/\d\d(?:/\d{2,4})? ){0,2}SA[L1I]DO DO DIA(?: \d\d/\d\d(?:/\d{2,4})?)?(?: (.*))?$")
_VALUE = re.compile(rf"(?<!\S)(?:[+-]\s*R\$\s*{NUMBER}|R\$\s*[+-]?\s*{NUMBER})$")
_BOUNDARY = re.compile(r"^(?:AGENDAMENTOS?|(?:LANCAMENTOS|TRANSACOES|MOVIMENTACOES) (?:FUTUR[AO]S|PENDENTES|AGENDAD[AO]S)"
                       r"|CONTA\b|AGENCIA\b|C/C\b|CC\b|AG\b|PERIODO\b|INVESTIMENTOS\b|MOEDA\b)")
_ACCOUNT = re.compile(r"(?:(?:AGENCIA|AG)\.?:? *([\d.-]+) *(?:• *)?)?(?:CONTA(?: CORRENTE)?|C/C|CC):? *([\d.-]+)")
_MONTH = re.compile(rf"\b\w+\s+20\d{{2}}\s*\(\s*({DATE})\s+(?:[-–]\s*)?({DATE})\s*\)")
_HEADER = re.compile(r"DATA (?:DATA LANCAMENTO CONTABIL|LANCAMENTO DATA CONTABIL|CONTABIL DATA LANCAMENTO) TIPO DESCRICAO VALOR")


def labelled_account(pages):
    pairs = {match.groups() for page in pages for line in page.splitlines()
             if (match := _ACCOUNT.fullmatch(upper(line)))}
    if len(pairs) == 1:
        branch, number = pairs.pop()
        if branch and re.fullmatch(r"\d{1,8}(?:-\d)?", branch) and re.fullmatch(r"\d{4,20}(?:-\d)?", number):
            return branch, number
    return None


def corroborate_layers(native_source, visual):
    """Compare two already available representations, including the published scope."""
    from app.application.bank_identity import resolve_statement_issuer

    def scope(text):
        issuer = resolve_statement_issuer(text)
        accounts = {match.groups() for line in text.splitlines() if (match := _ACCOUNT.fullmatch(upper(line)))}
        return issuer.bank_name if issuer else None, accounts, _MONTH.findall(upper(text))

    pages = ["\n".join(line.text for line in page.lines) for page in native_source.pages]
    native = parse_two_date_statement(pages, native_source)
    if ([r.transaction for r in native.rows] != visual.transactions
            or [r.source_page for r in native.rows] != [r.source_page for r in visual.canonical_transactions or ()]
            or scope("\n".join(pages)) != scope(visual.extracted_text)):
        fail("As leituras do extrato divergem. Confira a conta, o período e os lançamentos no documento.")


def _dated(field, scope):
    if len(field) == 5:
        return _date_in_period(field, *scope)
    dated = day(field)
    if not scope[0] <= dated <= scope[1]:
        fail("A data de uma movimentação está fora do período impresso.")
    return dated


def _signed(raw):
    return money(raw.replace("R$", "").replace(" ", ""))


def _movement(body, band):
    from app.application.parsers.pdf.ocr_column_geometry import left
    from app.application.parsers.pdf.statement_columns import posting_sign_agrees

    match = _VALUE.search(body)
    if not match:
        fail("Não foi possível confirmar o valor de uma movimentação. Confira o valor e o sinal no extrato.")
    description = body[:match.start()].strip()
    if len(description.split()) < 2 or _BOUNDARY.match(description) or re.search(r"(?:[+−$?-]|[0-9][,.]\d?)$", description):
        fail("Há uma movimentação sem tipo, histórico ou sinal legível. Confira a linha no extrato.")
    if re.search(r"R\$|\d[.,]\d{2}\b", description):
        # A second amount is a memo only with a distinct, positioned final cell.
        if not band or len(band) < 5 or upper(band[-1].text) != match[0] or (
                left(band[-1]) - left(band[-2]) - band[-2].bbox["width"] < band[-1].bbox["height"]):
            fail("Há mais de uma quantia possível para o mesmo lançamento. Confira a coluna de valor.")
    raw = match[0]
    amount = _signed(raw)
    if not posting_sign_agrees(description, raw):
        fail("Não foi possível confirmar se o lançamento é uma entrada ou uma saída. Confira o tipo e o sinal no extrato.")
    return description, amount


def _lines(pages, extraction):
    from app.application.parsers.pdf.monetary_geometry import physical_rows

    by_page = {p.page_number: p for p in extraction.pages} if extraction else {}
    for page, text in enumerate(pages, 1):
        source = by_page.get(page)
        bands = physical_rows(source) if source else None
        if bands is None:
            for line, raw in enumerate(text.splitlines(), 1):
                yield page, line, raw, None
        else:
            for band in bands:
                yield page, band[-1].line_index, " ".join(c.text for c in band), band


def parse_two_date_statement(pages, extraction=None):
    from app.application.parsers.pdf.statement_columns import ambiguous
    from app.application.source_regions import evidence_regions

    rows, scope, pending = [], None, []
    intervals = set()
    month_rows, totals, checks = [], {}, 0
    previous_balance = None
    since_balance = Decimal(0)
    waiting_balance = False
    reversed_dates = False
    header_page = None
    last_page = 0
    identity = None
    covered = set()
    repeated = set()

    def finish_month():
        nonlocal checks
        if scope is None:
            return
        if set(totals) != {"ENTRADAS", "SAIDAS"}:
            fail("Faltam os totais do bloco mensal.")
        expected = {
            "ENTRADAS": sum((v for v in month_rows if v > 0), Decimal(0)),
            "SAIDAS": sum((-v for v in month_rows if v < 0), Decimal(0)),
        }
        for key in expected:
            if expected[key] != totals[key]:
                financial_mismatch("O total mensal difere dos movimentos extraídos.")
            checks += 1

    visual_lines = []
    for page, line, raw, band in _lines(pages, extraction):
        visual_lines.append(raw)
        text = upper(raw)
        if not text:
            continue
        if last_page != page and (pending or waiting_balance):
            raise ambiguous(last_page)
        last_page = page
        text = text.replace("−", "-")
        if header_page is not None:
            if header_page != page or text not in {
                "LANCAMENTO CONTABIL TIPO DESCRICAO VALOR", "CONTABIL LANCAMENTO TIPO DESCRICAO VALOR",
            }:
                raise ambiguous(header_page)
            reversed_dates = text.startswith("CONTABIL ")
            header_page = None
            continue
        if text == "DATA DATA":
            if pending or waiting_balance:
                raise ambiguous(page)
            header_page = page
            continue
        account = _ACCOUNT.fullmatch(text)
        if account:
            if pending or waiting_balance or (identity is not None and identity != account.groups()) or (scope and not identity):
                raise ambiguous(page)
            identity = account.groups()
            continue
        if _HEADER.fullmatch(text):
            if pending or waiting_balance:
                raise ambiguous(page)
            reversed_dates = text.startswith("DATA CONTABIL")
            continue
        month = _MONTH.search(text)
        if month:
            if pending or waiting_balance:
                raise ambiguous(page)
            interval = _period(*month.groups())
            intervals.add(interval)
            if interval == scope and page not in covered:
                repeated = set(totals)
            else:
                finish_month()
                scope = interval
                month_rows, totals, repeated = [], {}, set()
            text = text[month.end():].strip()
            if not text:
                continue
        if not scope:
            if _PAIR.match(text) or re.fullmatch(_DAY, text):
                raise ambiguous(page)
            continue
        if _BOUNDARY.match(text):
            raise ambiguous(page)
        if text.startswith(("ENTRADAS:", "SAIDAS:")):
            if pending or waiting_balance:
                raise ambiguous(page)
            for total in re.finditer(rf"(ENTRADAS|SAIDAS):\s*R\$\s*({NUMBER})(?![\d,.])", text):
                if total[1] in repeated and money(total[2]) == totals[total[1]]:
                    repeated.remove(total[1])
                    continue
                if total[1] in totals:
                    fail("Há totais mensais repetidos sem separação de bloco.")
                totals[total[1]] = money(total[2])
            continue
        position = _POSITION.fullmatch(text)
        if position:
            if pending or waiting_balance:
                raise ambiguous(page)
            waiting_balance = True
            text = position[1]
            if not text:
                if band:
                    raise ambiguous(page)
                continue
        if waiting_balance:
            if not _VALUE.fullmatch(text):
                fail("O saldo diário não está legível. Confira a posição e o sinal no extrato.")
            value = _signed(text)
            if previous_balance is not None:
                if previous_balance + since_balance != value:
                    financial_mismatch("O saldo diário difere dos movimentos do extrato.")
                checks += 1
            previous_balance, since_balance, waiting_balance = value, Decimal(0), False
            covered.add(page)
            continue
        if not pending and text.startswith(("INFORMACOES SUJEITAS", "ATENDIMENTO 24", "OUVIDORIA", "PAGINA ")):
            continue
        if not pending and not re.match(rf"^{_DAY}(?: |$)", text):
            if re.search(r"\d[/,.]\d|\$|SA[L1I]DO|TIPO|CONTABIL", text):
                raise ambiguous(page)
            continue
        if pending and (re.match(rf"^{_DAY}(?: |$)", text) and not (
                len(pending) == 1 and re.fullmatch(_DAY, pending[0][1]) and re.fullmatch(_DAY, text))):
            raise ambiguous(page)
        pending.append((line, text))
        if not band and not re.search(r"\$|\d[,.]\d", text):
            continue
        pair = _PAIR.fullmatch(" ".join(t for _, t in pending))
        if not pair:
            raise ambiguous(page)
        dates = [_dated(field, scope) for field in pair.groups()[:2]]
        description, amount = _movement(pair[3], band)
        posting = _row(page, line, dates[int(reversed_dates)], description, amount)
        refs = tuple(dict.fromkeys((page, c.line_index) for c in band)) if band else tuple((page, n) for n, _ in pending)
        regions = evidence_regions(page, band) if band else []
        covered.add(page)
        repeated.clear()
        rows.append(replace(posting, source_line_refs=refs, source_regions=regions))
        month_rows.append(amount)
        since_balance += amount
        pending = []
    if pending or waiting_balance or header_page is not None:
        raise ambiguous(last_page)
    if covered and any(p not in covered for p in range(min(covered) + 1, len(pages) + 1) if pages[p - 1].strip()):
        fail("Não foi possível confirmar o conteúdo de uma página do extrato. Confira a continuação dos lançamentos.")
    finish_month()
    if not rows:
        fail()
    return VerifiedStatement(rows, C6, None, None, printed_balance_checks=checks, candidate_rows=len(rows),
                             document_period=scope if len(intervals) == 1 else None,
                             balance_bounds_unavailable=True, posting_currency="BRL", visual_text="\n".join(visual_lines))
