"""Writable loopback acceptance fixture. Real API, SQL, parsers and commands.

Only upload transport and queue delivery are local adapters; no cloud resources.
Never imported by production. All documents and accounts are synthetic.
"""
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    import uvicorn
    from fastapi import File, HTTPException, UploadFile

    from app import dependencies
    from app.application.canonical_pro import CanonicalCompletion
    from app.application.conversion.contracts.documents import ConversionDocumentReference
    from app.application.conversion.contracts.uploads import PreparedS3Upload
    from app.application.conversion.conversion_batch_service import ConversionBatchService
    from app.application.conversion.document_conversion_pipeline import DocumentConversionPipeline
    from app.workers.conversion_lambda import ConversionLambdaProcessor
    from tests.central_runtime import preview_runtime

    root = (ROOT / os.environ.get("CENTRAL_PREVIEW_PATH", "tmp/e3-preview/runtime")).resolve()
    if not root.is_relative_to((ROOT / 'tmp').resolve()):
        raise ValueError('Preview artifacts must remain inside the workspace tmp directory')
    api_port = int(os.environ.get('CENTRAL_PREVIEW_PORT', '8103'))
    web_port = int(os.environ.get('CENTRAL_PREVIEW_WEB_PORT', '3203'))
    if not all(1024 <= port <= 65535 for port in (api_port, web_port)):
        raise ValueError('Use unprivileged loopback ports')
    api_origin, web_origin = f'http://127.0.0.1:{api_port}', f'http://127.0.0.1:{web_port}'
    dsn = os.environ.get("CENTRAL_PREVIEW_DATABASE_URL", "postgresql://ofxv2@127.0.0.1:55439/ofx69_test")
    with preview_runtime(dsn, root,
                         frontend_origin=web_origin) as runtime:
        repo = runtime.repository
        user = runtime.users[0]
        with repo._connect() as conn:
            org = conn.execute(f"SELECT id FROM {repo.p}pro_organizations WHERE owner_user_id=%s", (user.user_id,)).fetchone()["id"]
            conn.execute(f'''INSERT INTO {repo.p}financial_preparation_capabilities(organization_id,capability,enabled)
                VALUES(%s,'explicit_v1',TRUE)''', (org,))
            conn.execute(f'''INSERT INTO {repo.p}canonical_pro_cohorts
                (organization_id,ingestion_enabled,read_enabled,edit_enabled,ui_enabled)
                VALUES(%s,TRUE,TRUE,TRUE,TRUE) ON CONFLICT(organization_id) DO UPDATE SET
                ingestion_enabled=TRUE,read_enabled=TRUE,edit_enabled=TRUE,ui_enabled=TRUE''', (org,))
        storage = dependencies._report_service.storage
        runtime.batches.canonical_completion = CanonicalCompletion(repo, storage)
        pipeline = DocumentConversionPipeline(report_service=dependencies._report_service, access_control_service=runtime.access,
                    processing_pipeline=dependencies.get_conversion_processing_pipeline(), analysis_repository=storage)
        worker = ConversionLambdaProcessor(repository=runtime.batches, document_store=runtime.store, pipeline=pipeline)
        uploads = {}
        queue = ThreadPoolExecutor(max_workers=1, thread_name_prefix="central-preview")

        class LocalUploads:
            def prepare(self, *, filename, content_type, size_bytes, sha256_hex, max_size_bytes):
                suffix = Path(filename).suffix.lower().lstrip(".")
                if suffix not in {"csv", "xlsx", "pdf", "ofx"} or not 0 < size_bytes <= max_size_bytes:
                    raise ValueError("Formato ou tamanho de arquivo inválido.")
                reference = ConversionDocumentReference(storage_key="doc_"+uuid4().hex[:24], filename=filename,
                    file_type=suffix, size_bytes=size_bytes, sha256_hex=sha256_hex)
                return self.prepare_reference(document=reference, content_type=content_type, max_size_bytes=max_size_bytes)

            def prepare_reference(self, *, document, **_):
                token = uuid4().hex
                uploads[token] = document
                return PreparedS3Upload(document=document, object_key=document.storage_key,
                    upload_url=f"{api_origin}/preview-upload/{token}", upload_fields={}, expires_in_seconds=900)

            def verify_uploaded(self, document):
                runtime.store.load(document)

        class LocalQueue:
            def publish(self, *, job_id, batch_id, trace_id):
                queue.submit(worker.process, job_id=job_id, expected_batch_id=batch_id, trace_id=trace_id,
                             receive_count=1, lease_owner="local-preview")
                return uuid4().hex

        @runtime.app.post("/preview-upload/{token}")
        async def upload(token: str, file: UploadFile = File()):
            reference = uploads.get(token)
            if reference is None:
                raise HTTPException(404)
            content = await file.read(reference.size_bytes + 1)
            if len(content) != reference.size_bytes or hashlib.sha256(content).hexdigest() != reference.sha256_hex:
                raise HTTPException(400, "Arquivo diferente do envio preparado.")
            path = runtime.store._resolve_document_path(reference)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            return {"uploaded": True}

        # The production app mounts the public site at '/'; register the local
        # transport before that catch-all, without changing production routing.
        runtime.app.router.routes.insert(0, runtime.app.router.routes.pop())

        dependencies._conversion_batch_service = ConversionBatchService(repository=runtime.batches,
            direct_upload_service=LocalUploads(), queue_publisher=LocalQueue())
        runtime.manifest["scope"] = "Writable synthetic Central preview; local upload/queue, real parsers/API/PostgreSQL."
        (root / "manifest.json").write_text(json.dumps(runtime.manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        stop = root / "stop"
        stop.unlink(missing_ok=True)
        server = uvicorn.Server(uvicorn.Config(runtime.app, host="127.0.0.1", port=api_port, log_level="warning"))
        finished = Event()

        def stop_requested():
            while not finished.wait(.5):
                if stop.exists():
                    server.should_exit = True
                    return
        Thread(target=stop_requested, daemon=True).start()
        print(f"Writable synthetic API {api_origin}; web {web_origin}", flush=True)
        try:
            server.run()
        finally:
            finished.set()
            queue.shutdown(wait=True)


if __name__ == "__main__":
    main()
