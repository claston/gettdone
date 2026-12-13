"""Conservative shared holder recognition from native text and OCR, with source references."""

import hashlib
import re
import unicodedata

from app.application.bank_catalog import resolve_bank_code_from_name
from app.application.organization_suggestions import build_source_evidence

TAX = r"(?:\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}|\d{3}\.?\d{3}\.?\d{3}-?\d{2})(?!\d|[./-]\d)"
FORMATTED_TAX = r"(?:\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{3}\.\d{3}\.\d{3}-\d{2})"
IDENTITY_VERSION = 9
MASKED_TAX = r"(?=[\d.*•/-]*[*•])[\d.*•/-]{11,22}"
IDENTIFIER = r"\d[\d.]*(?:-[\dXx]+)?(?=$|[\s/|A-Za-zÀ-ÿ])"
ORIGIN_LABEL = r"(?:COOPERATIVA|COOP\.?|AG[EÊ]NCIA|(?<![A-ZÀ-Ÿ])AG\.?|CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?|C/C|CC|BANCO)"
TAX_LABEL = r"(?:CPF\s*/\s*CNPJ|CNPJ\s*/\s*CPF|CNPJ|CPF)"
NAME_LABEL = r"(?:TITULAR|NOME DO TITULAR|RAZAO SOCIAL|ASSOCIADO|EMPRESA/CNPJ|CLIENTE|CONTRATANTE|NOME)"
HEADER_FIELDS = re.compile(r"(?=(?<!/)(?:" + ORIGIN_LABEL + r"|PER[IÍ]ODO|" + TAX_LABEL + r"|" + NAME_LABEL + r")\s*(?::|(?=\d)))", re.I)


def normalized(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _plain(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)).upper()


def account_identity(source):
    """Typed origin scope: never equate a cooperative number with a bank agency."""
    bank, branch, cooperative, number = (normalized(source.get(key))
        for key in ("bank_code", "branch", "cooperative", "account_number"))
    return (bank, branch, cooperative, number) if bank and bank != "000" and number and (branch or cooperative) else None


def account_signature(source):
    identity = account_identity(source)
    return hashlib.sha256("\x1f".join(identity).encode()).hexdigest() if identity else None


