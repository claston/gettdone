"""Add optional acquisition research without changing existing writers."""

import os

from alembic import op
from app.application.acquisition_survey_schema import acquisition_survey_schema

revision = "20261213_02"
down_revision = "20261213_01"
branch_labels = None
depends_on = None


def upgrade():
    for statement in acquisition_survey_schema(os.getenv("DATABASE_SCHEMA", "public").strip() or "public"):
        op.execute(statement)


def downgrade():
    # Application rollback retains voluntary answers and suppression of completed/dismissed surveys.
    # Re-upgrade is idempotent; older application versions ignore this additive table.
    pass
