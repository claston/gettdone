"""Only explicit document acceptance contributes to the financial workspace."""


def accepted_source_sql(prefix, analysis="a"):
    """SQL identifiers are supplied by repository code, never by request values."""
    return f"""EXISTS (SELECT 1 FROM {prefix}canonical_analysis_lifecycle financial_source
        WHERE financial_source.analysis_id={analysis}.analysis_id
            AND financial_source.organization_id={analysis}.organization_id
            AND financial_source.intent='explicit' AND financial_source.state='accepted')"""
