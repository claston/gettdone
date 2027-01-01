"""Source facts by PDF block, independent of transaction and balance validation."""
import re
from collections import defaultdict
from decimal import Decimal

from app.application.bank_catalog import load_bank_catalog, resolve_bank_code_from_name
from app.application.bank_identity import resolve_statement_issuer
from app.application.errors import InvalidFileContentError, PdfFinancialValidationError
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.bradesco_monthly import UNATTRIBUTED_GRID, bind_monthly_owner, monthly_header
from app.application.parsers.pdf.empty_statement import CAIXA_PERSONAL_INACTIVE_LAYOUT
from app.application.parsers.pdf.layout_specific.wise import WISE_CURRENCIES, extract_wise_metadata
from app.application.parsers.pdf.statement_blocks import document_period
from app.application.pdf_document_segmentation import _statement_header, _statement_identity
from app.application.statement_currency import declared_unit

# Only labelled identifiers before the first posting. In particular, retain
# the exact case and punctuation of an opaque identifier, even when the
# numeric compatibility extractor would accept just a prefix.
_ACCOUNT = re.compile(
    r"(?im)^[ \t]*(?:n[úu]mero da )?conta(?: corrente| poupan[çc]a)?(?:[ \t]*:)?[ \t]*(?:\r?\n[ \t]*)?"
    r"(?=[\w.*•/-]*[0-9])([\w.*•/-]+)[ \t]*\r?$"
)
_INLINE_PAIR = re.compile(
    r"(?im)^[ \t]*(?:ag[eê]ncia|ag\.?)\s*:\s*([0-9]{3,8}(?:-[\da-z])?)[ \t|]+"
    r"(?:conta(?: corrente| poupan[çc]a)?|cc|c/c)\s*:\s*(?=[\w.-]*\d)([\w.-]+)(?=[ \t]*\r?$|[ \t]*\|)"
)


def _legal_footer(text, layout):
    # A layout alone is only a hint. Require a full, unique legal name
    # isolated immediately above pagination in the matching statement.
    from app.application.bank_resolver import resolve_bank_code

    lines = [normalize_upper_text(line) for line in text.splitlines() if line.strip()]
    if (len(lines) < 3 or not re.fullmatch(r"\d+\s*/\s*\d+", lines[-1])
            or "INSTITUICAO DE PAGAMENTO" not in lines[-2]):
        return None
    matches = {bank.code for bank in load_bank_catalog()
               if bank.active and normalize_upper_text(bank.name) == lines[-2]}
    if len(matches) == 1 and resolve_bank_code(layout_inference_name=layout) in matches:
        return next(iter(matches))
    return None


