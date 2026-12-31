"""Recognize explicitly inactive statements only within a complete scope."""
import re
from calendar import monthrange
from datetime import date

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.verified_statements import DATE, NUMBER, day, money

XP = "xp_empresas_extrato_conta_digital_pj_v1"
BRADESCO = "bradesco_net_empresa_explicit_no_activity_v1"
BB = 'bb_explicit_no_activity_v1'
NUBANK = 'nubank_explicit_no_activity_v1'
C6 = "c6_explicit_no_activity_v1"


def read_native_inactive(raw, pages):
    text = upper("\n".join(pages))
    if not any(marker in text for marker in (
            'EXTRATO INEXISTENTE PARA O PERIODO SELECIONADO', 'SMI.WSE.0004', 'A CONTA NAO FOI MOVIMENTADA',
            'NENHUMA MOVIMENTACAO REALIZADA.')):
        return None
    from app.application.parsers.pdf.mercado_pago_inactive import _image_in_ledger
    from app.application.parsers.pdf.native_table_source import read_native_table_source

    source = read_native_table_source(raw)
    prepared = ["\n".join(line.text for line in page.lines) for page in source.pages]
    recognized = recognize_explicit_inactive(prepared)
    if recognized is None:
        return None
    lines = source.pages[0].lines
    boundaries = [line.bbox["top"] for line in lines if upper(line.text).startswith(
        ("EXTRATO DE:", "EXTRATO DA CONTA DIGITAL PJ", 'CONSULTAS - EXTRATO DE CONTA CORRENTE'))]
    if recognized[0] == BB:
        boundaries = [line.bbox['top'] for line in lines if upper(line.text).startswith('DT. BALANCETE')]
    if recognized[0] == NUBANK:
        boundaries = [line.bbox['top'] for line in lines if upper(line.text) == 'VALORES EM R$']
    if not boundaries or _image_in_ledger(raw, min(boundaries), 1):
        return None
    return prepared, source


def recognize_explicit_inactive(pages):
    if len(pages) != 1:
        return None
    lines = [upper(line).strip() for line in pages[0].splitlines() if line.strip()]
    text = " ".join(lines)
    if is_c6_inactive_candidate(text):
        return _c6_month(text)
    if "EXTRATO POR PERIODO" in lines and "CAIXA" in lines:
        return _caixa_period(lines)
    if 'NENHUMA MOVIMENTACAO REALIZADA.' in text:
        return _nubank(lines, text)
    if 'A CONTA NAO FOI MOVIMENTADA' in text:
        return _bb(lines, text)
    if "EXTRATO DA CONTA DIGITAL PJ" in text and "EXTRATO INEXISTENTE PARA O PERIODO SELECIONADO" in text:
        return _xp(lines, text)
    if all(key in text for key in ("BRADESCO", "NET EMPRESA", "EXTRATO MENSAL / POR PERIODO", "SMI.WSE.0004")):
        return _bradesco(lines, text)
    return None


def is_c6_inactive_candidate(text):
    return bool(re.search(r"\bC6\s*BANK\b", text) and re.search(
        r"\b(?:SEM|NAO (?:HA|HOUVE|EXISTEM?|FORAM ENCONTRAD[OA]S)|NENHUM[A]?) "
        r"(?:LANCAMENTOS?|MOVIMENTACAO|MOVIMENTACOES|MOVIMENTOS?|TRANSACOES)\b", text))


def inactive_text_pages(extraction, pages):
    """Only the single-column monthly declaration admits geometric reordering."""
    if len(pages) != 1 or not is_c6_inactive_candidate(upper(pages[0])):
        return pages
    lines = extraction.pages[0].lines
    if not lines or not all(line.bbox and line.bbox.get("height", 0) > 0 and "top" in line.bbox for line in lines):
        return pages
    ordered = sorted(lines, key=lambda line: line.bbox["top"])
    if any(a.bbox["top"] + a.bbox["height"] > b.bbox["top"] for a, b in zip(ordered, ordered[1:])):
        return pages
    return ("\n".join(line.text for line in ordered),)


