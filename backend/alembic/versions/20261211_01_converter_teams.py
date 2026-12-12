"""Membership and attributed usage for shared converter subscriptions."""
from alembic import op

revision = "20261211_01"
down_revision = "20261128_01"
branch_labels = None
depends_on = None


def upgrade():
    # Alembic sets search_path to the selected application schema.
    op.execute("ALTER TABLE plan_versions ADD COLUMN team_seats INTEGER NOT NULL DEFAULT 1 CHECK (team_seats >= 1)")
    op.execute("""CREATE TABLE converter_team_seats (
        id TEXT PRIMARY KEY,
        subscription_id TEXT NOT NULL REFERENCES user_plan_subscriptions(id),
        email TEXT NOT NULL, user_id TEXT REFERENCES users(id), code_digest TEXT,
        expires_at TIMESTAMPTZ NOT NULL, page_cap INTEGER CHECK (page_cap >= 0),
        UNIQUE (subscription_id, email), UNIQUE (subscription_id, user_id)
    )""")
    op.execute("CREATE INDEX converter_team_seats_user ON converter_team_seats(user_id)")
    op.execute("CREATE INDEX converter_team_invitations_email ON converter_team_seats(email) WHERE user_id IS NULL")
    op.execute("""CREATE TABLE converter_team_usage (
        subscription_id TEXT NOT NULL REFERENCES user_plan_subscriptions(id),
        operation_id TEXT NOT NULL, actor_id TEXT NOT NULL REFERENCES users(id),
        pages INTEGER NOT NULL CHECK (pages > 0), occurred_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (subscription_id, operation_id)
    )""")
    op.execute("CREATE INDEX converter_team_usage_cycle ON converter_team_usage(subscription_id, occurred_at)")


def downgrade():
    # A deep rollback must not silently discard a pilot's activity or memberships.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM converter_team_seats) OR EXISTS (SELECT 1 FROM converter_team_usage)
           OR EXISTS (SELECT 1 FROM plan_versions WHERE team_seats > 1) THEN
            RAISE EXCEPTION 'Keep the team schema while team plans or usage exist';
        END IF;
    END $$""")
    op.execute("DROP TABLE converter_team_usage, converter_team_seats")
    op.execute("ALTER TABLE plan_versions DROP COLUMN team_seats")
