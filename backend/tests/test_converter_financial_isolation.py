"""Converter storage is retained but never acts as financial acceptance."""
from datetime import date

import pytest

from app.application.document_work import DocumentWork
from app.application.errors import AnalysisNotFoundError
from app.application.financial_center import FinancialCenterService
from app.application.financial_incorporations import FinancialIncorporations
from app.application.pro_fiscal_service import ProFiscalService
from tests.test_canonical_movements_postgres import DSN, enroll
from tests.test_canonical_pro import database as paid_database
from tests.test_canonical_pro import enable
from tests.test_financial_preparation_postgres import prepare, review

pytestmark = pytest.mark.skipif(not DSN, reason="Requires disposable local PostgreSQL")


@pytest.fixture
def database(tmp_path):
    for value in paid_database.__wrapped__(tmp_path):
        with value[0]._connect() as conn:
            conn.execute(f"UPDATE {value[0].p}conversion_jobs SET product='pro' WHERE job_id=%s", (value[1].job_id,))
        yield value


@pytest.mark.parametrize("adopted", [False, True])
def test_converter_with_client_never_changes_financial_reads(database, adopted):
    repo, scope, *_ = database
    if adopted:
        enroll(database)
        enable(database)
        with repo._connect() as conn:
            conn.execute(f"UPDATE {repo.p}canonical_analyses SET ui_enabled=TRUE")
    result = FinancialCenterService(repo).month(scope.actor_id, scope.client_id, month=date(2026, 4, 1))
    assert result["movements"] == []
    assert result["reports"] == []
    assert result["legacy_sources"] == 0
    assert result["unavailable_sources"] == 0
    # The conversion remains available, including its existing review when adopted.
    assert database[4].get(scope.job_id).result is not None
    if adopted:
        assert repo.read(scope)["preview_transactions"]
        with pytest.raises(AnalysisNotFoundError):
            FinancialIncorporations(repo).preview(scope.actor_id, [scope.analysis_id])


def test_same_file_in_converter_cannot_reuse_or_edit_an_accepted_import(database, tmp_path):
    import json
    from dataclasses import replace

    from app.application.canonical_pro import CanonicalCompletion
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_financial_center import add_document

    repo = database[0]
    imported, _ = prepare(database)
    review(repo, imported)
    api = FinancialIncorporations(repo)
    preview = api.preview(imported.actor_id, [imported.analysis_id])
    api.confirm(imported.actor_id, preview["token"], "accepted-original")
    with repo._connect() as conn:
        conn.execute(f"""INSERT INTO {repo.p}canonical_pro_cohorts
            (organization_id,ingestion_enabled,read_enabled,edit_enabled,ui_enabled)
            VALUES (%s,TRUE,TRUE,TRUE,TRUE)""", (imported.organization_id,))
    storage = TempAnalysisStorage(tmp_path / "converter")
    path = storage.root_dir / "an_convertercopy" / "analysis.json"
    path.parent.mkdir()
    path.write_text(json.dumps({**database[2], "analysis_id": "an_convertercopy"}), encoding="utf-8")
    converted, _ = add_document(database, suffix="convertercopy", digest="a" * 64,
                                completion=CanonicalCompletion(repo, storage))
    assert converted.result.analysis_id == "an_convertercopy"
    converter = replace(imported, job_id=converted.job.job_id, analysis_id=converted.result.analysis_id)
    repo.apply(converter, [{"row_id": "stable", "date": "2026-04-01", "description": "Converter only", "credit": 99}],
               expected_version=1, operation_id="edit-converter", channel="pro")
    result = FinancialCenterService(repo).month(imported.actor_id, imported.client_id)
    assert len(result["movements"]) == 1
    assert result["movements"][0]["amount"] == "10.00"


def test_converter_does_not_register_clients_or_accounts_from_extracted_identity(database, tmp_path):
    from app.application.canonical_pro import CanonicalCompletion
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_financial_center import add_document

    repo, scope, _, _, _, organization = database
    before = organization.catalog(scope.actor_id)
    with repo._connect() as conn:
        conn.execute(f"""INSERT INTO {repo.p}canonical_pro_cohorts
            (organization_id,ingestion_enabled,read_enabled,edit_enabled,ui_enabled)
            VALUES (%s,TRUE,TRUE,TRUE,TRUE)""", (scope.organization_id,))
    converted, _ = add_document(database, suffix="standalone", context=False,
        source={"holder_name": "New company", "holder_tax_id": "12345678000190", "confidence": "strong",
                "bank_code": "341", "branch": "1234", "account_number": "56789"},
        completion=CanonicalCompletion(repo, TempAnalysisStorage(tmp_path / "standalone")))
    assert converted.result is not None
    assert organization.catalog(scope.actor_id) == before
    with repo._connect() as conn:
        assert conn.execute(f"SELECT count(*) AS n FROM {repo.p}canonical_analyses").fetchone()["n"] == 0


