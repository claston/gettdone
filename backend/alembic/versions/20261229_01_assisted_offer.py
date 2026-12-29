"""Private, closed-term orders. Older readers see neither a public offer nor a rolling plan."""
import os
import re

from alembic import op

revision = "20261229_01"
down_revision = "20261213_02"
branch_labels = None
depends_on = None


def upgrade():
    schema = os.getenv("DATABASE_SCHEMA", "public").strip() or "public"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("Invalid database schema")
    db = f'"{schema}".'
    op.execute(f"""INSERT INTO {db}plan_versions
        (id,code,name,version,currency,price_cents,billing_period,quota_mode,quota_limit,
         quota_window_days,max_upload_size_bytes,max_pages_per_file,max_pages_per_file_ocr,
         batch_conversion_enabled,batch_max_files,is_public,is_active,created_at)
        VALUES ('plan_individual_prepaid_v1','individual_prepaid','Individual pré-pago',1,
                'BRL',1990,'prepaid','pages',1200,30,10485760,100,6,false,1,false,false,now()::text)
        ON CONFLICT (id) DO NOTHING""")
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_orders (
        id text PRIMARY KEY, user_id text NOT NULL REFERENCES {db}users(id),
        plan_version_id text NOT NULL REFERENCES {db}plan_versions(id),
        price_cents integer NOT NULL CHECK (price_cents > 0), currency text NOT NULL,
        pages integer NOT NULL CHECK (pages > 0), duration_hours integer NOT NULL CHECK (duration_hours > 0),
        receiver_digest text NOT NULL, email_digest text NOT NULL,
        accepted_at timestamptz NOT NULL, reserved_until timestamptz NOT NULL,
        cancelled_at timestamptz, released_at timestamptz, state text NOT NULL
            CHECK (state IN ('reserved','paid','active','expired','released','review','reversed','refunded')),
        subscription_id text UNIQUE REFERENCES {db}user_plan_subscriptions(id),
        activated_at timestamptz, ends_at timestamptz,
        CHECK (reserved_until > accepted_at),
        CHECK ((subscription_id IS NULL) = (activated_at IS NULL)),
        CHECK ((subscription_id IS NULL) = (ends_at IS NULL)),
        CHECK (state NOT IN ('active','expired') OR subscription_id IS NOT NULL),
        CHECK (activated_at < ends_at)
    )""")
    op.execute(f"""CREATE UNIQUE INDEX IF NOT EXISTS assisted_one_open_per_user
        ON {db}assisted_orders(user_id) WHERE state IN ('reserved','paid','active')""")
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_payments (
        order_id text PRIMARY KEY REFERENCES {db}assisted_orders(id),
        credit_digest text NOT NULL UNIQUE, settled_at timestamptz NOT NULL,
        confirmed_at timestamptz NOT NULL, refund_digest text UNIQUE, refunded_at timestamptz,
        CHECK (settled_at <= confirmed_at),
        CHECK ((refund_digest IS NULL) = (refunded_at IS NULL))
    )""")
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_events (
        actor_id text NOT NULL REFERENCES {db}users(id), operation_id text NOT NULL,
        actor_kind text NOT NULL CHECK (actor_kind IN ('holder','admin','system')),
        order_id text NOT NULL REFERENCES {db}assisted_orders(id), action text NOT NULL,
        occurred_at timestamptz NOT NULL, request_digest text NOT NULL, reason text,
        receipt jsonb NOT NULL, PRIMARY KEY (actor_id,operation_id)
    )""")
    op.execute(f"""CREATE TABLE IF NOT EXISTS {db}assisted_debits (
        subscription_id text NOT NULL REFERENCES {db}assisted_orders(subscription_id),
        operation_id text NOT NULL, pages integer NOT NULL CHECK (pages > 0),
        occurred_at timestamptz NOT NULL, PRIMARY KEY(subscription_id,operation_id)
    )""")
    # Take the short metadata lock last. No default, backfill or scan of existing jobs.
    op.execute(f"ALTER TABLE {db}conversion_jobs ADD COLUMN IF NOT EXISTS prepaid_subscription_id text")


def downgrade():
    # Keep orders, evidence and outstanding access. Re-upgrade reuses the same rows.
    pass
