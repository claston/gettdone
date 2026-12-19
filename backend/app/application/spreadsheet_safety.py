"""Render imported text as text; preserve numeric financial values."""


def safe_csv_value(value):
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


def force_text_cells(sheet):
    for row in sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"


def workbook_text_supported(rows):
    """Prevent openpyxl from truncating long strings or writing forbidden XML controls."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    for row in rows:
        if row.is_deleted:
            continue
        scope = row.statement_account or {}
        for value in (row.description, row.document_number, *(scope.get("ofx_source") or {}).values()):
            if isinstance(value, str) and (len(value) > 32767 or ILLEGAL_CHARACTERS_RE.search(value)
                                           or "\ufffe" in value or "\uffff" in value):
                return False
    return True
