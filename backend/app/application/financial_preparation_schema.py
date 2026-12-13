"""Additive lifecycle contract; activation is a separate, persisted capability gate."""
import re

from app.application.financial_destination_schema import financial_destination_schema


def financial_preparation_schema(schema):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("Invalid schema")
    p = f'"{schema}".'
    return (
        f"""CREATE TABLE IF NOT EXISTS {p}financial_preparation_capabilities (
            organization_id TEXT PRIMARY KEY REFERENCES {p}pro_organizations(id),
            capability TEXT NOT NULL CHECK (capability='explicit_v1'),
            enabled BOOLEAN NOT NULL DEFAULT FALSE,
            activated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp())""",
        f"""ALTER TABLE {p}conversion_jobs ADD COLUMN IF NOT EXISTS financial_intent TEXT
            NOT NULL DEFAULT 'legacy' CHECK (financial_intent IN ('legacy','explicit'))""",
        f"""CREATE TABLE IF NOT EXISTS {p}canonical_analysis_lifecycle (
            analysis_id TEXT PRIMARY KEY REFERENCES {p}canonical_analyses(analysis_id) ON DELETE CASCADE,
            organization_id TEXT NOT NULL REFERENCES {p}pro_organizations(id),
            intent TEXT NOT NULL CHECK (intent IN ('legacy','explicit')),
            state TEXT NOT NULL CHECK (state IN ('prepared','candidate','accepted','legacy_accepted')),
            version BIGINT NOT NULL DEFAULT 1 CHECK (version>0),
            predecessor_analysis_id TEXT,
            accepted_version BIGINT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(organization_id,analysis_id))""",
        # A durable inventory, never a fabricated human approval or timestamp cutoff.
        f"""INSERT INTO {p}canonical_analysis_lifecycle(analysis_id,organization_id,intent,state)
            SELECT analysis_id,organization_id,'legacy','legacy_accepted' FROM {p}canonical_analyses
            ON CONFLICT DO NOTHING""",
        f"""CREATE TABLE IF NOT EXISTS {p}financial_acceptance_previews (
            token TEXT PRIMARY KEY, organization_id TEXT NOT NULL REFERENCES {p}pro_organizations(id),
            actor_id TEXT NOT NULL, request_hash TEXT NOT NULL, payload JSONB NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp())""",
        f"""CREATE TABLE IF NOT EXISTS {p}financial_acceptance_operations (
            organization_id TEXT NOT NULL REFERENCES {p}pro_organizations(id), operation_id TEXT NOT NULL,
            actor_id TEXT NOT NULL, request_hash TEXT NOT NULL, response JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(organization_id,operation_id))""",
        f"""CREATE TABLE IF NOT EXISTS {p}financial_acceptance_members (
            organization_id TEXT NOT NULL, analysis_id TEXT NOT NULL, movement_id UUID NOT NULL,
            operation_id TEXT NOT NULL, accepted_version BIGINT NOT NULL, movement_version BIGINT NOT NULL,
            PRIMARY KEY(organization_id,movement_id),
            FOREIGN KEY(organization_id,analysis_id,movement_id)
                REFERENCES {p}bank_movements(organization_id,analysis_id,id) ON DELETE CASCADE,
            FOREIGN KEY(organization_id,operation_id)
                REFERENCES {p}financial_acceptance_operations(organization_id,operation_id))""",
        f"CREATE INDEX IF NOT EXISTS ix_acceptance_preview_expiry ON {p}financial_acceptance_previews(expires_at)",
        *financial_destination_schema(p),
        f"""CREATE OR REPLACE FUNCTION {p}assign_financial_intent() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='UPDATE' THEN
                IF NEW.financial_intent IS DISTINCT FROM OLD.financial_intent THEN
                    RAISE EXCEPTION 'Financial intent is immutable';
                END IF;
                IF NEW.financial_intent='explicit' AND EXISTS (
                    SELECT 1 FROM {p}canonical_analyses a WHERE a.analysis_id=NEW.result_analysis_id
                        AND a.job_id<>NEW.job_id) THEN
                    RAISE EXCEPTION 'Explicit import cannot reuse another financial source';
                END IF;
                RETURN NEW;
            END IF;
            IF NEW.financial_intent='explicit' AND NOT (NEW.product='pro' AND NEW.identity->>'identity_type'='user' AND EXISTS (
                SELECT 1 FROM {p}financial_preparation_capabilities c JOIN {p}pro_organizations o
                ON o.id=c.organization_id WHERE o.owner_user_id=NEW.identity->>'identity_id' AND c.enabled)) THEN
                RAISE EXCEPTION 'Financial import capability is not enabled';
            END IF;
            RETURN NEW;
        END $$""",
        f"DROP TRIGGER IF EXISTS financial_intent_job ON {p}conversion_jobs",
        f"""CREATE TRIGGER financial_intent_job BEFORE INSERT OR UPDATE OF financial_intent,result_analysis_id ON {p}conversion_jobs
            FOR EACH ROW EXECUTE FUNCTION {p}assign_financial_intent()""",
        f"""CREATE OR REPLACE FUNCTION {p}initialize_analysis_lifecycle() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE intent_value TEXT; predecessor TEXT;
        BEGIN
            SELECT financial_intent INTO intent_value FROM {p}conversion_jobs WHERE job_id=NEW.job_id;
            INSERT INTO {p}canonical_analysis_lifecycle(analysis_id,organization_id,intent,state)
            VALUES(NEW.analysis_id,NEW.organization_id,intent_value,
                CASE WHEN intent_value='explicit' THEN 'prepared' ELSE 'legacy_accepted' END);
            IF intent_value='explicit' THEN
                SELECT a.analysis_id INTO predecessor FROM {p}canonical_analyses a
                JOIN {p}canonical_analysis_lifecycle l ON l.analysis_id=a.analysis_id
                JOIN {p}conversion_jobs j ON j.job_id=a.job_id
                JOIN {p}conversion_jobs current_job ON current_job.job_id=NEW.job_id
                WHERE a.organization_id=NEW.organization_id AND a.client_id IS NOT DISTINCT FROM NEW.client_id
                    AND a.analysis_id<>NEW.analysis_id AND l.state IN ('accepted','legacy_accepted')
                    AND j.document->>'sha256_hex'=current_job.document->>'sha256_hex'
                ORDER BY a.created_at,a.analysis_id LIMIT 1;
                IF predecessor IS NOT NULL THEN UPDATE {p}canonical_analysis_lifecycle
                    SET state='candidate',predecessor_analysis_id=predecessor WHERE analysis_id=NEW.analysis_id; END IF;
            END IF;
            RETURN NEW;
        END $$""",
        f"DROP TRIGGER IF EXISTS initialize_analysis_lifecycle ON {p}canonical_analyses",
        f"""CREATE TRIGGER initialize_analysis_lifecycle AFTER INSERT ON {p}canonical_analyses
            FOR EACH ROW EXECUTE FUNCTION {p}initialize_analysis_lifecycle()""",
        f"""CREATE OR REPLACE FUNCTION {p}guard_prepared_visibility() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (EXISTS (SELECT 1 FROM {p}conversion_jobs j WHERE j.job_id=NEW.job_id AND j.financial_intent='explicit')
                OR EXISTS (SELECT 1 FROM {p}canonical_analysis_lifecycle l
                    WHERE l.analysis_id=NEW.analysis_id AND l.intent='explicit'))
                AND NOT EXISTS (SELECT 1 FROM {p}canonical_analysis_lifecycle l
                    WHERE l.analysis_id=NEW.analysis_id AND l.state IN ('accepted','legacy_accepted')) THEN
                NEW.read_enabled := FALSE; NEW.edit_enabled := FALSE; NEW.ui_enabled := FALSE;
            END IF;
            RETURN NEW;
        END $$""",
        f"DROP TRIGGER IF EXISTS prepared_visibility ON {p}canonical_analyses",
        f"""CREATE TRIGGER prepared_visibility BEFORE INSERT OR UPDATE ON {p}canonical_analyses
            FOR EACH ROW EXECUTE FUNCTION {p}guard_prepared_visibility()""",
        f"""CREATE OR REPLACE FUNCTION {p}protect_financial_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='DELETE' AND EXISTS (SELECT 1 FROM {p}pro_document_retention_accounts r
                JOIN {p}pro_organizations o ON o.owner_user_id=r.owner_id WHERE o.id=OLD.organization_id
                AND r.delete_after<=clock_timestamp()) THEN RETURN OLD; END IF;
            RAISE EXCEPTION 'Financial receipts are immutable during retention';
        END $$""",
        f"DROP TRIGGER IF EXISTS immutable_financial_receipt ON {p}financial_acceptance_operations",
        f"""CREATE TRIGGER immutable_financial_receipt BEFORE UPDATE OR DELETE ON {p}financial_acceptance_operations
            FOR EACH ROW EXECUTE FUNCTION {p}protect_financial_receipt()""",
        f"""CREATE OR REPLACE FUNCTION {p}protect_retained_financial_source() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM {p}canonical_analysis_lifecycle l JOIN {p}canonical_analyses a
                ON a.analysis_id=l.analysis_id JOIN {p}pro_organizations o ON o.id=a.organization_id
                JOIN {p}pro_document_retention_accounts r ON r.owner_id=o.owner_user_id
                WHERE a.job_id=OLD.job_id AND l.state='accepted' AND r.delete_after>clock_timestamp()) THEN
                RAISE EXCEPTION 'Accepted financial source is retained';
            END IF;
            RETURN OLD;
        END $$""",
        f"DROP TRIGGER IF EXISTS retain_financial_source ON {p}conversion_jobs",
        f"""CREATE TRIGGER retain_financial_source BEFORE DELETE ON {p}conversion_jobs
            FOR EACH ROW EXECUTE FUNCTION {p}protect_retained_financial_source()""",
    )
