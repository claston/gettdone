"""Add explicit preparation and financial acceptance contracts, disabled by default."""
import importlib.util
import os
from pathlib import Path

from sqlalchemy import text

from alembic import op
from app.application.document_retention_schema import document_retention_schema
from app.application.financial_preparation_schema import financial_preparation_schema

revision = "20261201_01"
down_revision = "20261128_01"
branch_labels = None
depends_on = None


def upgrade():
    for statement in financial_preparation_schema(os.getenv("DATABASE_SCHEMA", "public")):
        op.execute(statement)


def downgrade():
    schema = os.getenv("DATABASE_SCHEMA", "public").strip() or "public"
    financial_preparation_schema(schema)  # Validate identifier before composing SQL.
    p = f'"{schema}".'
    # Once used, retain the additive contract on code rollback. Before activation,
    # permit the repository's existing empty-schema downgrade/re-upgrade workflow.
    used = op.get_bind().execute(text(f'''SELECT EXISTS(SELECT 1 FROM {p}financial_preparation_capabilities)
        OR EXISTS(SELECT 1 FROM {p}conversion_jobs WHERE financial_intent='explicit')
        OR EXISTS(SELECT 1 FROM {p}canonical_analysis_lifecycle WHERE intent='explicit')
        OR EXISTS(SELECT 1 FROM {p}financial_acceptance_operations)''')).scalar()
    if used:
        return
    # Restore the original guards before dropping their optional dependencies.
    spec = importlib.util.spec_from_file_location(
        "canonical_alias_guards", Path(__file__).with_name("20261103_01_canonical_source_aliases.py"))
    aliases = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(aliases)
    aliases.upgrade()
    for statement in document_retention_schema(schema):
        if "CREATE OR REPLACE FUNCTION" in statement and "protect_canonical_scope()" in statement:
            op.execute(statement)
    op.execute(f"DROP FUNCTION {p}prepared_destination_command(TEXT,TEXT,BIGINT)")
    for trigger, table in (("financial_intent_job", "conversion_jobs"),
                           ("initialize_analysis_lifecycle", "canonical_analyses"),
                           ("prepared_visibility", "canonical_analyses"),
                           ("retain_financial_source", "conversion_jobs")):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {p}{table}")
    for table in ("financial_acceptance_members", "financial_acceptance_operations", "financial_acceptance_previews",
                  "canonical_analysis_lifecycle", "financial_preparation_capabilities"):
        op.execute(f"DROP TABLE {p}{table}")
    for function in ("assign_financial_intent", "initialize_analysis_lifecycle", "guard_prepared_visibility",
                     "protect_financial_receipt", "protect_retained_financial_source"):
        op.execute(f"DROP FUNCTION {p}{function}()")
    op.execute(f"ALTER TABLE {p}conversion_jobs DROP COLUMN financial_intent")
