"""Run the real backend with synthetic V2-1 data in disposable local PostgreSQL."""

import argparse
import sys
from pathlib import Path

import uvicorn
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--port", type=int, default=8087)
    parser.add_argument("--frontend", default="http://127.0.0.1:3187")
    parser.add_argument("--runtime-directory", type=Path, default=ROOT / "tmp/pro-v2-preview/runtime")
    args = parser.parse_args()
    from tests.pro_v2_runtime import preview_runtime

    with preview_runtime(
        args.database_url,
        args.runtime_directory,
        frontend_origin=args.frontend,
    ) as runtime:

        @runtime.app.middleware("http")
        async def preview_scope(request, call_next):
            # Do not pretend cloud ingestion is available in this local read preview.
            if request.method not in {
                "GET",
                "HEAD",
                "OPTIONS",
            } and not request.url.path.startswith(
                (
                    "/auth/",
                    "/api/pro/organization/clients",
                    "/api/pro/receipts/clients/",
                )
            ):
                return JSONResponse(
                    {
                        "detail": (
                            "Este ambiente permite consultar os dados de exemplo. "
                            "O envio e a alteração de movimentações não estão disponíveis."
                        )
                    },
                    status_code=403,
                )
            return await call_next(request)

        print(f"Synthetic preview API: http://127.0.0.1:{args.port}", flush=True)
        print(f"Manifest: {args.runtime_directory / 'manifest.json'}", flush=True)
        uvicorn.run(runtime.app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
