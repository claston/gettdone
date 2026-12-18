import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.architecture


def _run_in_fresh_process(source: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=BACKEND_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "module",
    [
        "app.application.pdf_parser",
        "app.application.parsers",
        "app.application.parsers.service",
        "app.application.parsers.bank_statement",
        "app.application.conversion",
        "app.application.conversion.uploaded_document",
        "app.application.conversion.document_extractor",
        "app.application.conversion.document_conversion_pipeline",
        "app.application.conversion_pipeline",
        "app.adapters.ai_recovery.bedrock_nova",
        "app.workers.conversion_lambda",
    ],
)
def test_public_module_can_be_imported_first(module: str) -> None:
    _run_in_fresh_process(f"import importlib; importlib.import_module({module!r})")


@pytest.mark.parametrize(
    "module",
    ["app.application.parsers.csv", "app.application.conversion.identity", "app.application.ofx_identity"],
)
def test_leaf_import_does_not_initialize_unrelated_services(module: str) -> None:
    _run_in_fresh_process(
        f"import importlib, sys; importlib.import_module({module!r}); "
        "forbidden = {'app.application.pdf_parser', "
        "'app.application.conversion.document_conversion_pipeline', "
        "'app.application.conversion.postgres_conversion_batch_repository', "
        "'app.application.conversion.sqs_conversion_queue'}; "
        "assert not forbidden.intersection(sys.modules), forbidden.intersection(sys.modules)"
    )


@pytest.mark.parametrize("legacy,token", [(None, None), ("synthetic-worker", "synthetic-a"), (None, "synthetic-api")])
def test_fitid_is_an_isolated_reproducible_leaf(legacy, token, monkeypatch):
    for name, value in (("OFX_FITID_SECRET", legacy), ("ACCESS_CONTROL_TOKEN_SECRET", token)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    _run_in_fresh_process("""
import sys
from app.application.ofx_identity import FitIdScope, build_stable_fit_id
from app.application.models import NormalizedTransaction
from decimal import Decimal
forbidden = ('app.adapters', 'app.dependencies', 'app.workers', 'app.application.access_control',
             'app.application.storage', 'app.application.auth', 'boto3', 'fastapi', 'psycopg')
row = NormalizedTransaction('2026-11-06', 'A & B - 01', Decimal('90071992547409.93'), 'inflow')
scope = FitIdScope('CCACCTFROM', account_number='Ω|00', fid='055', currency='EUR')
assert build_stable_fit_id(row, scope=scope) == 'f1a2b52edf5ddfba1661c5695fd2a983'
assert not [m for m in sys.modules if m.startswith(forbidden)]
""")


def test_package_exports_keep_the_existing_class_identity() -> None:
    _run_in_fresh_process(
        "from app.application.parsers import ParsingService; "
        "from app.application.parsers.service import ParsingService as ConcreteParser; "
        "from app.application.conversion import ConversionJob, UploadedDocument; "
        "from app.application.conversion.conversion_job import ConversionJob as ConcreteJob; "
        "from app.application.conversion.uploaded_document import UploadedDocument as ConcreteDocument; "
        "assert ParsingService is ConcreteParser; "
        "assert ConversionJob is ConcreteJob; "
        "assert UploadedDocument is ConcreteDocument"
    )
