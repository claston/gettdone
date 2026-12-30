"""Durable authorization, costs and delivery for single prepaid conversions."""
import os
import re

from alembic import op

revision = "20261229_02"
down_revision = "20261229_01"
branch_labels = None
depends_on = None


def upgrade():
    schema = os.getenv("DATABASE_SCHEMA", "public").strip() or "public"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("Invalid database schema")
    db = f'"{schema}".'
    # No seed. Provisioning requires explicit, independently reviewed cost bounds.
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_budget (
        singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
        holder_limit bigint NOT NULL CHECK (holder_limit>0),
        total_limit bigint NOT NULL CHECK (total_limit>0),
        attempt_cost bigint NOT NULL CHECK (attempt_cost>0),
        page_cost bigint NOT NULL CHECK (page_cost>0),
        ocr_cost bigint NOT NULL CHECK (ocr_cost>0),
        loss_limit bigint NOT NULL CHECK (loss_limit>0),
        projected_loss bigint NOT NULL CHECK (projected_loss>=0),
        stop_operations boolean NOT NULL DEFAULT true,
        stop_sales boolean NOT NULL DEFAULT true
    )""")
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_provisions (
        order_id text PRIMARY KEY REFERENCES {db}assisted_orders(id),
        amount bigint NOT NULL CHECK (amount>0)
    )""")
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_attempts (
        job_id text PRIMARY KEY, subscription_id text NOT NULL REFERENCES {db}assisted_orders(subscription_id),
        user_id text NOT NULL REFERENCES {db}users(id), request_key text NOT NULL, digest text NOT NULL,
        state text NOT NULL CHECK (state IN ('preparing','reserved','running','processed','debited',
                                            'delivered','released','compensated')),
        pages integer NOT NULL CHECK (pages>=0),
        processed integer CHECK (processed>0),
        analysis_id text UNIQUE, started_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
        debited_at timestamptz, delivered_at timestamptz, compensated_at timestamptz, result_until timestamptz,
        predicted bigint NOT NULL CHECK (predicted>0),
        ocr_calls integer NOT NULL DEFAULT 0 CHECK (ocr_calls>=0),
        ocr_pages integer NOT NULL DEFAULT 0 CHECK (ocr_pages>=0),
        actual bigint CHECK (actual>=0), settled_at timestamptz, settled_by text REFERENCES {db}users(id),
        interrupted_by text REFERENCES {db}users(id),
        UNIQUE (user_id, request_key),
        CHECK ((actual IS NULL) = (settled_at IS NULL)),
        CHECK ((actual IS NULL) = (settled_by IS NULL)),
        CHECK (state<>'delivered' OR delivered_at IS NOT NULL),
        CHECK (delivered_at IS NULL OR state IN ('delivered','compensated')),
        CHECK ((compensated_at IS NOT NULL) = (state='compensated')),
        CHECK ((debited_at IS NOT NULL) = (state IN ('debited','delivered','compensated'))),
        CHECK (debited_at IS NULL OR (analysis_id IS NOT NULL AND processed IS NOT NULL AND processed=pages))
    )""")
    op.execute(f"""CREATE UNIQUE INDEX IF NOT EXISTS assisted_one_attempt ON {db}assisted_attempts(user_id)
        WHERE state NOT IN ('released','compensated','delivered')""")
    op.execute(f"""CREATE INDEX IF NOT EXISTS assisted_attempt_period ON {db}assisted_attempts(subscription_id)""")
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_attempt_events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        job_id text NOT NULL REFERENCES {db}assisted_attempts(job_id),
        state text NOT NULL, occurred_at timestamptz NOT NULL,
        pages integer NOT NULL, cost bigint NOT NULL, actor_id text REFERENCES {db}users(id), call_id text UNIQUE
    )""")


def downgrade():
    # Preserve in-flight reservations, receipts and expenses across binary rollback.
    # Re-upgrade is idempotent. Never roll back readers while the pilot has obligations.
    pass
