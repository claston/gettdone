"""Additive research table; no modification of financial or affiliate history."""

import re


def acquisition_survey_schema(schema=None):
    if schema is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("Invalid database schema")
    table = f'"{schema}".acquisition_survey' if schema else "acquisition_survey"
    return (
        f"""CREATE TABLE IF NOT EXISTS {table} (
            survey_id TEXT NOT NULL,
            identity_type TEXT NOT NULL CHECK(identity_type IN ('registered', 'anonymous')),
            identity_id TEXT NOT NULL,
            exposed_at TEXT NOT NULL,
            dismissed_at TEXT,
            role TEXT, task TEXT, frequency TEXT, alternative TEXT, source TEXT,
            PRIMARY KEY(survey_id, identity_type, identity_id)
        )""",
        f"CREATE INDEX IF NOT EXISTS idx_acquisition_survey_cohort ON {table}(survey_id, exposed_at, identity_type)",
    )
