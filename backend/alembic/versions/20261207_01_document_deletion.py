"""Fence user-deleted documents with the existing retention deadline."""
import os
import re

from sqlalchemy import text

from alembic import op

revision = "20261207_01"
down_revision = "20261201_01"
branch_labels = None
depends_on = None


def prefix():
    schema = os.getenv("DATABASE_SCHEMA", "public").strip() or "public"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("Invalid database schema")
    return f'"{schema}".'


def upgrade():
    p = prefix()
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(f"ALTER TABLE {p}conversion_jobs ADD COLUMN IF NOT EXISTS document_deleted_at TIMESTAMPTZ")
    op.execute(f"""CREATE OR REPLACE FUNCTION {p}fence_deleted_document() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='DELETE' THEN
                -- Keep the cleanup reference and idempotency tombstone for a user deletion.
                IF OLD.document_deleted_at IS NOT NULL THEN RETURN NULL; END IF;
                RETURN OLD;
            END IF;
            NEW.document_deleted_at := COALESCE(OLD.document_deleted_at, NEW.document_deleted_at);
            IF NEW.document_deleted_at IS NULL THEN RETURN NEW; END IF;
            -- This trigger runs after document_retention_job, including on renewal.
            NEW.expires_at := LEAST(NEW.expires_at, NEW.document_deleted_at);
            NEW.status := 'expired';
            NEW.result_payload := NULL;
            NEW.failure_code := NULL;
            NEW.failure_message := NULL;
            NEW.document := OLD.document;
            IF NEW.pro_document_purged_at IS NULL THEN
                NEW.result_analysis_id := OLD.result_analysis_id;
                NEW.retained_analysis_ids := OLD.retained_analysis_ids;
            END IF;
            RETURN NEW;
        END $$""")
    op.execute(f"DROP TRIGGER IF EXISTS zz_fence_deleted_document ON {p}conversion_jobs")
    op.execute(f"""CREATE TRIGGER zz_fence_deleted_document
        BEFORE UPDATE OR DELETE ON {p}conversion_jobs
        FOR EACH ROW EXECUTE FUNCTION {p}fence_deleted_document()""")


def downgrade():
    p = prefix()
    if op.get_bind().execute(text(f"""SELECT EXISTS (
        SELECT 1 FROM {p}conversion_jobs WHERE document_deleted_at IS NOT NULL
    )""")).scalar():
        # A code rollback must not reopen documents or lose pending cleanup.
        return
    op.execute(f"DROP TRIGGER IF EXISTS zz_fence_deleted_document ON {p}conversion_jobs")
    op.execute(f"DROP FUNCTION IF EXISTS {p}fence_deleted_document()")
    op.execute(f"ALTER TABLE {p}conversion_jobs DROP COLUMN IF EXISTS document_deleted_at")
