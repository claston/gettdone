"""Printed pagination is evidence for review, never an extraction veto."""

import re

from app.application.normalization.text import normalize_upper_text as upper


def validate_statement_completeness(pages) -> bool:
    """Return possible incompleteness; omitted pages may contain only annexes."""
    if not pages:
        return False
    from app.application.parsers.pdf.statement_blocks import statement_blocks

    # Pagination inspection also runs before/after the opt-in account reader.
    # Account identity is enforced by the extraction route, not this warning.
    blocks = statement_blocks(pages, validate_identity=False)
    if blocks:
        return any(validate_statement_completeness(pages[block.start:block.stop]) for block in blocks)
    observed = []
    joined = upper("\n".join(pages))
    if ("SANTANDER" in joined
            and re.search(r"VOCE ALCANCOU O NUMERO MAXIMO DE CONSULTAS\b", joined)
            and "PARA VER TODOS OS LANCAMENTOS" in joined):
        return True
    # Issuer evidence belongs to the header/footer, not transaction payees.
    issuer_lines = "\n".join(upper(line) for page in pages for line in page.splitlines())
    bare_counter_layout = bool(re.search(r"(?:WWW\.)?MERCADOPAGO\.COM\b", joined)
                               or "EXTRATO CONSOLIDADO DE CONTA CORRENTE" in joined
                               or "BALANCETE" in joined and "AG. ORIGEM" in joined
                               or re.search(r"(?m)^MERCADO PAGO INSTITUICAO DE PAGAMENTO\b", issuer_lines)
                               or re.search(r"(?m)^BTG PACTUAL\b", "\n".join(upper(line) for line in pages[0].splitlines()[:12])))
    for physical, page in enumerate(pages, 1):
        text = "\n".join(upper(line) for line in page.splitlines())
        continuation = re.findall(r"(?m)^\s*CONTINUA NA PAGINA\s+(\d+)\s*$", text)
        if any(int(number) != physical + 1 or int(number) > len(pages) for number in continuation):
            return True
        text = re.sub(r"(?m)^\s*CONTINUA NA PAGINA\s+\d+\s*$", "", text)
        matches = re.findall(r"\b(?:PAGINA|FOLHA)\s*:?\s*(?:DE\s*)?(\d+)\s*(?:/|DE)\s*(\d+)\b", text)
        matches += re.findall(r"(?m)^PAG\.?\s*:?\s*(\d+)\s*(?:/|DE)\s*(\d+)$", text)
        # The same explicit page number can appear in the header and footer.
        # Distinct pairs, physical order and the total still have to agree.
        matches = list(dict.fromkeys(matches))
        if not matches and "EXTRATO CONSOLIDADO DE CONTA CORRENTE" in joined:
            matches = re.findall(r"(?m)^\s*PAGINA\s+(\d+)\s+(\d+)\s*$", text)
        if not matches:
            matches = re.findall(r"EXTRATO MENSAL[^\n]*?\b(\d{3})\s*[/|]\s*(\d{3})(?!\d)", text)
        if not matches:
            matches = re.findall(r"(?m)^\s*(?:\S*/EXTRATO|(?:VIACREDI AV - EXTRATO ESPECIAL )?REF:\S+)"
                                 r"[ \t]+(\d{1,3})[ \t]*/[ \t]*(\d{1,3})[ \t]*$", text)
        if not matches:
            matches = re.findall(r"BTG PACTUAL[^\n]*?\b(\d{1,3})\s*/\s*(\d{1,3})\b", text)
        if not matches:
            digits = r"\d{1,3}" if bare_counter_layout else r"\d{3}"
            # Bare small counters are accepted only in the printed footer.
            footer = "\n".join([line for line in text.splitlines() if line.strip()][-3:]) if bare_counter_layout else text
            matches = re.findall(rf"(?m)^\s*({digits})\s*/\s*({digits})\s*$", footer)
        if matches:
            if len(matches) != 1:
                return True
            number, total = map(int, matches[0])
            observed.append((physical, number, total))
        else:
            singles = re.findall(r"(?m)^[ \t]*(?:PAGINA|PAG\.?)[ \t]*:?[ \t]*(\d+)[ \t]*$", text)
            singles += re.findall(
                r"(?m)^VIACREDI AV - EXTRATO ESPECIAL REF\.\S+[ \t]+PAG[ \t]+(\d+)[ \t]*$", text)
            if singles and (len(singles) != 1 or int(singles[0]) != physical):
                return True
    return any(number != physical or total != len(pages) for physical, number, total in observed)