def test_only_explicit_send_contributes_and_converter_does_not_block_send(database):
    repo, converter, *_ = database
    enroll(database)
    enable(database)
    imported, account = prepare(database)
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}canonical_analyses SET ui_enabled=TRUE WHERE analysis_id=%s", (converter.analysis_id,))
        conn.execute(f"UPDATE {repo.p}bank_movements SET account_id=%s WHERE analysis_id=%s", (account, converter.analysis_id))
    assert {d["analysis_id"] for d in DocumentWork(repo).list(imported.actor_id)["items"]} == {imported.analysis_id}
    service = FinancialCenterService(repo)
    assert service.month(imported.actor_id, imported.client_id)["movements"] == []
    review(repo, imported)
    api = FinancialIncorporations(repo)
    preview = api.preview(imported.actor_id, [imported.analysis_id])
    assert preview["can_confirm"], preview
    repo.apply(converter, [{"row_id": "stable", "date": "2026-04-01", "description": "Converter draft", "credit": 99}],
               expected_version=1, operation_id="edit-before-send", channel="pro")
    api.confirm(imported.actor_id, preview["token"], "send-explicit-only")
    result = service.month(imported.actor_id, imported.client_id, month=date(2026, 4, 1))
    assert len(result["movements"]) == 1
    assert result["movements"][0]["source"]["analysis_id"] == imported.analysis_id
    assert not result["movements"][0]["possible_duplicate"]
    # Exercise the deployed HTTP boundary as well as the repository projection.
    from app.dependencies import get_access_control_service
    from app.main import app
    from app.routers.financial_center import financial_service
    from tests.http_runtime import LoopbackClient
    from tests.test_convert_edits_http_real_api import _run_http_server

    def configure(_):
        app.dependency_overrides[get_access_control_service] = lambda: repo.test_access
        app.dependency_overrides[financial_service] = lambda: service

    with _run_http_server(configure) as base, LoopbackClient(base_url=base, timeout=30) as client:
        path = f"/api/pro/financial-center/clients/{imported.client_id}?month=2026-04"
        assert client.get(path).status_code == 401
        client.headers["Authorization"] = f"Bearer {repo.test_user.token}"
        response = client.get(path)
        assert response.status_code == 200
        assert [row["source"]["analysis_id"] for row in response.json()["movements"]] == [imported.analysis_id]
        assert client.get(path + "&account=unowned-account").status_code == 404
    fiscal = ProFiscalService(repo)
    assert len(fiscal.workspace(imported.actor_id, imported.client_id, month="2026-04")["movements"]) == 1
    converter_movement = repo.read(converter)["movement_ids"]["stable"]
    with pytest.raises(AnalysisNotFoundError):
        fiscal.classify(converter.actor_id, converter.client_id, converter_movement,
                        category="operating_receipt", movement_version=1, expected_version=0, operation_id="converter")
    from uuid import uuid4

    from tests.test_pro_fiscal_documents import ISSUER
    from tests.test_pro_fiscal_service import insert_note

    note = insert_note(fiscal, imported)
    with repo._connect() as conn:
        conn.execute(f"UPDATE {repo.p}pro_clients SET tax_id=%s WHERE id=%s", (ISSUER, imported.client_id))
        conn.execute(f"""INSERT INTO {repo.p}pro_fiscal_links
            (id,organization_id,client_id,document_id,movement_id,amount,document_version,movement_version,state,actor_id)
            VALUES (%s,%s,%s,%s,%s,10,1,1,'confirmed',%s)""",
            (uuid4(), imported.organization_id, imported.client_id, note, converter_movement, imported.actor_id))
    assert fiscal.workspace(imported.actor_id, imported.client_id, month="2026-04")["links"] == []
    # An old converter association cannot reserve the accepted import's invoice.
    accepted_movement = result["movements"][0]
    fiscal.link(imported.actor_id, imported.client_id, note, accepted_movement["id"], amount="10.00",
                document_version=1, movement_version=accepted_movement["version"], operation_id="link-accepted")
    assert len(fiscal.workspace(imported.actor_id, imported.client_id, month="2026-04")["links"]) == 1
