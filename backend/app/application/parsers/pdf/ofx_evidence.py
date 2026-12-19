"""Additional source facts lost by the document-wide PDF summary.

Keep reader scopes and balance controls in their existing locations. Never
change a parser decision or feed evidence back to the artifact writer.
"""
import re
from collections import defaultdict
from decimal import Decimal

from app.application.bank_catalog import resolve_bank_code_from_name
from app.application.bank_identity import resolve_statement_issuer
from app.application.errors import PdfFinancialValidationError
from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.layout_specific.wise import WISE_CURRENCIES, extract_wise_metadata
from app.application.parsers.pdf.statement_blocks import document_period
from app.application.pdf_document_segmentation import _statement_header, _statement_identity

# Only labelled identifiers before the first posting. In particular, retain
# the exact case and punctuation of an opaque identifier, even when the
# numeric compatibility extractor would accept just a prefix.
_ACCOUNT = re.compile(
    r"(?im)^[ \t]*(?:n[úu]mero da )?conta(?: corrente| poupan[çc]a)?(?:[ \t]*:)?[ \t]*(?:\r?\n[ \t]*)?"
    r"(?=[\w.*•/-]*[0-9])([\w.*•/-]+)[ \t]*$"
)


def _header_facts(texts, layout, *, scoped):
    headers = [_statement_header(text) for text in texts]
    currencies = {code for header in headers for code in re.findall(
        r"\bMOEDA(?: DE CONTABILIZACAO)?(?:\s*:\s*|\s+)([A-Z]{3})\b", header)}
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
        if identity := _statement_identity(text):
            branch, number, _ = identity.split("|")
            if branch:
                candidates["bank_branch"].add(branch)
            if not literal:
                candidates["account_number"].add(number)
        elif match := re.search(r"\bAGENCIA\s*:?\s*(\d{3,8}(?:-\d)?)(?=\s|$)", header):
            candidates["bank_branch"].add(match[1])
        issuer = resolve_statement_issuer(text)
        if issuer and issuer.bank_name and (code := resolve_bank_code_from_name(issuer.bank_name)):
            candidates["bank_code"].add(code)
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
            if wise.start and wise.end:
                candidates["period"].add((wise.start.isoformat(), wise.end.isoformat()))
                if wise.period_zones:
                    facts["zones"] = [zone[1:-1] for zone in wise.period_zones]
    for key, values in candidates.items():
        if len(values) == 1:
            facts[key] = next(iter(values))
        else:
            facts.setdefault("conflicts", []).append(key)
    return facts


def capture_pdf_evidence(data, parsed, kept_indices):
    pages = parsed.source_page_texts or (parsed.extracted_text or "",)
    parts = [p for p in data.document_parts if p.get("included_in_statement")] or [{"id": "statement-1"}]
    blocks = {}
    offset = 0
    rows = dict(zip(kept_indices, data.report_transactions, strict=True))
    for index, part in enumerate(parts):
        scoped = bool(part.get("statement_account"))
        numbers = part.get("pages") or (range(1, len(pages) + 1) if len(parts) == 1 else [])
        texts = [pages[n - 1] for n in numbers if 1 <= n <= len(pages)]
        facts = _header_facts(texts, parsed.layout_inference_name, scoped=scoped)
        if not scoped and len(parts) == len(parsed.block_evidence):
            local = parsed.block_evidence[index]
            stop = offset + local["count"]
            facts["row_ids"] = [rows[i].transaction_id for i in range(offset, stop) if i in rows]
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
        if part.get("period") and part["period"].get("basis") == "document_metadata" and "period" in facts:
            if facts.pop("period") != (part["period"]["start_date"], part["period"]["end_date"]):
                facts.setdefault("conflicts", []).append("period")
        if facts:
            facts["representation"] = "ocr" if (parsed.parse_metrics or {}).get("textract_used") else "pdf"
            blocks[part["id"]] = facts
    return {"version": 1, "blocks": blocks} if blocks else None
