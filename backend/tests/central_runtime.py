"""Synthetic legacy financial data through real repositories; never imported by production.

Uses a new, disposable PostgreSQL schema, private filesystem objects and the
unchanged application HTTP routes. There are no fabricated API responses.
The seeded adoption represents existing data, not the future V2 import flow.
"""

import json
import os
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlparse
from uuid import uuid4

import psycopg
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from tests.postgres_runtime import migrate_test_schema


def statement_pdf(client, number, rows):
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
    )
    for offset in range(0, len(rows), 30):
        page = writer.add_blank_page(width=595, height=842)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        lines = ["EXTRATO SINTÉTICO - PREVIEW LOCAL", f"{client['name']} | Conta {number} | Novembro de 2026", ""]
        lines.extend(f"{row['date']}  {row['description']}  {row['amount']:.2f}" for row in rows[offset : offset + 30])
        escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
        stream = DecodedStreamObject()
        stream.set_data(("BT /F1 9 Tf 40 800 Td 18 TL " + " ".join(f"({line}) Tj T*" for line in escaped) + " ET").encode("cp1252"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@contextmanager
def preview_runtime(dsn: str, root: Path, *, frontend_origin="http://127.0.0.1:3187"):
    target = urlparse(dsn)
    if target.hostname not in {"127.0.0.1", "localhost"} or target.path != "/ofx69_test" or target.query or target.fragment:
        raise ValueError("Preview requires a disposable loopback database named ofx69_test")
    origin = urlparse(frontend_origin)
    if origin.scheme != "http" or origin.hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("Preview frontend must use HTTP on loopback")
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    schema = "ofx69_test_" + uuid4().hex
    migrate_test_schema(dsn, schema)
    environment = {
        "APP_ENV": "development",
        "DATABASE_URL": dsn,
        "DATABASE_SCHEMA": schema,
        "CONVERSION_ARCHITECTURE_MODE": "async_aws",
        "PRO_FINANCIAL_CENTER_ENABLED": "true",
        "CANONICAL_PRO_COMPLETION_ENABLED": "false",
        "CANONICAL_PRO_RECOVERY_ENABLED": "false",
        "CORS_ALLOW_ORIGINS": frontend_origin,
        "NEON_ECONOMY_MODE": "false",
        "ACCESS_CONTROL_TOKEN_SECRET": "local-synthetic-central-preview-only",
        "ANALYSIS_STORAGE": "filesystem",
        "POSTHOG_API_KEY": "",
        "TEXTRACT_ENABLED": "false",
        "PDF_OCR_ENABLED": "false",
    }
    access = None
    try:
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, environment))
            from app import dependencies
            from app.adapters.conversion.canonical_movements import PostgresMovementRepository
            from app.adapters.conversion.document_store import FilesystemConversionDocumentStore
            from app.adapters.conversion.postgres_batches import PostgresConversionBatchRepository
            from app.application import AccessControlService, ReportService, TempAnalysisStorage
            from app.application.canonical_movements import CanonicalRollout, MovementScope
            from app.application.conversion.contracts.jobs import ConversionJobResultReference
            from app.application.conversion.conversion_batch import ConversionBatch
            from app.application.conversion.conversion_batch_service import ConversionBatchService
            from app.application.conversion.conversion_job import ConversionJob
            from app.application.conversion.uploaded_document import ingest_uploaded_document
            from app.application.models import TransactionRow
            from app.application.pro_organization import OrganizationService
            from app.application.received_statements import ReceivedStatements
            from app.main import app

            access = AccessControlService(
                state_file=root / "access.json",
                token_secret=environment["ACCESS_CONTROL_TOKEN_SECRET"],
                database_url=dsn,
                database_schema=schema,
            )
            store = FilesystemConversionDocumentStore(root_dir=root / "originals")
            storage = TempAnalysisStorage(root / "results")
            report = ReportService(storage)
            batches = PostgresConversionBatchRepository(database_url=dsn, database_schema=schema)
            repository = PostgresMovementRepository(dsn, schema=schema)
            organization = OrganizationService(access.db)
            receipts = ReceivedStatements(access.db, batches, document_store=store)
            users = []
            for name, email in [("Escritório de exemplo", "preview@example.test"), ("Outro escritório", "other@example.test")]:
                user = access.register_user(name=name, email=email, password="Preview-v2-local-2026!")
                access.activate_user_plan(user_id=user.user_id, plan_code="essencial")
                users.append(user)
            clients = [
                organization.save_client(users[0].user_id, name=name, tax_id=tax, trade_name=trade)
                for name, tax, trade in [
                    ("Café Aurora", "11111111000111", "Cafeteria e alimentos"),
                    ("Estúdio Forma", "22222222000122", "Arquitetura e projetos"),
                    ("Flora Botânica", "33333333000133", "Flores e plantas"),
                ]
            ]
            foreign = organization.save_client(users[1].user_id, name="Empresa de outro escritório", tax_id="44444444000144")
            sources = []
            for user, client, bank, number, count in [
                (users[0], clients[0], "001", "1081-1", 61),
                (users[0], clients[0], "341", "2041-8", 8),
                (users[0], clients[1], "001", "3091-2", 16),
                (users[1], foreign, "001", "9001-1", 2),
            ]:
                identity = access.resolve_identity(anonymous_fingerprint=None, user_token=user.token)
                rows = []
                for i in range(count):
                    amount = round((140.10 + i * 11.25) * (-1 if i % 3 == 0 else 1), 2)
                    rows.append(
                        asdict(
                            TransactionRow(
                                f"2026-11-{1 + i % 27:02d}",
                                f"{'Pagamento fornecedor' if amount < 0 else 'Recebimento cliente'} {i + 1:02d} — {client['name']}",
                                amount,
                                "Outros",
                                "unmatched",
                                transaction_id=f"row-{i}",
                                source_sequence=i + 1,
                                source_page=i // 30 + 1,
                                source_line=i % 30 + 4,
                                statement_account={"bank_code": bank, "bank_branch": "0001", "account_number": number},
                            )
                        )
                    )
                original = ingest_uploaded_document(f"extrato-{number}-novembro.pdf", statement_pdf(client, number, rows))
                document = store.store(original)
                batch = ConversionBatch.create(
                    identity_type="user", identity_id=user.user_id, files_count=1, idempotency_key="preview-" + number
                )
                job = ConversionJob.create(
                    batch_id=batch.batch_id, identity=identity, idempotency_key="preview-" + number, document=document, product="pro"
                )
                batches.create(batch=batch, jobs=[job])
                for transition in (batches.mark_uploaded, batches.mark_queued, batches.mark_running):
                    transition(job.job_id)
                now = datetime.now(timezone.utc)
                content = {
                    "analysis_id": "an_preview_" + uuid4().hex,
                    "file_type": "pdf",
                    "document_type": "bank_statement",
                    "upload_filename": document.filename,
                    "updated_at": now.isoformat(),
                    "created_at": now.isoformat(),
                    "expires_at": (now + timedelta(hours=24)).isoformat(),
                    "preview_transactions": rows,
                    "report_transactions": deepcopy(rows),
                    "transactions_total": len(rows),
                    "total_inflows": sum(r["amount"] for r in rows if r["amount"] > 0),
                    "total_outflows": sum(-r["amount"] for r in rows if r["amount"] < 0),
                    "net_total": sum(r["amount"] for r in rows),
                    "pdf_processing_metrics": {"page_count": (len(rows) + 29) // 30},
                    "bank_code": bank,
                    "bank_branch": "0001",
                    "account_number": number,
                }
                source = {
                    "holder_name": client["name"],
                    "holder_tax_id": client["tax_id"],
                    "bank_code": bank,
                    "branch": "0001",
                    "account_number": number,
                    "confidence": "strong",
                    "version": 99,
                }
                record = batches.mark_completed(
                    job.job_id,
                    result=ConversionJobResultReference(
                        analysis_id=content["analysis_id"], payload={"analysis": content, "organization_source": source}
                    ),
                )
                receipts.receive(record)
                with access.db.connect() as conn:
                    org = organization._organization(conn, user.user_id)
                scope = MovementScope(user.user_id, org, job.job_id, content["analysis_id"], client["id"])
                metadata = storage.root_dir / scope.analysis_id / "analysis.json"
                metadata.parent.mkdir()
                metadata.write_text(json.dumps(content), encoding="utf-8")
                repository.ingest(
                    scope,
                    content,
                    currency="BRL",
                    product="pro",
                    new_analysis=True,
                    rollout=CanonicalRollout(True, frozenset({org})),
                    resolve_accounts=True,
                )
                storage.fence_canonical_analysis(scope.analysis_id)
                with repository._connect() as conn:
                    conn.execute(
                        f"UPDATE {repository.p}canonical_analyses "
                        "SET read_enabled=TRUE, edit_enabled=TRUE, ui_enabled=TRUE WHERE analysis_id=%s",
                        (scope.analysis_id,),
                    )
                sources.append(
                    {
                        "client_id": client["id"],
                        "owner_id": user.user_id,
                        "batch_id": batch.batch_id,
                        "job_id": job.job_id,
                        "analysis_id": scope.analysis_id,
                        "filename": document.filename,
                        "count": len(rows),
                    }
                )

            # Real service/repositories; cloud upload/queue are deliberately unavailable.
            batch_service = ConversionBatchService(repository=batches, direct_upload_service=None, queue_publisher=None)
            for name, value in [
                ("_access_control_service", access),
                ("_report_service", report),
                ("_async_conversion_report_service", report),
                ("_conversion_batch_service", batch_service),
                ("_conversion_batch_repository", batches),
            ]:
                stack.enter_context(patch.object(dependencies, name, value))
            overrides = {dependencies.get_conversion_batch_document_store: lambda: store}
            stack.enter_context(patch.dict(app.dependency_overrides, overrides))
            manifest = {
                "schema": schema,
                "frontend": frontend_origin,
                "email": "preview@example.test",
                "password": "Preview-v2-local-2026!",
                "clients": clients,
                "foreign_client": foreign,
                "sources": sources,
                "month": "2026-11",
                "scope": "Synthetic existing canonical data only; not the V2 import implementation.",
            }
            (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            yield SimpleNamespace(
                app=app, manifest=manifest, repository=repository, access=access, users=users, batches=batches, store=store
            )
    finally:
        if access is not None:
            access.close()
        # The name is generated here, never supplied by the caller.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