def has_c6_monthly_declaration(pages):
    """Identify the scope of a failed monthly proof before generic OCR fallback."""
    if len(pages) != 1:
        return False
    text = upper(pages[0])
    return (is_c6_inactive_candidate(text)
            and all(label in text for label in ("PERIODO", "SALDO DO DIA", "ENTRADAS", "SAIDAS"))
            and bool(re.search(r"\bSEM (?:LANCAMENTOS|MOVIMENTACAO) NO (?:MES|PERIODO)\b", text)))


def _c6_month(text):
    """A query snapshot has its own date, even across New Year.

    LINE breaks may divide any label from its value. Consume the whole page
    before a detached month or emission date can enter the posting grammar.
    """
    from app.application.errors import InvalidFileContentError
    from app.application.normalization.date import FULL_MONTH_PATTERN, FULL_MONTH_TO_NUMBER, parse_statement_date

    civil = rf"(?:{DATE}|\d{{1,2}} DE (?:{FULL_MONTH_PATTERN}) DE \d{{4}})"
    match = re.fullmatch(
        rf"(?:EXTRATO EXPORTADO NO DIA (?P<issue>{civil}) AS (?:[01]\d|2[0-3]):[0-5]\d )?"
        r"C6\s*BANK AGENCIA:?\s*\d{1,8} CONTA:?\s*(?:\d{4,20}|\d{1,3}(?:\.\d{3}){1,5})(?:-\d)? EXTRATO "
        rf"PERIODO:?(?: DE)? (?P<start>{civil}) (?:ATE|A) (?P<end>{civil}) "
        rf"SALDO DO DIA (?P<snapshot>{civil}) R\$\s*-?{NUMBER} "
        rf"(?P<month>{FULL_MONTH_PATTERN}) (?P<year>\d{{4}}) \((?P<first>{DATE}) (?:A )?(?P<last>{DATE})\) "
        r"ENTRADAS:?\s*R\$\s*0,00 SAIDAS:?\s*R\$\s*0,00 SEM (?:LANCAMENTOS|MOVIMENTACAO) NO (?:MES|PERIODO)[.!]?"
        r"(?: INFORMACOES SUJEITAS A ALTERACAO ATE O FINAL DO DIA[.]?)?"
        rf"(?: DATA DE EMISSAO:? (?P<printed>{DATE}))?(?: PAGINA 1 (?:DE|/) 1)?", text)
    if not match:
        return None
    try:
        dates = {key: parse_statement_date(match[key], fallback_year=None)
                 for key in ("start", "end", "first", "last", "snapshot", "issue", "printed") if match[key]}
        year, month = int(match["year"]), FULL_MONTH_TO_NUMBER[match["month"]]
        start = date(year, month, 1).isoformat()
        end = date(year, month, monthrange(year, month)[1]).isoformat()
    except (InvalidFileContentError, ValueError):
        return None
    issued = {dates[key] for key in ("issue", "printed") if key in dates}
    if (dates["first"] != start or dates["last"] != end or dates["start"] != start or dates["end"] != end
            or len(issued) > 1 or any(stamp < end or dates["snapshot"] > stamp for stamp in issued)):
        return None
    return C6, {
        "statement_period_start": start, "statement_period_end": end,
        "document_coverage_validated": 1, "financial_controls_validated": 0,
        "balance_bounds_unavailable": 1, "balance_validation_status": "not_available", "posting_currency": "BRL",
    }


