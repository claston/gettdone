"""Occurrence identity before review, including persisted and positional documents."""
import json
from copy import deepcopy
from itertools import permutations

import pytest

from app.application.conversion.result_persistence import persist_conversion_result
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import AnalysisEditConflictError, InvalidFileContentError
from app.application.review_commands import ReviewCommandService
from app.application.storage_service import TempAnalysisStorage
from tests.ocr_conversion_http_helpers import public_client
from tests.test_ofx_accounts import SAMPLE, matrix
from tests.test_ofx_corrections import OWNER
from tests.test_review_command_service import document

PREVIEW = "preview_transactions"
REPORT = "report_transactions"
CHANGE = {"date": "2026-04-02", "description": "Corrigido", "debit": 2.75}


def repeated():
    content = document()
    original = content[PREVIEW][0]
    rows = [dict(original, transaction_id=key, source_sequence=i, running_balance=100 + 10 * i)
            for i, key in enumerate(("first", "second", "third"), 1)]
    content.update(preview_transactions=rows, report_transactions=deepcopy(rows),
                   transactions_total=3, total_inflows=30, net_total=30, closing_balance=130)
    return content


def refused(content, edits):
    before = deepcopy(content)
    with pytest.raises(InvalidFileContentError, match="lançamento"):
        ReviewCommandService().apply(content, edits, operation_id="rejected")
    assert content == before


def test_joint_permutations_keep_the_selected_copy_and_unilateral_ones_fail():
    # MI-01/02/03/07. Identical values, date and history. Include swaps and cycles.
    for order in permutations(range(3)):
        content = repeated()
        content[REPORT] = [content[REPORT][i] for i in order]
        edit = {"row_id": "second", **CHANGE}
        if order != (0, 1, 2):
            assert ReviewCommandService().apply(content, []).unchanged
            refused(content, [edit])
        content[PREVIEW] = [content[PREVIEW][i] for i in order]
        ReviewCommandService().apply(content, [edit])
        for side in (PREVIEW, REPORT):
            assert {r["transaction_id"]: (r["source_sequence"], r["date"], r["description"], r["amount"])
                    for r in content[side]} == {
                "first": (1, "2026-04-01", "Original", 10),
                "second": (2, "2026-04-02", "Corrigido", -2.75),
                "third": (3, "2026-04-01", "Original", 10),
            }


@pytest.mark.parametrize("change", [
    {"transaction_id": None}, {"transaction_id": "first"}, {"source_sequence": 1}, {"source_subsequence": 1},
    {"source_page": 2}, {"source_line": 8}, {"statement_account": {"block_id": "other"}},
    {"source_regions": [{"page": 1, "left": 0, "top": 0, "width": 0.5, "height": 0.1}]},
    {"document_number": "007"}, {"document_reference_type": "CHECKNUM"},
    {"is_deleted": True}, {"amount": -10}, {"date": "2026-04-02"}, {"description": "Outro"},
])
def test_inconsistent_occurrence_rejects_the_entire_batch(change):
    content = repeated()
    content[REPORT][1].update(change)
    refused(content, [{"action": "delete", "row_id": "first"}, {"row_id": "second", **CHANGE}])


@pytest.mark.parametrize("action", ["annotate", "restore", "insert", "delete", "update"])
def test_duplicate_stable_id_is_ambiguous_even_when_both_projections_agree(action):
    content = repeated()
    for side in (PREVIEW, REPORT):
        content[side][2]["transaction_id"] = "first"
    refused(content, [{"row_id": "first", "action": action, "review_regions": [], **CHANGE}])


@pytest.mark.parametrize("broken", [[], [None], [None, None, None]])
def test_incomplete_report_cannot_be_replaced_by_the_preview(broken):
    content = repeated()
    content[REPORT] = broken
    refused(content, [{"row_id": "first", **CHANGE}])


def test_legacy_position_requires_the_same_pre_edit_evidence():
    content = repeated()
    for side in (PREVIEW, REPORT):
        for i, row in enumerate(content[side]):
            row.pop("transaction_id")
            row.pop("source_sequence")
            row["source_line"] = i + 1
    edit = {"row_id": "row_2", "action": "delete"}
    content[REPORT].reverse()
    refused(content, [edit])
    content[REPORT].reverse()
    for report in (content[REPORT], None):
        old = deepcopy(content)
        old[REPORT] = report
        ReviewCommandService().apply(old, [edit])
        for side in (PREVIEW, REPORT):
            assert [r["source_line"] for r in old[side] if not r["is_deleted"]] == [1, 3]


def test_repeated_delete_restore_preserves_other_copies_and_rejects_id_only_swap():
    content = repeated()
    service = ReviewCommandService()
    delete = {"row_id": "second", "action": "delete"}
    for side in (PREVIEW, REPORT):
        for row in content[side]:
            row.pop("source_sequence")
    swapped = deepcopy(content)
    swapped[REPORT][0]["transaction_id"], swapped[REPORT][1]["transaction_id"] = "second", "first"
    refused(swapped, [delete])
    service.apply(content, [delete])
    for side in (PREVIEW, REPORT):
        assert [r["transaction_id"] for r in content[side] if not r["is_deleted"]] == ["first", "third"]
    service.apply(content, [{"row_id": "second", "action": "restore", "date": "2026-04-01",
                             "description": "Original", "credit": 10}])
    for side in (PREVIEW, REPORT):
        assert [r["transaction_id"] for r in content[side] if not r["is_deleted"]] == ["first", "second", "third"]


