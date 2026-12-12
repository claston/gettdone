"""Inspect or publish the versioned Equipe offer after API and worker deployment."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.application.converter_team import OFFER_PAGES, OFFER_PRICE_CENTS, OFFER_SEATS, publish_offer  # noqa: E402


def configure(conn, *, apply=False):
    ready = conn.execute("""SELECT EXISTS (SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='plan_versions' AND column_name='team_seats')
        AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema()
        AND table_name='converter_team_usage' AND column_name='processing_id') AS ready""").fetchone()["ready"]
    report = {"schema_ready": ready, "offer": {"price_cents": OFFER_PRICE_CENTS, "currency": "BRL",
              "billing_period": "monthly", "quota_limit": OFFER_PAGES, "team_seats": OFFER_SEATS}, "applied": False}
    if not ready:
        if apply:
            raise ValueError("Apply the team migrations before publishing the offer.")
        return report
    report["before"] = conn.execute("""SELECT p.id,p.version,p.price_cents,p.quota_limit,p.team_seats,p.is_public,p.is_active,
        (SELECT count(*) FROM user_plan_subscriptions s WHERE s.plan_version_id=p.id) AS subscriptions
        FROM plan_versions p WHERE p.code='equipe' ORDER BY p.version""").fetchall()
    if apply:
        report["published"] = publish_offer(conn)
        report["applied"] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Publish the offer; otherwise inspect without writes")
    args = parser.parse_args()
    schema = os.getenv("DATABASE_SCHEMA", "public") or "public"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        parser.error("DATABASE_SCHEMA must be a PostgreSQL identifier")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10, row_factory=dict_row) as conn:
        conn.read_only = not args.apply
        conn.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema)))
        conn.execute("SET LOCAL lock_timeout='5s'")
        conn.execute("SET LOCAL statement_timeout='30s'")
        report = configure(conn, apply=args.apply)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