def _caixa_period(lines):
    """A detached opening is context, not a movement or a verified closing."""
    from app.application.parsers.pdf.verified_statements import optional_control_day

    declaration = "NAO HA LANCAMENTOS PARA O PERIODO"
    matches = [i for i, line in enumerate(lines) if line.rstrip(".") == declaration]
    if len(matches) != 1 or matches[0] < 4:
        return None
    end = matches[0]
    label, interval, opening, amount = lines[end-4:end]
    period = re.fullmatch(rf"({DATE}) ATE ({DATE})", interval)
    if (label not in {"PERIODO DOS LANCAMENTOS", "PERIODO DE LANCAMENTOS", "LANCAMENTOS DO PERIODO"}
            or not period or opening != "SALDO ANTERIOR"
            or not re.fullmatch(rf"R\$\s*{NUMBER}\s+[CD]", amount)):
        return None
    start, finish = (optional_control_day(token) for token in period.groups())
    if not start or not finish or start > finish:
        return None
    header, footer = lines[:end-4], lines[end+1:]
    from app.application.normalization.date import FULL_MONTH_PATTERN

    # Account, query timestamp and month must each occupy exactly their own
    # field. A free-form header could otherwise swallow a fragmented posting.
    fields = " ".join(header)
    if not re.fullmatch(
            r"CAIXA (?:#PESSOAL )?EXTRATO POR PERIODO (?:CLIENTE [A-Z ]+ )?"
            r"CONTA \d+\s*/\s*[\d.]+-[\dX] DATA " + DATE + r" - \d{2}:\d{2} MES (?:"
            + FULL_MONTH_PATTERN + r")", fields):
        return None
    if header.count("CONTA") != 1 or header.count("DATA") != 1 or header.count("MES") != 1:
        return None
    if "CLIENTE" in header and (header.count("CLIENTE") != 1 or header.index("CONTA") != header.index("CLIENTE") + 2):
        return None
    if not footer or not any(line.startswith("SAC CAIXA") for line in footer):
        return None
    contact = r"(?:ALO CAIXA|SAC CAIXA|OUVIDORIA|PESSOAS COM [A-Z ]+)(?:: [\d -]+(?: \([A-Z ]+\))?)?"
    if not all(re.fullmatch(contact, line) for line in footer):
        return None
    return "caixa_statement_ptbr", {
        "statement_period_start": start, "statement_period_end": finish,
        "document_coverage_validated": 1, "financial_controls_validated": 0,
        "balance_validation_status": "not_available",
    }