def test_invalid_preview_cannot_supply_a_position():
    content = repeated()
    content[PREVIEW] = None
    refused(content, [{"row_id": "first", **CHANGE}])


def test_insert_then_edit_uses_the_new_positions_in_the_same_batch():
    content = repeated()
    ReviewCommandService().apply(content, [
        {"action": "insert", "transaction_id": "manual", "insert_position": 1,
         "anchor_transaction_id": "first", **CHANGE},
        {"row_id": "manual", "action": "delete"}, {"row_id": "second", **CHANGE},
    ])
    for side in (PREVIEW, REPORT):
        assert [(r["transaction_id"], r["amount"], r["is_deleted"]) for r in content[side]] == [
            ("first", 10, False), ("manual", -2.75, True), ("second", -2.75, False), ("third", 10, False),
        ]


def test_positional_alias_cannot_select_a_different_stable_id():
    content = repeated()
    for side in (PREVIEW, REPORT):
        content[side][2]["transaction_id"] = "row_1"
    refused(content, [{"row_id": "row_1", "action": "delete"}])


def test_indistinguishable_legacy_copies_without_origin_cannot_be_matched_across_lists():
    content = repeated()
    for side in (PREVIEW, REPORT):
        for row in content[side]:
            row.update(transaction_id=None, source_sequence=None, running_balance=None)
    refused(content, [{"row_id": "row_1", "action": "delete"}])


@pytest.mark.parametrize("reverse", [False, True])
def test_edit_delete_restore_across_reopens_isolated_by_account(tmp_path, reverse):
    # MI-04/05/06. Same native FITID, date, history and amount in two accounts.
    result = build_default_conversion_pipeline().run(filename="a.ofx", raw_bytes=SAMPLE, analysis_id="an_accounts")
    data = result.analysis_data
    target, other = data.preview_transactions
    if reverse:
        data.preview_transactions.reverse()
        data.report_transactions.reverse()
    key = data.analysis_id
    persist_conversion_result(storage=TempAnalysisStorage(root_dir=tmp_path), pipeline_result=result)

    def read():
        return json.loads((tmp_path / key / "analysis.json").read_bytes())

    def apply(edit, amount, deleted=False):
        storage = TempAnalysisStorage(root_dir=tmp_path)
        storage.apply_convert_edits(key, [{"row_id": target.transaction_id, **edit}])
        saved = read()
        for side in (PREVIEW, REPORT):
            assert {r["transaction_id"]: (r["statement_account"]["account_number"], r["amount"], r["is_deleted"])
                    for r in saved[side]} == {
                target.transaction_id: ("12345", amount, deleted), other.transaction_id: ("67890", -9.90, False),
            }

    initial = read()
    apply({"action": "delete"}, -9.90, True)
    with pytest.raises(AnalysisEditConflictError):
        TempAnalysisStorage(root_dir=tmp_path).apply_convert_edits(
            key, [{"row_id": other.transaction_id, "action": "delete"}], expected_updated_at=initial["updated_at"])
    apply({"date": target.date, "description": "Outra tarifa", "debit": 11}, -11)
    apply({"action": "restore", "date": target.date, "description": target.description, "debit": 9.90}, -9.90)
    text = TempAnalysisStorage(root_dir=tmp_path).get_convert_report_path(key, "ofx").read_text(encoding="cp1252")
    assert sorted((account, values) for account, values, _ in matrix(text)) == [(["12345"], [-990]), (["67890"], [-990])]


@pytest.mark.real_http
@pytest.mark.parametrize("side", [PREVIEW, REPORT])
def test_unilateral_swap_preserves_metadata_and_all_downloads_on_refusal(tmp_path, side):
    # J01 / MI-08. Inject the mismatch after conversion, before an ordinary HTTP command.
    with public_client(tmp_path) as client:
        response = client.post("/convert", data=OWNER, files={"file": ("a.ofx", SAMPLE, "application/x-ofx")})
        key = response.json()["analysis"]["analysis_id"]
        path = tmp_path / "analyses" / key / "analysis.json"
        content = json.loads(path.read_bytes())
        content[side].reverse()
        path.write_text(json.dumps(content), encoding="utf-8")
        before = path.read_bytes()

        def downloads():
            replies = [client.get(f"/convert-report/{key}", params={**OWNER, "format": fmt})
                       for fmt in ("csv", "xlsx", "ofx")]
            replies.append(client.get(f"/report/{key}", params=OWNER))
            assert all(reply.status_code == 200 for reply in replies)
            return [reply.content for reply in replies]

        published = downloads()
        edit = {"row_id": content[PREVIEW][0]["transaction_id"], "action": "delete"}
        reply = client.post(f"/convert-edits/{key}", params=OWNER, json={"edits": [edit], "operation_id": "swap-001"})
        assert reply.status_code == 400 and "lançamento" in reply.json()["detail"]
        assert path.read_bytes() == before
        assert downloads() == published
