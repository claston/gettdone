"""Serve the products preview and the real Admin against an isolated local SQLite database."""
import argparse
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8137)
    parser.add_argument("--whatsapp", required=True, help="Public contact number including country code")
    args = parser.parse_args()
    if not args.whatsapp.isdigit() or not 8 <= len(args.whatsapp) <= 15:
        parser.error("Use a valid international public WhatsApp number")
    runtime = ROOT / "tmp" / "products-preview"
    runtime.mkdir(parents=True, exist_ok=True)
    secret = runtime / "session-secret"
    if not secret.exists():
        secret.write_text(secrets.token_hex(32), encoding="ascii")
    origin = f"http://127.0.0.1:{args.port}"
    os.environ.update(APP_ENV="development", DATABASE_URL="", DATABASE_SCHEMA="public",
        ACCESS_CONTROL_STATE_DIR=str(runtime), ACCESS_CONTROL_TOKEN_SECRET=secret.read_text(encoding="ascii"),
        POSTHOG_ENABLED="false", TEXTRACT_ENABLED="false", CONVERSION_S3_BUCKET="",
        AUTH_EMAIL_VERIFICATION_REQUIRED="false", SESSION_COOKIE_SECURE="false", SESSION_COOKIE_DOMAIN="",
        CONVERSION_ARCHITECTURE_MODE="legacy", CONTACT_RESEND_DRY_RUN="true", ADMIN_EMAILS="",
        WHATSAPP_SUPPORT_NUMBER=args.whatsapp, CORS_ALLOW_ORIGINS=origin)
    from fastapi import Request
    from fastapi.responses import HTMLResponse, Response
    import uvicorn

    from app.dependencies import get_access_control_service
    from app.main import app

    service = get_access_control_service()
    credentials = runtime / "acesso-admin-local.json"
    if not credentials.exists():
        account = {"email": "admin@produtos.example", "senha": secrets.token_urlsafe(18)}
        user = service.register_user(name="Administrador da prévia local", email=account["email"], password=account["senha"])
        service.set_user_admin_role(user_id=user.user_id, is_admin=True)
        credentials.write_text(json.dumps(account, ensure_ascii=False, indent=2), encoding="utf-8")
    account = json.loads(credentials.read_text(encoding="utf-8"))

    @app.middleware("http")
    async def local_assets(request: Request, call_next):
        # Existing HTML development assets normally target port 8000. Rebind only
        # this isolated preview; the production scripts and API routes stay unchanged.
        path = request.url.path
        if path.endswith(".js"):
            file = (ROOT / "frontend" / path.lstrip("/")).resolve()
            if file.is_relative_to((ROOT / "frontend").resolve()) and file.is_file():
                source = file.read_text(encoding="utf-8").replace("http://127.0.0.1:8000", origin)
                source = source.replace("http://${host}:8000", origin)
                if file.name == "privacy-consent.js":
                    source = source.replace("if (shouldLoadGtm(prefs)", "if (false && shouldLoadGtm(prefs)")
                return Response(source, media_type="application/javascript", headers={"Cache-Control": "no-store"})
        if path == "/__preview__/admin":
            # Preview-only entry point, served exclusively on loopback. It logs in
            # to the isolated database; no production account or token is used.
            login = json.dumps({"email": account["email"], "password": account["senha"]})
            return HTMLResponse("<!doctype html><html lang='pt-BR'><meta charset='utf-8'><title>Admin local</title>"
                "<p>Abrindo o Admin da prévia local…</p><script>fetch('/admin/auth/login',"
                "{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},body:JSON.stringify("
                + login + ")}).then(r=>{if(r.ok)location.replace('/admin.html');else document.querySelector('p').textContent="
                "'Não foi possível entrar. Abra o arquivo de acesso local.';});</script></html>",
                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        response = await call_next(request)
        if path.endswith(".html"):
            response.headers["Cache-Control"] = "no-store"
        return response

    print(f"Produtos: {origin}/produtos.html", flush=True)
    print(f"Admin local: {origin}/__preview__/admin", flush=True)
    print(f"Dados isolados: {runtime}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
