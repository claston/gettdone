"""Provision the approved Central experience without adopting existing conversions."""
from uuid import uuid4

from app.application.canonical_pro import CanonicalProService
from app.application.errors import AnalysisAccessDeniedError
from app.security_baseline import read_bool_env


def provision_central(repository, actor):
    if not read_bool_env("PRO_CENTRAL_ROLLOUT_ENABLED", default=False):
        return False
    p = repository.p
    with repository._connect() as conn:
        if not conn.execute(f"SELECT id FROM {p}users WHERE id=%s AND is_active FOR SHARE", (actor,)).fetchone():
            return False
        try:
            CanonicalProService(repository, None).assert_entitled(conn, actor, lock=True)
        except AnalysisAccessDeniedError:
            return False
        conn.execute(f"""INSERT INTO {p}pro_organizations(id,owner_user_id,created_at)
            VALUES(%s,%s,clock_timestamp()::text) ON CONFLICT(owner_user_id) DO NOTHING""", (f"org_{uuid4().hex}", actor))
        org = conn.execute(f"SELECT id FROM {p}pro_organizations WHERE owner_user_id=%s FOR UPDATE", (actor,)).fetchone()["id"]
        existing = conn.execute(f"SELECT enabled FROM {p}financial_preparation_capabilities WHERE organization_id=%s",
                                (org,)).fetchone()
        if existing:
            return existing["enabled"]  # A deliberate account pause must remain paused.
        conn.execute(f"""INSERT INTO {p}canonical_pro_cohorts
            (organization_id,ingestion_enabled,read_enabled,edit_enabled,ui_enabled,shadow_enabled)
            VALUES(%s,TRUE,TRUE,TRUE,TRUE,FALSE) ON CONFLICT(organization_id) DO UPDATE
            SET ingestion_enabled=TRUE,read_enabled=TRUE,edit_enabled=TRUE,ui_enabled=TRUE,shadow_enabled=FALSE""", (org,))
        conn.execute(f"""INSERT INTO {p}financial_preparation_capabilities(organization_id,capability,enabled)
            VALUES(%s,'explicit_v1',TRUE)""", (org,))
        return True
