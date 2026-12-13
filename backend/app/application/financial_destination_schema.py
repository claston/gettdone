"""Permit only audited, versioned destination corrections before acceptance."""


def financial_destination_schema(p):
    return (
        f'''CREATE OR REPLACE FUNCTION {p}prepared_destination_command(target_analysis TEXT, target_client TEXT, target_version BIGINT)
            RETURNS BOOLEAN LANGUAGE sql AS $$
            SELECT EXISTS(SELECT 1 FROM {p}movement_operations op
                JOIN {p}canonical_analysis_lifecycle l ON l.analysis_id=op.analysis_id
                WHERE op.analysis_id=target_analysis AND op.version=target_version AND op.channel='central'
                    AND op.operation_id=current_setting('ofx.destination_operation',true)
                    AND op.metadata_change->>'command'='destination'
                    AND op.metadata_change->'after'->>'client_id'=target_client
                    AND l.intent='explicit' AND l.state IN ('prepared','candidate'))
            $$''',
        f'''CREATE OR REPLACE FUNCTION {p}protect_canonical_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.analysis_id IS DISTINCT FROM OLD.analysis_id OR NEW.job_id IS DISTINCT FROM OLD.job_id
                OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
                OR NEW.currency IS DISTINCT FROM OLD.currency
                OR (NEW.client_id IS DISTINCT FROM OLD.client_id AND NOT (
                    NEW.version=OLD.version+1 AND {p}prepared_destination_command(NEW.analysis_id,NEW.client_id,NEW.version))) THEN
                RAISE EXCEPTION 'Canonical scope cannot change';
            END IF;
            -- Preserve the existing paid-document policy, including authorized
            -- subscription renewals. Destination changes grant no extra lifetime.
            IF NEW.expires_at > OLD.expires_at AND NOT EXISTS (
                SELECT 1 FROM {p}conversion_jobs j JOIN {p}pro_document_retention_accounts r
                    ON r.owner_id=j.identity->>'identity_id'
                WHERE j.job_id=NEW.job_id AND j.product='pro' AND j.status<>'expired'
                    AND OLD.expires_at>clock_timestamp() AND NEW.expires_at<=j.expires_at AND NEW.expires_at<=r.delete_after) THEN
                RAISE EXCEPTION 'Canonical retention cannot exceed paid document lifetime';
            END IF;
            IF NEW.expires_at IS DISTINCT FROM OLD.expires_at THEN
                NEW.metadata := jsonb_set(NEW.metadata,'{{expires_at}}',
                    to_jsonb(to_char(NEW.expires_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US')||'+00:00'));
            END IF;
            RETURN NEW;
        END $$''',
        f'''CREATE OR REPLACE FUNCTION {p}protect_canonical_context() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE canonical RECORD;
        BEGIN
            IF TG_OP<>'DELETE' AND EXISTS (SELECT 1 FROM {p}canonical_analyses a
                WHERE a.job_id=NEW.job_id AND a.organization_id=NEW.organization_id AND a.client_id=NEW.client_id
                    AND {p}prepared_destination_command(a.analysis_id,NEW.client_id,a.version)
                    AND EXISTS(SELECT 1 FROM {p}movement_operations op WHERE op.analysis_id=a.analysis_id
                        AND op.operation_id=current_setting('ofx.destination_operation',true)
                        AND (op.metadata_change->>'context_version')::bigint=NEW.version)
                    AND (NEW.account_id IS NULL OR NOT EXISTS(SELECT 1 FROM {p}bank_movements m
                        WHERE m.analysis_id=a.analysis_id AND NOT m.is_deleted AND m.account_id IS DISTINCT FROM NEW.account_id)))
                THEN RETURN NEW; END IF;
            IF TG_OP='INSERT' THEN
                SELECT a.organization_id,a.client_id INTO canonical FROM {p}canonical_analyses a
                    LEFT JOIN {p}conversion_jobs j ON j.result_analysis_id=a.analysis_id
                    WHERE a.job_id=NEW.job_id OR (j.job_id=NEW.job_id AND j.result_payload->>'authority'='postgres_v1') LIMIT 1;
                IF FOUND AND NOT EXISTS (SELECT 1 FROM {p}pro_conversion_contexts
                    WHERE organization_id=NEW.organization_id AND job_id=NEW.job_id)
                    AND (canonical.organization_id IS DISTINCT FROM NEW.organization_id
                        OR canonical.client_id IS DISTINCT FROM NEW.client_id OR NEW.account_id IS NOT NULL) THEN
                    RAISE EXCEPTION 'Canonical scope reassignment requires a versioned command' USING ERRCODE='40001';
                END IF;
                RETURN NEW;
            END IF;
            IF EXISTS (SELECT 1 FROM {p}canonical_analyses a
                LEFT JOIN {p}conversion_jobs j ON j.result_analysis_id=a.analysis_id
                WHERE a.job_id=OLD.job_id OR (j.job_id=OLD.job_id AND j.result_payload->>'authority'='postgres_v1'))
                AND (TG_OP='DELETE' OR NEW.client_id IS DISTINCT FROM OLD.client_id OR NEW.account_id IS DISTINCT FROM OLD.account_id) THEN
                RAISE EXCEPTION 'Canonical scope reassignment requires a versioned command' USING ERRCODE='40001';
            END IF;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $$''',
    )
