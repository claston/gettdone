"""Disposable 20-document assessment of existing PRO behavior, not V2 preparation.

Reuses the existing isolated preview schema and application services. Three
bank statements already have canonical financial data; additions are legacy
results. No new ingestion, authority, review, or persistence code is introduced.
"""

import json
import sys
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch
from uuid import uuid4

import uvicorn
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def seed(runtime, root):
    from app import dependencies
    from app.application.conversion.contracts.jobs import ConversionJobResultReference
    from app.application.conversion.conversion_batch import ConversionBatch
    from app.application.conversion.conversion_job import ConversionJob
    from app.application.conversion.uploaded_document import ingest_uploaded_document
    from app.application.pro_organization import OrganizationService
    from app.application.received_statements import ReceivedStatements
    from tests.pro_v2_runtime import statement_pdf

    user = runtime.users[0]
    identity = runtime.access.resolve_identity(anonymous_fingerprint=None, user_token=user.token)
    org = OrganizationService(runtime.access.db)
    receipts = ReceivedStatements(runtime.access.db, runtime.batches, document_store=runtime.store)
    manifest = runtime.manifest
    manifest["assessment_documents"] = [dict(d, document_type="bank_statement", existing_financial=True)
                                        for d in manifest["sources"] if d["owner_id"] == user.user_id]
    for i in range(17):
        client = manifest["clients"][i % 3]
        kind = "bank_statement" if i < 5 else "bank_receipt" if i < 13 else "support_document"
        rows = [{"transaction_id": f"assessment-{i}", "date": "2026-11-12", "description": "Recebimento de exemplo",
                 "amount": 125.00, "source_page": 1, "source_sequence": 1,
                 "warning_types": ["balance_mismatch"] if i in (0, 3) else []}] if i < 5 else []
        label = {"bank_statement": "extrato", "bank_receipt": "comprovante", "support_document": "apoio"}[kind]
        filename = f"avaliacao-{i+4:02d}-{label}-{client['name']}.pdf"
        display_rows = rows or [{"date": "2026-11-12" if kind == "bank_receipt" else "",
                                 "description": "Pagamento sintético a fornecedor" if kind == "bank_receipt"
                                 else "Documento sintético para conferência", "amount": 125 if kind == "bank_receipt" else 0}]
        if i in (0, 3):
            display_rows = [dict(row, amount=100.00) for row in rows]
        original = statement_pdf(client, f"700{i}", display_rows)
        if kind != "bank_statement":
            writer = PdfWriter()
            page = writer.add_page(PdfReader(BytesIO(original)).pages[0])
            stream = page.get_contents()
            content = stream.get_data().replace(b"EXTRATO", b"COMPROVANTE" if kind == "bank_receipt" else b"DOCUMENTO DE APOIO")
            content = content.replace(f"Conta 700{i}".encode(), f"Referencia DOC-{i+4:02d}".encode())
            if kind == "support_document":
                content = content.replace(b"  0.00", b"")
            stream.set_data(content)
            page.replace_contents(stream)
            buffer = BytesIO()
            writer.write(buffer)
            original = buffer.getvalue()
        document = runtime.store.store(ingest_uploaded_document(filename, original))
        batch = ConversionBatch.create(identity_type="user", identity_id=user.user_id, files_count=1,
                                       idempotency_key=f"assessment-{i}")
        job = ConversionJob.create(batch_id=batch.batch_id, identity=identity, idempotency_key=f"assessment-{i}",
                                   document=document, product="pro")
        runtime.batches.create(batch=batch, jobs=[job])
        # A missing client is deliberate evidence, not a task inferred from missing links.
        if i not in (2, 7):
            org.save_context(user.user_id, job_id=job.job_id, client_id=client["id"], account_id=None,
                             period_ids=[], expected_version=0)
        for transition in (runtime.batches.mark_uploaded, runtime.batches.mark_queued, runtime.batches.mark_running):
            transition(job.job_id)
        now = datetime.now(timezone.utc)
        analysis = {
            "analysis_id": "an_assessment_" + uuid4().hex, "file_type": "pdf", "document_type": kind,
            "upload_filename": filename, "created_at": now.isoformat(), "updated_at": now.isoformat(),
            "expires_at": (now + timedelta(hours=24)).isoformat(), "preview_transactions": rows,
            "report_transactions": deepcopy(rows), "transactions_total": len(rows),
            "total_inflows": sum(r["amount"] for r in rows), "total_outflows": 0,
            "net_total": sum(r["amount"] for r in rows), "pdf_processing_metrics": {"page_count": 1},
            "opening_balance": None, "closing_balance": None,
        }
        if kind == "bank_receipt":
            analysis["financial_document"] = {"document_type": kind, "events": [], "validations": [],
                "notice": "Comprovante sintético para conferência.",
                "export": {"available_formats": ["xlsx", "csv"], "requires_destination_account": False}, "observations": [{
                "observation_type": "document_field", "dates": {"payment_date": "2026-11-12"},
                "amounts": {"paid_amount": "125.00"}, "attributes": {"label": "Pagamento", "value": "R$ 125,00"},
                "source_refs": [{"page": 1, "line": 2}],
            }]}
        record = runtime.batches.mark_completed(job.job_id, result=ConversionJobResultReference(
            analysis_id=analysis["analysis_id"], payload={"analysis": analysis, "organization_source": {}}))
        receipts.receive(record)
        folder = dependencies._report_service.storage.root_dir / analysis["analysis_id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "analysis.json").write_text(json.dumps(analysis), encoding="utf-8")
        dependencies._report_service.set_convert_owner(analysis["analysis_id"], "user", user.user_id)
        manifest["assessment_documents"].append({
            "job_id": job.job_id, "batch_id": batch.batch_id, "analysis_id": analysis["analysis_id"],
            "filename": filename, "document_type": kind, "expected_company": client["id"],
            "unidentified": i in (2, 7), "extraction_warning": i in (0, 3), "existing_financial": False,
            "original_amount": 100 if i in (0, 3) else None,
        })
    assert len(manifest["assessment_documents"]) == 20
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    from app.adapters.conversion.canonical_movements import PostgresMovementRepository
    from tests.pro_v2_runtime import preview_runtime, statement_pdf

    ingest = PostgresMovementRepository.ingest

    def ingest_complete_fixture(repository, scope, content, **kwargs):
        content.setdefault("opening_balance", None)
        content.setdefault("closing_balance", None)
        return ingest(repository, scope, content, **kwargs)

    def writable_statement_pdf(client, number, rows):
        # The consultation-only fixture predates editable account-block metadata.
        # Complete synthetic inputs BEFORE ingestion, preserving a consistent baseline.
        for row in rows:
            if row.get("statement_account"):
                row["statement_account"]["block_id"] = "assessment-" + number
                row["statement_account"]["account_id"] = "assessment-account-" + number
                row["statement_account"].update(period_start="2026-11-01", period_end="2026-11-30",
                                                controls_validated=False)
        return statement_pdf(client, number, rows)

    root = ROOT / "tmp/pro-v2-sequential/runtime"
    with ExitStack() as lifecycle:
        with patch.object(PostgresMovementRepository, "ingest", ingest_complete_fixture), patch(
                "tests.pro_v2_runtime.statement_pdf", writable_statement_pdf):
            runtime = lifecycle.enter_context(preview_runtime(
                "postgresql://ofxv2@127.0.0.1:55439/ofx69_test", root,
                frontend_origin="http://127.0.0.1:3194"))
        # Restore the original ingestion method before serving any HTTP requests.
        seed(runtime, root)
        from app.dependencies import get_canonical_pro_service

        service = get_canonical_pro_service()
        first = runtime.manifest["sources"][0]
        data, _ = service.download(service.resolve(first["owner_id"], first["analysis_id"]), "converted.ofx")
        assert b"<OFX>" in data
        print("Assessment API: http://127.0.0.1:8094; disposable legacy behavior, NOT V2 preparation", flush=True)
        stop = root / "stop"
        stop.unlink(missing_ok=True)
        server = uvicorn.Server(uvicorn.Config(runtime.app, host="127.0.0.1", port=8094, log_level="warning"))
        finished = Event()

        def stop_when_requested():
            while not finished.wait(0.5):
                if stop.exists():
                    server.should_exit = True
                    return

        Thread(target=stop_when_requested, daemon=True).start()
        try:
            server.run()
        finally:
            finished.set()


if __name__ == "__main__":
    main()
