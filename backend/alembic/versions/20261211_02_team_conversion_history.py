"""Link team debits to the actor's conversion history."""
from alembic import op

revision = "20261211_02"
down_revision = "20261211_01"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE converter_team_usage ADD COLUMN processing_id TEXT")


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM converter_team_usage WHERE processing_id IS NOT NULL) THEN
            RAISE EXCEPTION 'Keep the team schema while conversion history links exist';
        END IF;
    END $$""")
    op.drop_column("converter_team_usage", "processing_id")
