import importlib.util
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import pytest

from app.application.acquisition_survey_schema import acquisition_survey_schema


def migration():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/20261213_02_acquisition_survey.py"
    spec = importlib.util.spec_from_file_location("acquisition_survey_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_additive_upgrade_retry_rollback_preserves_responses(monkeypatch):
    module = migration()
    with sqlite3.connect(":memory:") as conn:
        for statement in acquisition_survey_schema():
            conn.execute(statement)
        conn.execute("""INSERT INTO acquisition_survey(survey_id,identity_type,identity_id,exposed_at,role)
            VALUES ('acquisition_v1','anonymous','browser','2026-12-13','accounting')""")
        monkeypatch.setenv("DATABASE_SCHEMA", "research_test")
        monkeypatch.setattr(module.op, "execute", lambda statement: conn.execute(statement.replace('"research_test".', '')))
        module.upgrade()
        module.downgrade()
        module.upgrade()
        assert conn.execute("SELECT role FROM acquisition_survey").fetchall() == [("accounting",)]
        monkeypatch.setenv("DATABASE_SCHEMA", 'unsafe"schema')
        with pytest.raises(ValueError, match="Invalid database schema"):
            module.upgrade()


@pytest.mark.skipif(not os.getenv("ADMIN_METRICS_TEST_DATABASE_URL"), reason="Requires disposable local PostgreSQL")
def test_postgres_chain_old_writes_rollback_and_research(monkeypatch, tmp_path):
    import psycopg

    from alembic import command
    from alembic.config import Config
    from app.application.access_control import AccessControlService
    from app.application.acquisition_survey import SurveyUpdate, save_survey, survey_summary
    from app.application.conversion_feedback import save_feedback
    from tests.admin_setup import register_admin
    from tests.postgres_runtime import migrate_test_schema
    from tests.test_acquisition_survey import ANSWERS

    dsn = os.environ["ADMIN_METRICS_TEST_DATABASE_URL"]
    assert urlparse(dsn).hostname in {"localhost", "127.0.0.1"}
    schema = f"ofx69_test_{uuid4().hex}"
    service = None
    try:
        migrate_test_schema(dsn, schema)
        service = AccessControlService(state_file=tmp_path / "state.json", token_secret="test", database_url=dsn, database_schema=schema)
        identity = service.resolve_identity(anonymous_fingerprint="synthetic", user_token=None)
        save_survey(service, identity=identity, update=SurveyUpdate(answers=ANSWERS))
        save_survey(service, identity=identity, update=SurveyUpdate())
        admin = register_admin(service, name="Admin", email="admin@example.test", password="test-password")
        save_survey(service, identity=service.resolve_identity(anonymous_fingerprint=None, user_token=admin.token),
                    update=SurveyUpdate(answers=ANSWERS))
        assert survey_summary(service)["completed"] == 1
        assert survey_summary(service)["segments"] == [{**ANSWERS, "count": 1}]
        # The actual Alembic downgrade deliberately retains the additive table and its rows.
        config = Config()
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
        monkeypatch.setenv("DATABASE_URL", dsn)
        monkeypatch.setenv("DATABASE_SCHEMA", schema)
        command.downgrade(config, "20261213_01")
        assert save_feedback(service, identity=identity, processing_id="legacy-writer", answer="yes")["answer"] == "yes"
        assert survey_summary(service)["completed"] == 1
        command.upgrade(config, "head")
        assert survey_summary(service)["completed"] == 1
    finally:
        if service:
            service.close()
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