def _ordered_identity_columns(raw):
    """Recover the owner tax/agency/account columns in either native reading order."""
    plain = _plain(raw.strip())
    reversed_account = re.fullmatch(
        r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s*IMPRESSO EM\s*(" + IDENTIFIER
        + r")\s+CONTA CORRENTE:\s*(\d{3,5})\s*COOPERATIVA:", plain)
    if reversed_account:
        return f"Cooperativa: {reversed_account[3]} Conta Corrente: {reversed_account[2]} Impresso em {reversed_account[1]}"
    combined_account = re.match(r"AGENCIA\s*/\s*CONTA\s*:?\s*(\d[\d.]*-?\d)\s*/\s*(\d[\d.]*-?\d)(?=$|\s+SALDO\b)", plain)
    if combined_account:
        return f"Conta: {combined_account[2]} Agência: {combined_account[1]}" + plain[combined_account.end():]
    report = re.fullmatch(r"RELATORIO DE MOVIMENTACOES\s+(.+?)\s+[-–]\s*(CNPJ|CPF)\s*:\s*(" + TAX + ")", plain)
    if report:
        name = re.split(r"\s+[-–]\s*(?:CNPJ|CPF)\s*:", raw.strip(), flags=re.I)[0]
        name = re.sub(r"^Relat[óo]rio de movimenta[çc][õo]es\s+", "", name, flags=re.I)
        return f"Titular: {name} {report[2]}: {report[3]}"
    token = r"(?:" + TAX + "|" + MASKED_TAX + ")"
    values_first = re.fullmatch(r"(" + token + r")\s+(\d{3,6}(?:-\d)?)\s+(CPF|CNPJ)\s+AGENCIA\s+CONTA", plain)
    if values_first:
        return f"{values_first[3]}: {values_first[1]} Agência: {values_first[2]} Conta:"
    labels_first = re.fullmatch(r"(CPF|CNPJ)\s*:?\s*(" + token + r")\s+AGENCIA\s*:?\s*(\d{3,6}(?:-\d)?)\s+CONTA\s*:?", plain)
    if labels_first:
        return f"{labels_first[1]}: {labels_first[2]} Agência: {labels_first[3]} Conta:"
    return raw


def _column_values(raw, value_line, keys, labels):
    """Use printed column boundaries; whitespace token counts do not establish field roles."""
    columns = list(re.finditer(r"\S(?:.*?\S)?(?=\s{2,}|$)", raw))
    gaps = list(re.finditer(r"\s{2,}", value_line))
    boundaries = [0]
    for column in columns[1:]:
        # Native text can shift a value one or two character positions from its label.
        gap = next((gap for gap in gaps if gap.start() <= column.start() <= gap.end() + 2), None)
        if gap is None:
            break
        boundary = min(column.start(), gap.end())
        if boundary <= boundaries[-1]:
            break
        boundaries.append(boundary)
    if len(boundaries) != len(keys):
        return None
    values = [value_line[start:end].strip() for start, end in zip(boundaries, [*boundaries[1:], len(value_line)])]
    for key, value in zip(keys, values):
        label = labels[key]
        if label in {"Agência", "Conta"} and not re.fullmatch(IDENTIFIER, value):
            return None
        if label in {"CNPJ", "CPF", "CNPJ/CPF"} and not re.fullmatch(
                r"(?:" + TAX + "|" + MASKED_TAX + ")", re.sub(r"\s+", "", value)):
            return None
        if label in {"Nome", "Cliente"} and not _holder_candidate(value):
            return None
    return values


def _identity_column_lines(lines, ambiguous_lines):
    """Recover explicitly labelled columns without guessing unlabeled numbers or moving line references."""
    lines = list(lines)
    labels = {
        "NOME": "Nome", "CLIENTE": "Cliente", "DOCUMENTO": "CNPJ/CPF", "CNPJ": "CNPJ", "CPF": "CPF",
        "AGENCIA": "Agência", "AGENCIA (PREFIXO/DV)": "Agência", "CONTA": "Conta", "CONTA NO/DV": "Conta",
        "INSTITUICAO": "", "CLIENTE CORRENTE": "", "GS": "", "POSICAO": "", "DATA DE EMISSAO": "",
        "DATA DA ABERTURA": "",
    }
    months = r"(?:JANEIRO|FEVEREIRO|MARCO|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO)"
    for index, raw in enumerate(lines):
        # Normalize spaces around punctuation only in a complete formatted tax ID.
        raw = re.sub(r"(?<![\d.])\d{2}\s*\.\s*\d{3}\s*\.\s*\d{3}\s*/\s*\d{4}\s*-\s*\d{2}(?!\d)",
                     lambda m: re.sub(r"\s+", "", m[0]), raw)
        lines[index] = raw
        cells = re.split(r"\s{2,}", raw.strip())
        keys = [_plain(cell).rstrip(":") for cell in cells]
        if len(keys) < 2 or any(key not in labels for key in keys):
            continue
        next_index = next((j for j in range(index + 1, min(index + 4, len(lines))) if lines[j].strip()), None)
        if next_index is None:
            continue
        values = _column_values(raw, lines[next_index], keys, labels)
        if values is None:
            ambiguous_lines.add(index + 1)
            continue
        fields = []
        for key, value in zip(keys, values):
            label = labels[key]
            if label in {"Nome", "Cliente"}:
                value = re.split(months + r"/\d{4}(?:\s|$)", value, maxsplit=1, flags=re.I)[0].strip()
            if label:
                fields.append(f"{label}: {value}")
        lines[index] = ""
        lines[next_index] = " ".join(fields)
    for index in range(len(lines) - 1):
        # The document label may end the name column while its value wraps below.
        wrapped = re.match(r"^(.+?)\s+(CNPJ|CPF)\s*(?=(?:AG[EÊ]NCIA|CONTA|$))", lines[index].strip(), re.I)
        if wrapped and _unlabelled_holder(wrapped[1]) and re.fullmatch(TAX, lines[index + 1].strip()):
            tail = lines[index].strip()[wrapped.end():]
            lines[index] = f"Titular: {wrapped[1]} {wrapped[2]}: {lines[index + 1].strip()} {tail}"
            lines[index + 1] = f"{wrapped[2]}: {lines[index + 1].strip()}"
    return lines


def _header_has_named_holder(block):
    """A product section needs a separate, already printed customer identity."""
    joined = _joined_header_fields(block)
    for _, line in joined:
        name = re.match(r"^" + NAME_LABEL + r"\s*[:\-]\s*(.+)", line, re.I)
        account = re.match(r"^CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?\s*:?\s*" + IDENTIFIER, line, re.I)
        if name and _holder_candidate(name[1]):
            return True
        if account and _unlabelled_holder(line[account.end():]):
            return True
    return any(name for name, _, _ in _adjacent_holders(joined))


def _header_blocks(text, *, issue_codes=None):
    block, active = [], True
    ambiguous_lines = set()
    lines = _identity_column_lines(str(text).splitlines(), ambiguous_lines)
    for index in range(len(lines) - 1):
        for prefix_pattern, tail_pattern in ((r"\d{2}\.\d{3}\.\d{3}/\d{4}-", r"\d{2}"),
                                             (r"\d{2}\.\d{3}\.\d{3}", r"/\d{4}-\d{2}")):
            prefix = re.search(r"\bCNPJ\s*:?\s*(" + prefix_pattern + ")", lines[index], re.I)
            if prefix and re.fullmatch(tail_pattern, lines[index + 1].strip()):
                tail = lines[index + 1].strip()
                lines[index] = lines[index][:prefix.end()] + tail + " " + lines[index][prefix.end():].lstrip()
                lines[index + 1] = "CNPJ: " + prefix[1] + tail
                break
    for index, raw in enumerate(lines, 1):
        # These native font characters encode punctuation, never missing digits.
        raw = raw.replace("\ue088", "-")
        raw = re.sub(r"(?<=\d)[–−](?=\d)", "-", raw)
        raw = re.sub(r"(?<=\d)\s+-\s+(?=[\dXx](?:\s|$))", "-", raw)
        raw = re.sub(r"(?<=[A-Za-zÀ-ÿ])\.{2,}(?=\s*:)", "", raw)
        raw = re.sub(r"(" + TAX_LABEL + r"\s*:\s*" + TAX + r")\s+(\d+)\s+(\d[\d.-]*)"
                     r"\s*Ag[eê]ncia:\s*Conta:", r"\1 Agência: \2 Conta: \3", raw, flags=re.I)
        raw = _ordered_identity_columns(raw)
        titled_name = re.fullmatch(r"(.+?)\s*-\s*EXTRATO DE CONTA CORRENTE\s*(.*)", raw.strip(), re.I)
        if titled_name and _unlabelled_holder(titled_name[1]):
            raw = f"Titular: {titled_name[1]} {titled_name[2]}"
        unseparated_customer = re.fullmatch(r"Cliente\s*([A-ZÀ-Ý].+)", raw.strip())
        if (unseparated_customer and _plain(raw.strip()) != "CLIENTE CORRENTE"
                and active and any("EXTRATO" in _plain(value) for _, value in block)):
            raw = "Cliente: " + unseparated_customer[1]
        if index > 1 and any("RELATORIO DE MOVIMENTACOES" in _plain(value) for value in lines[max(0, index - 3):index - 1]):
            report_account = re.fullmatch(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .&]*\s+[-–]\s+(\d{3,6})\s+[-–]\s+(\d[\d.]*-\d)", raw.strip())
            if report_account:
                raw = f"Agência: {report_account[1]} Conta: {report_account[2]}"
        plain = _plain(raw.strip())
        if re.match(r"^EXTRATO(?:\s+(?:CONSOLIDADO\s+)?(?:DE\s+)?CONTA|\s+BANCARIO|\s+MENSAL(?:\s*/\s*POR PERIODO)?$)\b", plain):
            if block:
                yield block
            block, active = [], True
        date = r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"
        header_date = (re.fullmatch(date + r"\s*(?:[-,]|A|ATE)?\s*(?:\d{1,2}:\d{2}(?::\d{2})?"
                                   r"(?:\s+INTERNET BANKING(?:\s+\w+)*)?|" + date + r")", plain)
                       or re.fullmatch(date + r"\s+EXTRATO\s+(?:DE\s+)?CONTA CORRENTE\s+\d{2}:\d{2}:\d{2}", plain)
                       or re.fullmatch(date, plain) and index < len(lines)
                       and re.match(r"^(?:" + ORIGIN_LABEL + r"|" + TAX_LABEL + r")\s*:", _plain(lines[index].strip())))
        if re.fullmatch(date, plain) and any(re.match(r"^(?:DATA (?:REF|PROC)|HORA PROC)\s*:", _plain(line))
                                                for _, line in block[-8:]):
            header_date = True
        dated_movement = re.match(r"^\d{1,2}[/.-]\d{1,2}\b", plain) and not header_date
        fund_section = (re.search(r"\b(?:FUNDO|FIC|FIF|RF|RENDA FIXA)\b.*\s[-–]\s*CNPJ\s*:", plain)
                        and any(re.match(r"^MES/ANO REFERENCIA", _plain(value)) for _, value in block)
                        and any(re.match(r"^CONTA(?:\s+CORRENTE)?\s*:?\s*" + IDENTIFIER, _plain(value)) for _, value in block)
                        and not re.match(r"^" + NAME_LABEL + r"\s*:", plain)
                        and _header_has_named_holder(block))
        if (dated_movement or fund_section
                or "VALORES EM R$" in plain
                or plain.startswith(("HISTORICO DE MOVIMENTACAO", "MOVIMENTACOES", "LANCAMENTOS"))
                or re.fullmatch(r"INFORMACOES\s+DO\s+COMPROVANTE\s*:?", plain)
                or plain.startswith(("FALE COM NOSSA CENTRAL", "OUVIDORIA:", "SAC:", "©", "COPYRIGHT"))
                or plain == "DATA"
                or plain.startswith("NOME ") and "DATA DE PAGAMENTO" in plain
                or plain.startswith(("DIA ", "DT. ", "IDENTIFICACAO")) and any(
                    word in plain for word in ("HISTORICO", "LANCAMENTO"))
                or plain.startswith("DATA") and any(word in plain for word in ("VALOR", "HISTORICO", "DESCRICAO"))):
            if block:
                yield block
            block, active = [], False
        if active:
            if index in ambiguous_lines and issue_codes is not None:
                issue_codes.add("ambiguous_header_columns")
            # Native PDFs can concatenate adjacent columns without spaces; keep their physical line reference.
            block.extend((index, part.strip()) for part in HEADER_FIELDS.split(raw) if part.strip())
    if block:
        yield block


def _joined_header_fields(block):
    """Join a standalone label to its next value, keeping the physical label line."""
    result, index = [], 0
    labels = r"(?:" + ORIGIN_LABEL + r"|" + NAME_LABEL + r"|DOCUMENTO|" + TAX_LABEL + r")"
    while index < len(block):
        line_number, line = block[index]
        if (re.fullmatch(labels + r"\s*:?\s*", _plain(line)) and index + 1 < len(block)
                and not re.match(r"^[^:]+:", block[index + 1][1])
                and not re.match(r"^(?:" + labels + r")(?:\s|$)", _plain(block[index + 1][1]))):
            line = line.rstrip(":") + ": " + block[index + 1][1]
            index += 1
        result.append((line_number, line))
        index += 1
    return result


def _holder_candidate(value):
    value = value.strip(" /|•·–-\t")
    pair = re.fullmatch(r"(.+?)\s+[•|]\s*" + FORMATTED_TAX, value)
    if pair:
        value = pair[1].strip()
    value = re.sub(r"^Per[ií]odo\s+de\s+\d{1,2}/\d{1,2}/\d{4}\s+a\s+\d{1,2}/\d{1,2}/\d{4}\s+[–-]\s+", "", value, flags=re.I)
    plain = _plain(value)
    if (not 3 <= len(value) <= 160 or not re.search(r"[A-Z]", plain) or ":" in value
            or plain in {"CLIENTE", "CLIENTE CORRENTE", "CORRENTE", "CONSULTAS"}
            or re.match(r"^(?:SOLICITADO POR|NOME DO USUARIO|OPERADOR)\b", plain)
            or re.match(r"^(?:CEP\s*:?\s*)?\d{5}-\d{3}(?:\s|$)", plain)
            or re.match(r"^\d{3}\s*[-–]\s+", plain)
            or re.match(r"^(?:CONTA|AGENCIA)(?=\d)", plain)
            or re.match(r"^\d[\d.-]*\s+CONTA CORRENTE\b", plain)
            or all(len(word) == 1 for word in plain.split())
            or "©" in value or re.search(r"\bCOPYRIGHT\b", plain)
            or re.match(r"^(?:JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)\s+\d{4}(?:\b|(?=\d+[|/]\d))", plain)
            or re.search(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|R\$", plain)
            or re.search(r"\b(?:SCFI|INSTITUICAO DE PAGAMENTO)\b", plain)
            or re.fullmatch(r"(?:MINHA|MEU|SUA|SEU)(?:\s*(?:CONTA|AGENCIA))?\d*", plain)
            or re.match(r"^(?:EXTRATO|RELATORIO|SALDO|DADOS|INFORMACOES|PERIODO|PAGINA|EMITIDO|GERADO|DATA|"
                        r"BANCO\b|INSTITUICAO\b|COOPERATIVA\b|AGENCIA\b|CONTA\b|CPF\b|CNPJ\b|"
                        r"NOME\b|TITULAR\b|CLIENTE\s*-|DOCUMENTO\b|INVESTIMENTO\b|MENSAL\b|PDF\b)", plain)):
        return ""
    return value


def _unlabelled_holder(value):
    name = _holder_candidate(value)
    return name if name and not resolve_bank_code_from_name(name) else ""


def _itau_monthly_mailing_holders(block):
    """The monthly account cover prints the recipient between postal routing and the street."""
    heading = " ".join(_plain(line) for _, line in block[:4])
    if not re.match(r"^EXTRATO\s*MENSAL\s+AG\s+\d{4}\s+CC\s+\d{5}-\d(?!\d)", heading):
        return
    for position in range(3, min(10, len(block) - 3)):
        if not re.match(r"^(?:CTC|CDD)\s+\S", _plain(block[position][1])):
            continue
        ref, recipient = block[position + 1]
        street = _plain(block[position + 2][1])
        postal_address = block[position + 3:position + 8]
        if (re.match(r"^(?:R|RUA|AV|AVENIDA|AL|ALAMEDA|PCA|PRACA|ESTRADA|RODOVIA|TRAVESSA)\.?\s+\S", street)
                and any(re.match(r"^\d{5}-\d{3}\s+[A-Z]", _plain(line)) for _, line in postal_address)
                and (name := _unlabelled_holder(recipient))):
            yield name, "", (ref,)


def _adjacent_holders(block, *, bank_code="", statement_title=False, issue_codes=None):
    """Accept unlabeled names only with supporting evidence in the account header."""
    if bank_code == "341":
        yield from _itau_monthly_mailing_holders(block)
    origin = any(re.match(r"^(?:CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?|C/C|CC)\s*:?\s*" + IDENTIFIER,
                          _plain(line)) for _, line in block)
    account_section = any(_plain(line) == "DADOS DA CONTA" for _, line in block)
    for position, (line_number, line) in enumerate(block[:-1]):
        if re.fullmatch(r"NOME\s*/\s*RAZAO SOCIAL\s+CPF\s*/\s*CNPJ", _plain(line)):
            ref, value = block[position + 1]
            pair = re.fullmatch(r"(.+?)\s+(" + TAX + r")", value)
            if pair and (name := _holder_candidate(pair[1])):
                yield name, normalized(pair[2]), (line_number, ref)
    initial_owner = (statement_title and len(block) > 1 and _unlabelled_holder(block[0][1])
                     and re.match(r"^" + TAX_LABEL + r"\s*:\s*" + TAX + r"$", _plain(block[1][1])))
    monthly_title = any(re.fullmatch(r"EXTRATO MENSAL(?:\s*/\s*POR PERIODO)?", _plain(value)) for _, value in block)
    for position, (line_number, line) in enumerate(block):
        # A printed name directly below a statement title and above an account-shaped value.
        # Recover the name only: an unlabeled number is not enough to assign an account role.
        if (position and position + 1 < len(block) and "EXTRATO DE CONTA CORRENTE" in _plain(block[position - 1][1])
                and re.fullmatch(r"\d{3,12}-[\dX]", block[position + 1][1])
                and (name := _unlabelled_holder(line))):
            yield name, "", (line_number,)
        masked_pair = re.fullmatch(r"(.+?)\s+-\s+([\d.*•/-]*[*•][\d.*•/-]*)", line)
        if origin and masked_pair and (name := _unlabelled_holder(masked_pair[1])):
            yield name, "", (line_number,)
    if not origin and not initial_owner and not monthly_title:
        return
    for position, (line_number, line) in enumerate(block):
        if not origin and not monthly_title and position != 1:
            continue
        plain = _plain(line)
        pair = re.fullmatch(r"(.+?)\s+[•|]\s*(" + FORMATTED_TAX + ")", line)
        if pair and (name := _unlabelled_holder(pair[1])):
            yield name, normalized(pair[2]), (line_number,)
        tax = re.match(r"^" + TAX_LABEL + r"\s*:?\s*(" + TAX + r")(?!\d)", plain)
        masked = re.fullmatch(TAX_LABEL + r"\s*:\s*" + MASKED_TAX, plain)
        tax_value = re.match(r"^" + TAX_LABEL + r"(?:\s+(?:DO\s+)?TITULAR)?\s*:\s*(.*)", plain)
        if (tax is None and tax_value and re.search(r"\d", tax_value[1]) and not re.fullmatch(TAX, tax_value[1])
                and not masked and position):
            ref, previous = block[position - 1]
            if name := _unlabelled_holder(previous):
                if issue_codes is not None:
                    issue_codes.add("unreadable_holder_tax_id")
                yield name, "", (ref, line_number)
        if masked and position:
            ref, previous = block[position - 1]
            if line_number - ref <= 1 and (name := _unlabelled_holder(previous)):
                yield name, "", (ref, line_number)
        if account_section:
            tax = tax or re.match(r"^DOCUMENTO\s*:\s*(" + TAX + r")(?!\d)", plain)
        if tax:
            # Tax labels belonging to a bank/issuer do not establish holder identity.
            candidates = [((line_number,), line[tax.end():])]
            # OCR can interleave a logo and agency column. Cross only those fields,
            # and only when the tax is physically beside an explicit origin account.
            nearby_account = any(abs(ref - line_number) <= 1 and re.match(
                r"^(?:CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?|C/C|CC)\s*:?\s*" + IDENTIFIER, _plain(value)
            ) for ref, value in block)
            if nearby_account:
                crossed_logo = False
                crossed_agency = False
                same_line_account = any(ref == line_number and re.match(
                    r"^CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?\s*:?\s*" + IDENTIFIER, _plain(value)
                ) for ref, value in block)
                for ref, value in reversed(block[max(0, position - 3):position]):
                    if line_number - ref > 3:
                        break
                    if resolve_bank_code_from_name(value.strip()) or _plain(value) == "NU":
                        crossed_logo = True
                        continue
                    if re.fullmatch(r"(?:AGENCIA|AG\.?)\s*:?\s*" + IDENTIFIER, _plain(value)):
                        crossed_agency = True
                        continue
                    if crossed_logo and (same_line_account or crossed_agency) and _unlabelled_holder(value):
                        candidates.append(((ref,), value))
                    break
            if position and line_number - block[position - 1][0] <= 1:
                previous_number, previous = block[position - 1]
                previous_refs = (previous_number,)
                if position > 1 and resolve_bank_code_from_name(previous.strip()):
                    # A logo can be interleaved by OCR. Only cross it when the tax field
                    # shares its physical line with the origin account, not issuer tax alone.
                    owner_line, owner = block[position - 2]
                    same_line_account = any(ref == line_number and re.match(
                        r"^(?:CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?|C/C|CC)\s*:?\s*" + IDENTIFIER, _plain(value)
                    ) for ref, value in block)
                    if same_line_account and line_number - owner_line <= 2:
                        previous, previous_refs = owner, (owner_line,)
                elif position > 1:
                    earlier_number, earlier = block[position - 2]
                    prefix_name, tail_name = _unlabelled_holder(earlier), _unlabelled_holder(previous)
                    if (prefix_name and tail_name and not resolve_bank_code_from_name(prefix_name)
                            and not re.search(r"\b(?:LTDA|EIRELI|S\.?A\.?)$", _plain(prefix_name))
                            and (re.match(r"^(?:DE|DA|DO|DOS|DAS|E)\b", _plain(tail_name))
                                 or re.search(r"\b(?:LTDA|EIRELI|S\.?A\.?)$", _plain(tail_name)))):
                        previous = prefix_name + " " + tail_name
                        previous_refs = (earlier_number, previous_number)
                candidates.append((previous_refs, previous))
                if (position > 1 and re.match(r"^CONTA\s+INVESTIMENTO\s*:", _plain(previous))
                        and line_number - block[position - 2][0] <= 2):
                    ref, value = block[position - 2]
                    candidates.append(((ref,), value))
            for ref, candidate in candidates:
                name = _unlabelled_holder(candidate)
                if name:
                    yield name, normalized(tax[1]), (*ref, line_number)
            if account_section:
                yield "", normalized(tax[1]), (line_number,)
        # The holder may precede agency/account fields, even on the same physical line.
        if (re.match(r"^(?:AGENCIA|AG\.?)\s*:?\s*" + IDENTIFIER, plain) and position
                and not any(re.match(r"^" + NAME_LABEL + r"\s*[:\-]", _plain(value)) for _, value in block)):
            ref, previous = block[position - 1]
            if line_number - ref <= 1 and (name := _unlabelled_holder(previous)):
                yield name, "", (ref,)
        if re.match(r"^BANCO\s*:?\s*\d{3}\b", plain) and position:
            ref, previous = block[position - 1]
            if ref == line_number and (name := _unlabelled_holder(previous)):
                yield name, "", (ref,)


def identify_statement(analysis, *, page_texts=(), representation="native"):
    source = build_source_evidence(analysis)
    holders, taxes, references, accounts = {}, set(), [], []
    issue_codes = set()
    if source["holder_name"]:
        holders[" ".join(_plain(source["holder_name"]).split())] = source["holder_name"]
    if source["holder_tax_id"]:
        taxes.add(source["holder_tax_id"])
    for page, text in enumerate(page_texts or (), 1):
        for block in _header_blocks(text, issue_codes=issue_codes):
            block = _joined_header_fields(block)
            branches, cooperatives, numbers = set(), set(), set()
            block_has_account = any(re.match(r"^(?:CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?|C/C|CC)\s*:?\s*" + IDENTIFIER,
                                             _plain(value)) for _, value in block)
            for name, tax, refs in _adjacent_holders(
                block, bank_code=source["bank_code"],
                statement_title=bool(re.search(r"(?im)^\s*EXTRATO(?:\s|$)", text)), issue_codes=issue_codes,
            ):
                if name:
                    holders.setdefault(" ".join(_plain(name).split()), name)
                if tax:
                    taxes.add(tax)
                references.extend((page, ref) for ref in refs)
            for position, (line_number, line) in enumerate(block):
                plain = _plain(line)
                printed_bank = re.match(r"^BANCO\s*:\s*(\d{3})\b", plain)
                if printed_bank:
                    source["bank_code"] = printed_bank[1]
                    references.append((page, line_number))
                name = re.match(r"^" + NAME_LABEL + r"\s*[:\-]\s*(.+)", plain)
                if name and re.match(r"^NOME\s*[:\-]", plain) and not block_has_account:
                    # A bare Nome field on a body-only page usually describes a counterparty.
                    name = None
                raw_name = ""
                if name:
                    raw_name = re.split(r"[:\-]\s*", line, maxsplit=1)[1]
                    raw_name = re.split(r"\s*(?:\||CPF|CNPJ)\s*[:\-]?", raw_name, maxsplit=1, flags=re.I)[0].strip()
                tax = re.match(r"^(?:CPF\s*/\s*CNPJ|CNPJ\s*/\s*CPF|CPF|CNPJ)\s+(?:DO\s+)?TITULAR\s*[:\-]?\s*(" + TAX + r")\b", plain)
                if not tax and name:
                    tax = re.search(r"\b(" + TAX + r")\b", plain)
                    if not tax and position and block[position - 1][0] == line_number:
                        tax = re.fullmatch(TAX_LABEL + r"\s*:\s*(" + TAX + r")", _plain(block[position - 1][1]))
                    if not tax and position + 1 < len(block):
                        tax = re.match(r"^\s*(?:CPF\s*/\s*CNPJ|CNPJ|CPF)\s*:\s*(" + TAX + r")\b", _plain(block[position + 1][1]))
                if tax:
                    taxes.add(normalized(tax[1]))
                    references.append((page, line_number))
                    if raw_name:
                        raw_name = re.sub(r"\s*[-|•·]?\s*" + TAX + r"\s*$", "", raw_name).strip()
                known_tax = re.match(r"^" + TAX_LABEL + r"\s*:\s*(" + TAX + ")$", plain)
                if known_tax and normalized(known_tax[1]) in taxes:
                    references.append((page, line_number))
                for label, values in ((r"(?:AGENCIA|AG\.?)", branches), (r"(?:COOPERATIVA|COOP\.)", cooperatives)):
                    identifier = re.match(r"^" + label + r"\s*:?\s*(" + IDENTIFIER + ")", plain)
                    if identifier:
                        values.add(identifier[1])
                        references.append((page, line_number))
                account = re.match(r"^(?:CONTA(?:\s+(?:CORRENTE|INVESTIMENTO))?|C/C|CC)\s*:?\s*(" + IDENTIFIER + ")", line, re.I)
                composite = re.match(r"^CONTA\s*:\s*(\d{3,5})\s*[|/]\s*\d{3,5}\s*[|/]\s*(" + IDENTIFIER + ")", line, re.I)
                if composite:
                    branches.add(composite[1])
                    numbers.add(composite[2])
                    references.append((page, line_number))
                    continue
                if account and re.match(r"/\d", line[account.end():]):
                    # A displaced label followed by a period date is not an account.
                    account = None
                if account and "-" not in account[1] and re.match(r"/[A-Za-z]", line[account.end():]):
                    source["account_reference"] = line[account.start(1):].strip()
                    if normalized(source["account_number"]) == normalized(account[1]):
                        source["account_number"] = ""
                    account = None
                table_account = re.match(r"^(\d{3,8})\s*\|\s*(" + IDENTIFIER + ")", plain)
                if table_account and any(re.match(r"^AGENCIA\s*\|\s*CONTA\b", _plain(value)) for _, value in block):
                    branches.add(table_account[1])
                    numbers.add(table_account[2])
                    references.append((page, line_number))
                if account:
                    numbers.add(account[1])
                    references.append((page, line_number))
                    suffix = line[account.end():].strip()
                    if suffix.startswith("/"):
                        candidate = suffix[1:].strip()
                        if re.search(r"[A-Z]", _plain(candidate)) and _plain(candidate) not in {
                            "POUPANCA", "CONTA CORRENTE", "CONTA SALARIO", "CORRENTE",
                        }:
                            raw_name = candidate
                    elif suffix and not suffix.startswith(("|", "-", "•", "·")) and (candidate := _holder_candidate(suffix)):
                        # Some native PDFs concatenate account digits and the customer name.
                        raw_name = candidate
                if raw_name and (raw_name := _holder_candidate(raw_name)):
                    if position + 1 < len(block):
                        suffix_line, suffix = block[position + 1]
                        suffix = re.sub(r"\s+", "", _plain(suffix))
                        if (suffix_line > line_number
                                and re.fullmatch(r"(?:LTDA\.?|EIRELI|S\.?A\.?|ME|EPP)", suffix)):
                            raw_name += " " + suffix
                            references.append((page, suffix_line))
                    holders.setdefault(" ".join(_plain(raw_name).split()), raw_name)
                    references.append((page, line_number))
            for number in sorted(numbers):
                branch = next(iter(branches)) if len(branches) == 1 else ""
                cooperative = next(iter(cooperatives)) if len(cooperatives) == 1 else ""
                if not branch and not cooperative and normalized(number) == normalized(source["account_number"]):
                    branch = source["branch"]
                accounts.append({"bank_code": source["bank_code"], "branch": branch,
                                 "cooperative": cooperative, "account_number": number})
    # Repeated page headers and punctuation variations do not create multiple source accounts.
    accounts = list({(a["bank_code"], normalized(a["branch"]), normalized(a["cooperative"]), normalized(a["account_number"])): a
                     for a in accounts}.values())
    source.update(
        version=IDENTITY_VERSION,
        holder_name=next(iter(holders.values())) if len(holders) == 1 else "",
        holder_tax_id=next(iter(taxes)) if len(taxes) == 1 else "",
        cooperative="", references=[{"page": p, "line": n} for p, n in dict.fromkeys(references)][:40],
        representation=representation, accounts=accounts,
    )
    if len(accounts) == 1:
        source.update(accounts[0])
    if len(accounts) > 1:
        source["branch"], source["account_number"] = "", ""
    if issue_codes:
        source["identity_issues"] = sorted(issue_codes)
    source["confidence"] = ("ambiguous" if issue_codes or len(taxes) > 1 or len(holders) > 1 else "strong" if len(taxes) == 1
                            else "source_account" if holders and account_identity(source) else "name" if holders else "missing")
    return source


def identify_native_statement(analysis, *, raw_bytes, page_texts):
    """Recover displaced native columns locally. This path never calls OCR or AWS."""
    source = identify_statement(analysis, page_texts=page_texts)
    if source["confidence"] == "ambiguous" or all(source.get(key) for key in ("holder_name", "holder_tax_id", "account_number")):
        return source
    try:
        from io import BytesIO

        from app.application.parsers.pdf.reader import open_pdf_reader

        reader = open_pdf_reader(BytesIO(raw_bytes))
        native_pages = [page.extract_text() or "" for page in reader.pages]
        source = _prefer_native_source(source, identify_statement(analysis, page_texts=native_pages), text_mode="plain")
        if source["confidence"] == "ambiguous" or all(source.get(key) for key in ("holder_name", "holder_tax_id", "account_number")):
            return source
        layout_pages = [page.extract_text(extraction_mode="layout") or "" for page in reader.pages]
    except Exception:
        # A second text representation is optional; do not fail an otherwise valid conversion.
        return source
    return _prefer_native_source(source, identify_statement(analysis, page_texts=layout_pages), text_mode="layout")


def _prefer_native_source(source, candidate, *, text_mode):
    fields = ("holder_name", "holder_tax_id", "bank_code", "branch", "cooperative", "account_number")
    if not candidate["references"]:
        # Metadata repeated without header evidence cannot contradict a printed identifier.
        return source
    if candidate["confidence"] == "ambiguous":
        source["confidence"] = "ambiguous"
        if candidate.get("identity_issues"):
            source["identity_issues"] = sorted(set(source.get("identity_issues", ())) | set(candidate["identity_issues"]))
            if "unreadable_holder_tax_id" in candidate["identity_issues"]:
                source["holder_tax_id"] = ""
            if not source.get("holder_name"):
                source["holder_name"] = candidate.get("holder_name", "")
            if (source.get("account_number") and candidate.get("account_number")
                    and normalized(source["account_number"]) == normalized(candidate["account_number"])):
                for key in ("branch", "cooperative"):
                    if not source.get(key):
                        source[key] = candidate.get(key, "")
            source["references"].extend({**ref, "text_mode": text_mode} for ref in candidate["references"])
        return source
    conflicts = [key for key in fields if source.get(key) and candidate.get(key)
                 and normalized(_plain(source[key])) != normalized(_plain(candidate[key]))]
    if conflicts:
        source["confidence"] = "ambiguous"
        for key in conflicts:
            source[key] = ""
        return source
    if sum(bool(candidate.get(key)) for key in fields) <= sum(bool(source.get(key)) for key in fields):
        return source
    if any(source.get(key) and not candidate.get(key) for key in fields):
        return source
    # Keep references interpretable: all selected fields come from this one representation.
    candidate["references"] = [{**ref, "text_mode": text_mode} for ref in candidate["references"]]
    return candidate