def _nubank(lines, text):
    from app.application.normalization.date import FULL_MONTH_PATTERN, parse_statement_date

    declaration = 'NENHUMA MOVIMENTACAO REALIZADA.'
    if (lines.count(declaration) != 1 or 'NUBANK.COM.BR/CONTATOS' not in text
            or 'NU PAGAMENTOS S.A.' not in text or not re.search(r'AGENCIA\s+\d+\s+CONTA\s+[\d-]+', text)
            or re.findall(r'\b(\d+) DE (\d+)\b', text) != [('1', '1')]):
        return None
    period_pattern = rf'(\d{{1,2}} DE (?:{FULL_MONTH_PATTERN}) DE \d{{4}}) A (\d{{1,2}} DE (?:{FULL_MONTH_PATTERN}) DE \d{{4}})'
    periods = re.findall(period_pattern, text)
    if len(periods) != 1:
        return None
    start, end = [parse_statement_date(value, fallback_year=None) for value in periods[0]]
    if start > end or text.count('VALORES EM R$') != 1:
        return None
    header, body = text.split('VALORES EM R$', 1)
    summary, footer = body.split(declaration)
    # The large balance card repeats the final balance beside the five-field
    # summary. Its label and currency-prefixed value can interleave those rows.
    cards = re.findall(rf'R\$\s*(-?{NUMBER})', summary)
    if len(cards) != 1 or summary.count('SALDO FINAL DO PERIODO') != 2:
        return None
    summary = summary.replace('SALDO FINAL DO PERIODO', '', 1)
    summary = re.sub(rf'R\$\s*-?{NUMBER}', '', summary)
    summary = ' '.join(summary.split())
    match = re.fullmatch(rf'SALDO INICIAL (-?{NUMBER}) RENDIMENTO LIQUIDO \+0,00 '
        rf'TOTAL DE ENTRADAS \+0,00 TOTAL DE SAIDAS -0,00 SALDO FINAL DO PERIODO (-?{NUMBER})', summary)
    if not match or not money(match[1]) == money(match[2]) == money(cards[0]):
        return None
    # Reject additional amounts/dates anywhere outside the recognized summary.
    if re.search(NUMBER, header + footer) or re.search(DATE, header + footer):
        return None
    allowed_footer = ('O SALDO LIQUIDO CORRESPONDE', 'NAO NOS RESPONSABILIZAMOS', 'ASSEGURAMOS A AUTENTICIDADE',
        'NU FINANCEIRA S.A.', 'NU PAGAMENTOS S.A.', 'E INVESTIMENTO', 'INVESTIMENTO', 'CNPJ:',
        'TEM ALGUMA DUVIDA?', 'METROPOLITANAS)', 'CASO A SOLUCAO', 'DISPONIVEIS EM NUBANK.COM.BR/CONTATOS',
        'NUBANK.COM.BR/CONTATOS', 'EXTRATO GERADO DIA')
    if any(line != '1 DE 1' and not line.startswith(allowed_footer) for line in lines[lines.index(declaration)+1:]):
        return None
    balance = float(money(match[1]))
    return NUBANK, {'verified_opening_balance': balance, 'verified_closing_balance': balance,
        'ledger_date': end, 'ledger_amount': str(balance),
        'statement_period_start': start, 'statement_period_end': end, 'financial_controls_validated': 1,
        'printed_balance_checks': 6, 'document_coverage_validated': 1,
        'balance_validation_status': 'explicit_no_activity_period_balance'}


def _bb(lines, text):
    declaration = r'\*{3} A CONTA NAO FOI MOVIMENTADA \*{3}'
    if ('CONSULTAS - EXTRATO DE CONTA CORRENTE' not in lines[:4]
            or not re.search(r'\b(?:OUVIDORIA BB|BANCO DO BRASIL)\b', text)
            or not re.search(r'AGENCIA \d{3,5}-[\dX]', text)
            or not re.search(r'CONTA CORRENTE [\d.]+-[\dX]', text)):
        return None
    periods = re.findall(r'PERIODO DO EXTRATO (\d{2})\s*/\s*(\d{4})', text)
    if len(periods) != 1:
        return None
    month, year = map(int, periods[0])
    try:
        start, end = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    except ValueError:
        return None
    header = r'DT\. BALANCETE DT\. MOVIMENTO AG\. ORIGEM LOTE HISTORICO DOCUMENTO VALOR R\$ SALDO'
    body = re.search(header + rf' ({DATE}) 0000 00000 000 SALDO ANTERIOR ({NUMBER}) ([CD]) '
        + rf'({DATE}) 0000 00000 999 S\s*A\s*L\s*D\s*O ({NUMBER}) ([CD]) ' + declaration, text)
    if body is None or len(re.findall(declaration, text)) != 1:
        return None
    if day(body[1]) > start.isoformat() or day(body[4]) != end.isoformat():
        return None
    outside = text[:body.start()] + ' ' + text[body.end():]
    if re.search(DATE, re.sub(DATE + r' \d{2}:\d{2}:\d{2}', '', outside)):
        return None
    if re.search(NUMBER, re.sub(DATE, '', outside)):
        return None
    # Only known completion/contact footer lines may follow the declaration.
    after = False
    for line in lines:
        if re.fullmatch(declaration, line):
            after = True
        elif after and not (re.fullmatch(r'-+', line) or line.startswith((
                'TRANSACAO EFETUADA COM SUCESSO POR:', 'SERVICO DE ATENDIMENTO AO CONSUMIDOR',
                'OUVIDORIA BB', 'PARA DEFICIENTES AUDITIVOS'))):
            return None
    opening = money(body[2]) * (-1 if body[3] == 'D' else 1)
    closing = money(body[5]) * (-1 if body[6] == 'D' else 1)
    if opening != closing:
        return None
    return BB, {'verified_opening_balance': float(opening), 'verified_closing_balance': float(closing),
                'ledger_date': day(body[4]), 'ledger_amount': str(closing),
                'statement_period_start': start.isoformat(), 'statement_period_end': end.isoformat(),
                'financial_controls_validated': 1, 'printed_balance_checks': 2, 'document_coverage_validated': 1,
                'balance_validation_status': 'explicit_no_activity_period_balance'}