def _labelled_units(text, header):
    # Keep line boundaries: "cotação da moeda USD" and original purchase
    # amounts are not declarations of the statement's accounting unit.
    lines = [normalize_upper_text(line) for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        if re.fullmatch(r"MOEDA(?: DE CONTABILIZACAO)?\s*:?", line) and index + 1 < len(lines):
            line += " " + lines[index + 1]
        match = re.fullmatch(r"MOEDA(?: DE CONTABILIZACAO)?(?:\s*:\s*|\s+)([A-Z]{3})", line)
        if match and line in header:
            yield match[1]


def declared_currencies(texts):
    return {unit for text in texts for unit in _labelled_units(text, _statement_header(text))}


def _header_facts(texts, layout, *, scoped):
    headers = [_statement_header(text) for text in texts]
    currencies = {code for text, header in zip(texts, headers, strict=True) for code in _labelled_units(text, header)}
    facts = {}
    if currencies:
        facts["currencies"] = sorted(currencies)
    if scoped:
        # The account reader already owns the bank, type, number and period.
        return facts

    candidates = defaultdict(set)
    for text, header in zip(texts, headers, strict=True):
        literal = {m[1] for m in _ACCOUNT.finditer(text)
                   if normalize_upper_text(m[0]) in header and not re.fullmatch(r"\d+/\d+/\d+", m[1])}
        if literal:
            candidates["account_number"].update(literal)
        if layout == "native_posting_columns_v1":
            # This grid emits validated labels on separate lines, including
            # agencies whose check digit is a letter. Do not lose it to the
            # numeric fallback or search a posting for an alternative value.
            for line in text.splitlines():
                if match := re.fullmatch(r"AGENCIA:?\s+(\d+(?:-[\dX])?)", normalize_upper_text(line)):
                    candidates["bank_branch"].add(match[1])
        pairs = {m.groups() for m in _INLINE_PAIR.finditer(text) if normalize_upper_text(m[0]) in header}
        if pairs:
            for branch, account in pairs:
                candidates["bank_branch"].add(branch)
                candidates["account_number"].add(account)
        elif identity := _statement_identity(text):
            branch, number, _ = identity.split("|")
            if branch:
                candidates["bank_branch"].add(branch)
            if not literal:
                candidates["account_number"].add(number)
        elif re.search(r"\bAG:\s*\|\s*CC:", header):
            facts.setdefault("conflicts", []).append("account_number")
        elif match := re.search(r"\bAGENCIA\s*:?\s*(\d{3,8}(?:-\d)?)(?=\s|$)", header):
            candidates["bank_branch"].add(match[1])
        issuer = resolve_statement_issuer(text)
        if issuer and issuer.bank_name and (code := resolve_bank_code_from_name(issuer.bank_name)):
            candidates["bank_code"].add(code)
        elif not issuer and (code := _legal_footer(text, layout)):
            candidates["bank_code"].add(code)
            facts["bank_code_source"] = "footer"
        for code in re.findall(r"\bCODIGO DO BANCO\s*:?\s*(\d+)(?=\s|$)", header):
            candidates["bank_code"].add(code)
        for label, kind in (("CONTA CORRENTE", "CHECKING"), ("CONTA POUPANCA", "SAVINGS")):
            if label in header:
                candidates["account_type"].add(kind)
        if "PERIODO" in header or "EXTRATO MENSAL" in header or "MOVIMENTACOES DE" in header:
            if period := document_period(header):
                candidates["period"].add(period)
    if layout in WISE_CURRENCIES:
        try:
            wise = extract_wise_metadata("\n".join(texts))
        except PdfFinancialValidationError:
            facts.setdefault("conflicts", []).append("wise_metadata")
        else:
            candidates["account_number"].add(wise.account_number)
            facts["currencies"] = sorted(currencies | {wise.currency})
            if wise.balance_zone:
                facts["ledger_zone"] = wise.balance_zone
            if wise.start and wise.end:
                candidates["period"].add((wise.start.isoformat(), wise.end.isoformat()))
                if wise.period_zones:
                    facts["zones"] = [zone[1:-1] for zone in wise.period_zones]
                else:
                    facts.setdefault("conflicts", []).append("period")
    for key, values in candidates.items():
        if len(values) == 1:
            facts[key] = next(iter(values))
        else:
            facts.setdefault("conflicts", []).append(key)
    return facts


def statement_headers(parsed):
    """Bind declarations before any cross-block totals or reconciliation."""
    # A portfolio appendix can name a different issuer or currency. Bind
    # declarations to the cash pages, retaining original offsets for coverage.
    pages = getattr(parsed, "cash_page_texts", None) or parsed.source_page_texts or (parsed.extracted_text or "",)
    parts = [p for p in parsed.document_parts or [] if p.get("included_in_statement")] or [{"id": "statement-1"}]
    owners = defaultdict(set)
    for part in parts:
        for page in part.get("pages") or []:
            owners[page].add(part["id"])
    headers = {}
    for part in parts:
        numbers = part.get("pages") or (range(1, len(pages) + 1) if len(parts) == 1 else [])
        texts = [pages[n - 1] for n in numbers if 1 <= n <= len(pages)]
        monthly = (parsed.layout_inference_name in {"bradesco_net_empresa_extrato_mensal_por_periodo_v1", UNATTRIBUTED_GRID}
                   and (parsed.parse_metrics or {}).get("selected_parser") == "layout_specific_native_cash_columns")
        if monthly:
            if len(parts) == 1:
                texts = [monthly_header(parsed.extracted_text)]
            else:
                texts = [monthly_header(text) for text in texts]
        if parsed.layout_inference_name == "monthly_cash_fragment_native_v1":
            # Middle leaves contain no account declaration. Continuations
            # can begin with another party's identifiers before the first date.
            texts = []
        if (parsed.layout_inference_name == "sicredi_visual_signed_cash_v1" and texts and 1 in numbers
                and len(parts) == 1 and not part.get("statement_account")):
            # A browser timestamp before the cooperative header is not a dated posting.
            # Limit the exception to the first line and keep the ordinary movement cutoff.
            first, _, rest = texts[0].strip().partition("\n")
            if (re.fullmatch(r"\d{2}/\d{2}/\d{4},\s*\d{2}:\d{2}(?::\d{2})?", first.strip())
                    and "COOPERATIVA:" in _statement_header(rest)
                    and "DADOS REFERENTES AO PERIODO" in normalize_upper_text(rest)):
                texts = [rest, *texts[1:]]
        facts = _header_facts(texts, parsed.layout_inference_name, scoped=bool(part.get("statement_account")))
        if (parsed.layout_inference_name == "cresol_signed_cash_columns_v1" and len(parts) == 1
                and not part.get("statement_account") and facts.get("bank_branch")):
            # The general header reader can stop at the space before a check
            # digit. Require the complete field before the agency name and
            # agreement with the prefix already bound to this statement.
            branches = {f"{m[1]}-{m[2]}" for text in texts for m in re.finditer(
                r"\bAGENCIA\s*:\s*(\d{3,8})\s+-\s+([\dX])\s+-\s+[A-Z]", _statement_header(text))}
            if len(branches) == 1:
                branch = next(iter(branches))
                if facts["bank_branch"] == branch.partition("-")[0]:
                    facts["bank_branch"] = branch
        if monthly:
            bind_monthly_owner("\n".join(texts), facts)
        if (parsed.layout_inference_name == "btg_pactual_extrato_conta_corrente_resumo_v1"
                and len(parts) == 1 and not part.get("statement_account")
                and (parsed.parse_metrics or {}).get("selected_parser") == "layout_specific_btg_summary"):
            from app.application.parsers.pdf.layout_specific.btg_summary import footer_account

            if pair := footer_account(texts):
                for key, value in zip(("bank_branch", "account_number"), pair, strict=True):
                    if facts.setdefault(key, value) != value:
                        facts.setdefault("conflicts", []).append(key)
        if (parsed.layout_inference_name in {"c6_bank_extrato_mensal_tabela_tipo_descricao_valor_v1",
                                              "c6_explicit_no_activity_v1"}
                and len(parts) == 1 and not part.get("statement_account")):
            from app.application.parsers.pdf.period_signed_tables import labelled_account

            if pair := labelled_account(texts):
                for key, value in zip(("bank_branch", "account_number"), pair, strict=True):
                    if facts.setdefault(key, value) != value:
                        facts.setdefault("conflicts", []).append(key)
        if (parsed.layout_inference_name == "caixa_timestamped_positions_ocr_v1"
                and len(parts) == 1 and not part.get("statement_account") and 1 in numbers):
            from app.application.parsers.pdf.caixa_timestamped_positions import account_pair

            branch, account, compact = account_pair(parsed.source_extraction)
            # A flat "Conta" match may be the agency before the slash.
            if (not branch or facts.get("bank_branch") not in (None, branch)
                    or facts.get("account_number") not in (None, branch, account, compact)):
                facts.setdefault("conflicts", []).append("account_number")
            else:
                facts.update(bank_branch=branch, account_number=account)
        if (parsed.layout_inference_name == "caixa_statement_ptbr" and len(parts) == len(texts) == 1
                and not part.get("statement_account") and (parsed.parse_metrics or {}).get("statement_no_activity")):
            from app.application.parsers.pdf.explicit_inactive import recognize_explicit_inactive

            # In this complete header the group before the dot is the operation.
            # The flattened field alone could look like a single opaque account.
            if recognize_explicit_inactive(texts):
                pair = re.search(r"\bCONTA\s+(\d{4})\s*/\s*\d{4}\.(\d{8,20}-\d)\s+DATA\b",
                                 normalize_upper_text(texts[0]))
                if pair:
                    facts.update(bank_branch=pair[1], account_number=pair[2])
        if (parsed.layout_inference_name == "banco_do_brasil_autoatendimento_cd_ocr_v1"
                and len(parts) == 1 and not part.get("statement_account") and 1 in numbers):
            from app.application.parsers.pdf.bb_cash_ocr import labelled_header

            for key, value in labelled_header(parsed.source_extraction).items():
                if key != "period" and facts.setdefault(key, value) != value:
                    facts.setdefault("conflicts", []).append(key)
        if (parsed.layout_inference_name in {"sicoob_modern_printed_cash_columns_v1", "sicoob_extrato_conta_corrente_moderno_v1"}
                and len(parts) == 1 and not part.get("statement_account")):
            from app.application.parsers.pdf.sicoob_sections import split_account

            if identity := split_account(parsed.source_extraction, numbers):
                # A spaced check digit can leave only a prefix in the flattened
                # header. Require the complete, unique label and the same cell.
                branch = identity.get("bank_branch")
                if branch and facts.get("bank_branch") == branch.partition("-")[0]:
                    written = {
                        re.sub(r"\s+", "", match[1])
                        for text in texts
                        for match in re.finditer(r"\b(?:AGENCIA|AG\.?)\s*:\s*(\d{3,8}(?:\s*-\s*[\dX])?)(?=\s|$)", _statement_header(text))
                    }
                    if written == {branch}:
                        facts["bank_branch"] = branch
                for key, value in identity.items():
                    if facts.setdefault(key, value) != value:
                        facts.setdefault("conflicts", []).append(key)
        if any(len(owners[n]) > 1 for n in numbers):
            # A shared physical page does not establish the owner of a heading.
            facts.pop("currencies", None)
            facts.pop("period", None)
        evidence = getattr(parsed, "block_evidence", ())
        unit = (parsed.parse_metrics or {}).get("posting_currency") if len(parts) == 1 else None
        if len(parts) > 1 and len(evidence) == len(parts):
            unit = evidence[len(headers)].get("posting_currency")
        if unit:
            facts["currencies"] = sorted(set(facts.get("currencies", [])) | {unit})
            facts["currency_source"] = "reader.posting_column"
        headers[part["id"]] = facts
    units = {unit for facts in headers.values() if (unit := declared_unit(facts))}
    if len(units) > 1:
        raise InvalidFileContentError(
            "Este extrato contém movimentações em moedas diferentes. "
            "Para garantir que os valores estejam corretos, envie um extrato separado para cada moeda."
        )
    return headers


def capture_pdf_evidence(data, parsed, selected_ids: dict[int, str], headers):
    parts = [p for p in data.document_parts if p.get("included_in_statement")] or [{"id": "statement-1"}]
    blocks = {}
    offset = 0
    for index, part in enumerate(parts):
        scoped = bool(part.get("statement_account"))
        facts = headers[part["id"]]
        if not scoped and parsed.layout_inference_name == CAIXA_PERSONAL_INACTIVE_LAYOUT:
            # The validated reader already split branch / operation / account.
            # The whole labelled string is not an opaque account number.
            facts.update(bank_branch=data.bank_branch, account_number=data.account_number)
        if not scoped and len(parts) == len(parsed.block_evidence):
            local = parsed.block_evidence[index]
            stop = offset + local["count"]
            facts["row_ids"] = [selected_ids[i] for i in range(offset, stop) if i in selected_ids]
            offset = stop
            facts["validated"] = local["validated"]
            if (local["ledger_date"] and local["ledger_amount"] is not None and part.get("closing_balance") is not None
                    and Decimal(str(local["ledger_amount"])) == Decimal(str(part["closing_balance"]))):
                facts["ledger_date"] = local["ledger_date"]
        elif not scoped and len(parts) == 1:
            metrics = parsed.parse_metrics or {}
            for key in ("opening", "closing"):
                value = getattr(data, key + "_balance")
                if value is None:
                    continue
                if any(metrics.get(f"{prefix}_{key}_balance") == value for prefix in ("printed", "verified", "native_cash")):
                    facts[key + "_observed"] = True
            if metrics.get("statement_validation_failed") or any(
                    "financial_validation_failed" in row.warning_types for row in data.report_transactions):
                facts["rejected"] = True
        # These bounds were parsed by the reader before flattening the table.
        reader = (parsed.parse_metrics or {}) if len(parts) == 1 else {}
        if not scoped and len(parts) == len(parsed.block_evidence):
            reader = parsed.block_evidence[index]
        if reader.get("document_start") and reader.get("document_end"):
            bounds = reader["document_start"], reader["document_end"]
            if facts.setdefault("period", bounds) != bounds:
                facts.setdefault("conflicts", []).append("period")
            else:
                facts["period_source"] = "reader"
        if part.get("period") and part["period"].get("basis") == "document_metadata" and "period" in facts:
            if facts.pop("period") != (part["period"]["start_date"], part["period"]["end_date"]):
                facts.setdefault("conflicts", []).append("period")
        if facts:
            facts["representation"] = "ocr" if parsed.source_extraction or (parsed.parse_metrics or {}).get("textract_used") else "pdf"
            blocks[part["id"]] = facts
    # Old captures were diagnostic only. Never reinterpret a stored analysis
    # (including its canonical default currency) when regenerating artifacts.
    if blocks or any(p.get("period") or p.get("statement_account") or p.get("balance_controls") for p in parts):
        return {"version": 1, "capture_revision": 2, "blocks": blocks}
    return None
