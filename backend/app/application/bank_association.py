"""Account binding for ordinary PDF statements. Scoped readers own their blocks."""
import re
from unicodedata import normalize

from app.application.errors import InvalidFileContentError

DESTINATION_FIELDS = ("bank_code", "bank_branch", "account_number")
IDENTITY_FIELDS = (*DESTINATION_FIELDS, "account_type")


def identifier(value):
    """Join only a numeric check digit. Keep opaque values, case and leading zeros."""
    text = normalize("NFC", str(value or "").strip())
    return re.sub(r"^([0-9]+)[.-]([0-9])$", r"\1\2", text)


def common_identity(evidence):
    """A continuation can lack a header. Never combine disjoint partial identities."""
    if not evidence or evidence.get("version") != 1:
        return {}, set()
    blocks = list(evidence.get("blocks", {}).values())
    conflicts = {key for block in blocks for key in block.get("conflicts", ()) if key in IDENTITY_FIELDS}
    common = {}
    for key in IDENTITY_FIELDS:
        values = [block[key] for block in blocks if block.get(key)]
        if len({identifier(value) for value in values}) > 1:
            conflicts.add(key)
        elif values and key not in conflicts:
            common[key] = values[0]
    if common and not any(common.keys() <= block.keys() for block in blocks):
        conflicts.update(common)
        common.clear()
    return common, conflicts


def bind_pdf_identity(data):
    if any(p.get("statement_account") for p in data.document_parts) or data.ofx_account_type == "credit_card":
        return
    common, conflicts = common_identity(data.ofx_evidence)
    for key in DESTINATION_FIELDS:
        if key in conflicts:
            setattr(data, key, None)
        elif key in common:
            setattr(data, key, common[key])


def check_destination(content, requested):
    """Check the prospective version before edits, receipts or artifacts are written."""
    if content.get("file_type") != "pdf" or content.get("financial_document"):
        return
    if any(p.get("statement_account") for p in content.get("document_parts") or []):
        return
    common, conflicts = common_identity(content.get("ofx_evidence"))
    # An ambiguous issuer keeps the historical unidentified export. It does
    # not justify rebinding the controls to either candidate in a new edit.
    issuer = (content.get("pdf_processing_metrics") or {}).get("statement_issuer_source")
    if str(issuer).startswith("conflicting_"):
        conflicts.add("bank_code")
    for key in DESTINATION_FIELDS:
        saved = content.get("convert_" + key)
        proposed = requested.get(key) or saved
        if not proposed:
            continue
        original = common.get(key) or content.get(key) or saved
        if conflicts or original and identifier(original) != identifier(proposed):
            raise InvalidFileContentError(
                "A identificação informada diverge da conta do extrato. "
                "Confira o banco, a agência e a conta e mantenha os dados de origem."
            )