def _xp(lines, text):
    if not all(key in text for key in ("AGENCIA", "CONTA", "FALE CONOSCO")):
        return None
    body = re.search(rf"EXTRATO DA CONTA DIGITAL PJ PERIODO DE VISUALIZACAO\s*DE\s+({DATE})\s+A\s+({DATE}) "
        r"EXTRATO INEXISTENTE PARA O PERIODO SELECIONADO FALE CONOSCO\b", text)
    if body is None or day(body[1]) > day(body[2]):
        return None
    header = text[:body.start()]
    labels = ("SALDO INICIAL", "ENTRADAS", "SAIDAS", "SALDO FINAL")
    amounts = []
    for label in labels:
        matches = re.findall(rf"{label}\s*R\$\s*(-?{NUMBER})", header)
        if len(matches) != 1:
            amounts = []
            break
        amounts.append(money(matches[0]))
    if not amounts:
        match = re.search(r"SALDO INICIAL ENTRADAS SAIDAS SALDO FINAL\s+"
            + r"\s+".join([rf"R\$\s*(-?{NUMBER})"] * 4) + r"$", header.strip())
        if match is None:
            return None
        amounts = list(map(money, match.groups()))
    if len(re.findall(rf"R\$\s*-?{NUMBER}", text)) != 4:
        return None
    opening, inflows, outflows, closing = amounts
    if inflows != 0 or outflows != 0 or opening != closing:
        return None
    return XP, {"verified_opening_balance": float(opening), "verified_closing_balance": float(closing),
                "financial_controls_validated": 1, "printed_balance_checks": 4}


def _bradesco(lines, text):
    declaration = "NAO HA LANCAMENTOS PARA ESTE TIPO DE EXTRATO. (SMI.WSE.0004)"
    if lines.count(declaration) != 2 or re.findall(r"FOLHA\s+(\d+)/(\d+)", text) != [("1", "1")]:
        return None
    required = ("TOTAL DISPONIVEL (R$)", "INVESTIMENTO SEM BAIXA AUTOMATICA (R$)", "(A+B)", "ULTIMOS LANCAMENTOS")
    if not all(key in text for key in required):
        return None
    periods = [i for i, line in enumerate(lines) if re.search(rf"^EXTRATO DE:.*ENTRE\s+({DATE})\s+E\s+({DATE})$", line)]
    if len(periods) != 1:
        return None
    period = re.search(rf"ENTRE\s+({DATE})\s+E\s+({DATE})$", lines[periods[0]])
    if day(period[1]) > day(period[2]):
        return None
    for line in lines[periods[0] + 1:]:
        if line not in (declaration, "ULTIMOS LANCAMENTOS") and not re.fullmatch(
                rf"OS DADOS ACIMA TEM COMO BASE {DATE} (?:AS )?\d{{2}}H\d{{2}} E ESTAO SUJEITOS A ALTERACOES\.", line):
            return None
    values = [money(line) for line in lines[:periods[0]] if re.fullmatch(NUMBER, line)]
    if len(values) != 3 or values[0] + values[1] != values[2]:
        return None
    # Available funds are a snapshot, not the queried period's ledger balances.
    return BRADESCO, {"financial_controls_validated": 0, "balance_validation_status": "not_available"}
