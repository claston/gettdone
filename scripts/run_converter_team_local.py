"""Start the HTML converter pilot on loopback with a dedicated local PostgreSQL database."""
import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
RUNTIME = ROOT / "tmp" / "team-preview"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--price-cents", type=int, default=5990)
    parser.add_argument("--pages", type=int, default=800)
    parser.add_argument("--seats", type=int, default=2)
    parser.add_argument("--plan-version", type=int, default=1)
    args = parser.parse_args()
    url = os.environ.get("DATABASE_URL", "")
    target = urlsplit(url)
    if (target.scheme not in {"postgresql", "postgres"} or target.hostname not in {"127.0.0.1", "localhost"}
            or target.path != "/ofx_equipe_local" or target.query or target.fragment):
        parser.error("Use DATABASE_URL apontando para o banco local dedicado ofx_equipe_local.")
    RUNTIME.mkdir(parents=True, exist_ok=True)
    secret_file = RUNTIME / "session-secret"
    if not secret_file.exists():
        with secret_file.open("x", encoding="ascii") as output:
            output.write(secrets.token_hex(32))
    os.environ.update(APP_ENV="development", DATABASE_SCHEMA="converter_team_preview", CONVERTER_TEAM_ENABLED="true",
                      CONVERTER_TEAM_LOCAL_PREVIEW="true", PURCHASE_FRONTEND_URL="http://127.0.0.1:8000",
                      CONTACT_RESEND_DRY_RUN="true", SESSION_COOKIE_SECURE="false",
                      AUTH_EMAIL_VERIFICATION_REQUIRED="false", CONVERSION_ARCHITECTURE_MODE="legacy",
                      ACCESS_CONTROL_TOKEN_SECRET=secret_file.read_text(encoding="ascii"))
    config = Config()
    config.set_main_option("script_location", str(ROOT / "backend/alembic"))
    command.upgrade(config, "head")
    from app.application import converter_team
    from app.dependencies import get_access_control_service

    access = get_access_control_service()
    credentials = RUNTIME / "acessos-locais.json"
    if not credentials.exists():
        with credentials.open("x", encoding="utf-8") as output:
            json.dump({name: {"email": f"{label}@equipe.example", "senha": secrets.token_urlsafe(15)}
                       for name, label in (("Titular", "titular"), ("Colaboradora", "colaboradora"))},
                      output, ensure_ascii=False, indent=2)
    accounts = json.loads(credentials.read_text(encoding="utf-8"))
    with access.db.connect() as conn:
        plan = conn.execute("SELECT * FROM plan_versions WHERE code='equipe' ORDER BY version DESC LIMIT 1").fetchone()
        if not plan or args.plan_version > plan["version"]:
            if plan:
                conn.execute("UPDATE plan_versions SET is_public=FALSE WHERE code='equipe' AND is_public")
            converter_team.create_plan(conn, version=args.plan_version, price_cents=args.price_cents,
                                       pages=args.pages, seats=args.seats, public=True)
        elif (plan["version"], plan["price_cents"], plan["quota_limit"], plan["team_seats"]) != (
                args.plan_version, args.price_cents, args.pages, args.seats):
            parser.error("Use --plan-version com uma versão maior para configurar uma nova oferta. "
                         "As assinaturas existentes preservam seus valores.")
    for name, account in accounts.items():
        with access.db.connect() as conn:
            row = conn.execute("SELECT id FROM users WHERE email=%s", (account["email"],)).fetchone()
        if not row:
            user = access.register_user(name=name, email=account["email"], password=account["senha"])
            user_id = user.user_id
        else:
            user_id = row["id"]
        if name == "Titular" and not converter_team.active_plan(access, user_id):
            access.activate_user_plan(user_id=user_id, plan_code="equipe")
    print(f"Login: http://127.0.0.1:8000/login.html | Acessos: {credentials}", flush=True)
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
