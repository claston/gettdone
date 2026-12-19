"""EXP-032. Independent account expectations from the synthetic headers."""
import json
import re
from dataclasses import asdict

import pytest

from app.application.bank_association import check_destination, common_identity
from app.application.errors import InvalidFileContentError
from app.application.ofx_evidence import diagnose_ofx
from app.application.ofx_writer import build_ofx_statement
from app.application.parsers.pdf.ofx_evidence import _header_facts
from app.application.statement_account_export import account_groups, statement_scopes
from app.application.storage_service import TempAnalysisStorage
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.fixtures.recovery_acceptance import bradesco_monthly_native
from tests.test_export_artifact_service import _build_snapshot
from tests.test_grouped_balance_controls import ORIGINAL, analyze, variant
from tests.test_multi_period_statements import bb_month, pdf
from tests.test_oct26_recovery import caixa_empty_lines
from tests.test_oct28_late_statement_recovery import bradesco_reordered_period
from tests.test_oct28_new_statement_failures import brb_lot_statement
from tests.test_ofx_accounts import analyze as reimport
from tests.test_ofx_accounts import fields
from tests.test_review_balances import review
from tests.test_statement_account_blocks import account_page
from tests.test_wise_statements import wise_lines


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def save(root, data):
    TempAnalysisStorage(root).save_analysis(data)
    return TempAnalysisStorage(root).get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")


@pytest.mark.parametrize("mismatch", [False, True])
def test_reordered_bradesco(tmp_path, mismatch):
    data = analyze(bradesco_reordered_period(mismatch=mismatch))
    assert [r.amount for r in data.report_transactions] == [50, -20]
    assert (data.bank_code, data.bank_branch, data.account_number) == ("237", "1234", "123456-7")
    diag, = diagnose_ofx(asdict(data))
    assert diag.value("bank_branch") == "1234" and diag.value("account_number") == "123456-7"
    assert ("rejected_control" in diag.warnings) == mismatch
    text = save(tmp_path, data)
    assert fields(text, "BRANCHID") == ["1234"] and fields(text, "ACCTID") == ["1234567"]
    assert fields(text, "TRNAMT") == ["50.00", "-20.00"]


@pytest.mark.parametrize("source,branch,account", [
    (bradesco_monthly_native(), "1234", "123456-7"),
    (brb_lot_statement(rotated=True), "0001", "12345.6"),
    (generate_native_text_pdf((wise_lines(empty=True),)), None, "12345678"),
    (generate_native_text_pdf((wise_lines("USD"),)), None, "12345678"),
    (variant(replace={"00001234-5": "A-001x"}), "0001", "A-001x"),
], ids=["wrapped", "rotated", "wise-empty", "wise-usd", "opaque"])
def test_recovered_header_reaches_bytes(tmp_path, source, branch, account):
    data = analyze(source)
    assert (data.bank_branch, data.account_number) == (branch, account)
    text = save(tmp_path, data)
    if branch:
        assert fields(text, "BRANCHID") == [branch]
    expected = account if account == "A-001x" else re.sub(r"[.-]", "", account)
    assert fields(text, "ACCTID") == [expected]
    for cycle in range(3 if data.report_transactions else 0):
        previous = text
        text = save(tmp_path / str(cycle), reimport(text.encode("cp1252")))
        for tag in ("FITID", "ACCTID", "BRANCHID", "TRNAMT", "DTPOSTED"):
            assert fields(text, tag) == fields(previous, tag)


def test_explicit_unknown_owner_beats_layout(tmp_path):
    data = analyze(generate_native_text_pdf(([
        "Extrato de Conta Corrente BANCO TESTE", "Data Histórico Valor Saldo",
        "31/08/2026 SALDO ANTERIOR 100,00 C", "01/09/2026 PIX RECEBIDO 50,00 C 150,00 C",
        "02/09/2026 PIX ENVIADO 20,00 D 130,00 C"],)))
    assert data.bank_name == "BANCO TESTE" and data.bank_code is None
    assert fields(save(tmp_path, data), "BANKID") == ["000"]


def test_inactive_caixa_keeps_operation_out_of_account(tmp_path):
    data = analyze(generate_native_text_pdf((caixa_empty_lines(),)))
    d, = diagnose_ofx(asdict(data))
    assert d.value("bank_branch") == data.bank_branch == "1234"
    assert d.value("account_number") == data.account_number == "000000012345-6"
    assert fields(save(tmp_path, data), "ACCTID") == ["0000000123456"]


@pytest.mark.parametrize("source", [
    ORIGINAL, generate_native_text_pdf((wise_lines(empty=True),)),
    pdf([bb_month(1)[0].replace("31/01/2025 S A L D O", "29/01/2025 S A L D O")]),
], ids=["01", "05", "20"])
@pytest.mark.parametrize("edit", [False, True])
def test_destination_change_is_atomic(tmp_path, source, edit):
    data = analyze(source)
    save(tmp_path, data)
    root = tmp_path / data.analysis_id
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    storage = TempAnalysisStorage(tmp_path)
    with pytest.raises(InvalidFileContentError, match="conta"):
        if edit:
            storage.apply_convert_edits(data.analysis_id, [], account_number="0099", closing_balance=0)
        else:
            storage.get_convert_report_path(data.analysis_id, "ofx", account_number="0099")
    assert {p.name: p.read_bytes() for p in root.iterdir()} == before


def test_complement_keeps_zero_and_document_origin(tmp_path):
    data = analyze(variant("-335,00", "0,00"))
    save(tmp_path, data)
    path = TempAnalysisStorage(tmp_path).get_convert_report_path(
        data.analysis_id, "ofx", bank_code="033", account_number="000012345")
    text = path.read_text(encoding="cp1252")
    assert fields(text, "BALAMT") == ["0.00"] and fields(text, "BANKID") == ["033"]
    d, = diagnose_ofx(json.loads((path.parent / "analysis.json").read_bytes()))
    assert d.ledger_eligible and d.fields["bank_code"].origin == "manual"
    assert d.original["account_number"].value == "00001234-5"


@pytest.mark.parametrize("edit", [False, True])
def test_issuer_ambiguity_allows_independent_branch_but_not_a_new_bank(tmp_path, edit):
    data = _build_snapshot()
    data.layout_inference_name = "caixa_app_extrato_ocr_sem_cabecalho_v1"
    data.pdf_processing_metrics = {"statement_issuer_source": "conflicting_header"}
    data.account_number = "000123-4"
    data.closing_balance = 0
    data.original_closing_reference = {"amount": 0, "date": "2026-04-02"}
    assert fields(save(tmp_path, data), "BANKID") == ["000"]
    root = tmp_path / data.analysis_id

    def adjust(**settings):
        storage = TempAnalysisStorage(tmp_path)
        if edit:
            storage.apply_convert_edits(data.analysis_id, [], **settings)
        else:
            storage.get_convert_report_path(data.analysis_id, "ofx", **settings)

    adjust(bank_branch="0012-X", account_number="0001234")
    stored = json.loads((root / "analysis.json").read_bytes())
    assert stored["bank_code"] is None and stored.get("convert_bank_code") is None
    assert stored["account_number"] == "000123-4"
    text = (root / "converted.ofx").read_text(encoding="cp1252")
    assert fields(text, "BANKID") == ["000"] and fields(text, "BRANCHID") == ["0012-X"]
    assert fields(text, "ACCTID") == ["0001234"]
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    for change in ({"bank_code": "033"}, {"bank_branch": "0012-x"}, {"account_number": "1234"},
                   {"bank_branch": "0012-X", "bank_code": "104", "closing_balance": 0}):
        with pytest.raises(InvalidFileContentError, match="conta"):
            adjust(**change)
        assert {p.name: p.read_bytes() for p in root.iterdir()} == before


@pytest.mark.parametrize("binding", [
    {"closing_balance": 0}, {"opening_balance": 0}, {"convert_closing_balance": 0},
    {"_review_balance_source": {"closing": 0}},
    {"convert_account_number": "000123-4"},
    {"original_closing_reference": {"date": "2026-04-02", "amount": 0}},
    {"document_parts": [{"period": {"start_date": "2026-04-01", "end_date": "2026-04-30"}}]},
    {"document_parts": [{"balance_controls": [{"kind": "closing", "amount": 0}]}]},
    {"ofx_evidence": {"version": 1, "blocks": {"a": {"period": ["2026-04-01", "2026-04-30"]}}}},
    {"ofx_evidence": {"version": 1, "blocks": {"a": {"closing_observed": True}}}},
    {"account_number": "000123-4"}, {"bank_branch": "0012"},
])
def test_conflicting_issuer_cannot_reassign_source_even_with_partial_evidence(binding):
    content = {"file_type": "pdf", "pdf_processing_metrics": {"statement_issuer_source": "conflicting_footer"},
               **binding}
    check_destination(content, {"bank_branch": "0012"})
    with pytest.raises(InvalidFileContentError, match="conta"):
        check_destination(content, {"bank_code": "033"})


def test_unbound_manual_bank_is_not_replaced_on_reopen(tmp_path):
    data = _build_snapshot()
    data.pdf_processing_metrics = {"statement_issuer_source": "conflicting_header"}
    data.layout_inference_name = "caixa_app_extrato_ocr_sem_cabecalho_v1"
    save(tmp_path, data)
    with pytest.raises(InvalidFileContentError, match="conta"):
        TempAnalysisStorage(tmp_path).apply_convert_edits(data.analysis_id, [], bank_code="033", closing_balance=0)
    with pytest.raises(InvalidFileContentError, match="conta"):
        TempAnalysisStorage(tmp_path).get_convert_report_path(data.analysis_id, "ofx", bank_code="033",
                                                              account_number="00123-4")
    TempAnalysisStorage(tmp_path).apply_convert_edits(data.analysis_id, [], bank_code="033")
    storage = TempAnalysisStorage(tmp_path)
    path = storage.get_convert_report_path(data.analysis_id, "ofx", bank_branch="0012")
    before = path.read_bytes()
    assert fields(before.decode("cp1252"), "BANKID") == ["033"]
    with pytest.raises(InvalidFileContentError, match="conta"):
        storage.apply_convert_edits(data.analysis_id, [], bank_code="104")
    assert path.read_bytes() == before


def test_unrelated_excluded_part_cannot_bind_an_unknown_issuer():
    content = {"file_type": "pdf", "pdf_processing_metrics": {"statement_issuer_source": "conflicting_header"},
               "document_parts": [{"included_in_statement": False, "closing_balance": 750}]}
    check_destination(content, {"bank_code": "033"})


def test_only_documented_correction_can_supersede_a_wrong_stored_identifier():
    content = {"file_type": "pdf", "account_number": "1234", "convert_account_number": "9999",
               "ofx_evidence": {"version": 1, "blocks": {"a": {"account_number": "001234-5"}}}}
    check_destination(content, {"account_number": "0012345"})
    for settings in ({"bank_branch": "0001"}, {"account_number": "1234"}, {"account_number": "9999"}):
        with pytest.raises(InvalidFileContentError, match="conta"):
            check_destination(content, settings)
    content["ofx_evidence"]["blocks"]["b"] = {"account_number": "00999-1"}
    with pytest.raises(InvalidFileContentError, match="conta"):
        check_destination(content, {"account_number": "0012345"})


@pytest.mark.parametrize("pro", [False, True])
@pytest.mark.real_http
def test_free_and_pro_reopen_same_bradesco(tmp_path, pro):
    with review(tmp_path, bradesco_reordered_period(), pro) as (analysis, edit, export, reopen):
        assert (analysis["bank_branch"], analysis["account_number"]) == ("1234", "123456-7")
        before = export("ofx")
        assert before["ACCTID"] == ["1234567"]
        assert [float(r["amount"]) for r in export("csv")] == [50, -20]
        assert [r[2:4] for r in export("xlsx")["Conversao"][1:]] == [(50, None), (None, 20)]
        edit([], bank_branch="1234", account_number="1234567")
        assert reopen()["account_number"] == "123456-7"
        assert export("ofx") == before


def test_conflicting_or_incomplete_pair_does_not_publish_wrong_account(tmp_path):
    for header in ("Ag: | CC: 1234 | Entre", "Ag: | CC: 1234 123456-7 | Agência | Conta 9876 | 123456-7"):
        facts = _header_facts([header], None, scoped=False)
        assert "account_number" in facts["conflicts"] and "account_number" not in facts
    data = analyze(ORIGINAL)
    data.ofx_evidence["blocks"]["statement-1"]["conflicts"] = ["account_number"]
    with pytest.raises(InvalidFileContentError, match="conflitantes"):
        save(tmp_path, data)
    for fmt in ("csv", "xlsx"):
        assert TempAnalysisStorage(tmp_path).get_convert_report_path(data.analysis_id, fmt).exists()


def test_an_unlabelled_continuation_is_not_a_conflicting_account():
    identity = {"bank_branch": "1234", "account_number": "12345-6"}
    evidence = {"version": 1, "blocks": {"a": identity, "b": {"row_ids": ["t2"]}}}
    assert common_identity(evidence) == (identity, set())
    evidence["blocks"]["b"]["account_number"] = "12345-7"
    assert "account_number" in common_identity(evidence)[1]
    evidence["blocks"] = {"a": {"bank_branch": "1234"}, "b": {"account_number": "12345-6"}}
    assert common_identity(evidence) == ({}, set(identity))


def test_labels_preserve_opaque_values_and_exclude_counterparty():
    text = ("Agência: 0012-X Conta: 000aB-9\nData Histórico Valor\n"
            "01/01/2026 PIX\nAgência: 9999 Conta: 99999-9\nDocumento 3333")
    facts = _header_facts([text], None, scoped=False)
    assert facts == {"bank_branch": "0012-X", "account_number": "000aB-9"}
    assert not _header_facts(["Agência: 0001\nConvênio: 4321\nDocumento: 5555\nCartão: 8888"],
                             None, scoped=False).get("account_number")


def test_legal_footer_requires_matching_layout_exact_name_and_pagination():
    layout = "mercado_pago_extrato_periodo_al_v1"
    name = "Mercado Pago Instituição de Pagamento Ltda."
    text = f"Extrato de conta\nData Histórico Valor\n01/07/2026 PIX 10,00\n{name}\n1/1"
    facts = _header_facts([text], layout, scoped=False)
    assert facts["bank_code"] == "323" and facts["bank_code_source"] == "footer"
    for modified, profile in ((text, None), (text.replace(name, "PIX " + name), layout), (text[:-4], layout)):
        assert "bank_code" not in _header_facts([modified], profile, scoped=False)


def test_savings_opaque_dv_and_limits(tmp_path):
    data = analyze(variant(replace={"00001234-5": "000aB-9"}))
    data.ofx_evidence["blocks"]["statement-1"]["account_type"] = "SAVINGS"
    text = save(tmp_path, data)
    assert fields(text, "ACCTTYPE") == ["SAVINGS"] and fields(text, "ACCTID") == ["000aB-9"]
    assert fields(save(tmp_path / "again", reimport(text.encode("cp1252"))), "FITID") == fields(text, "FITID")
    assert "<ACCTID>00A&amp;x" in build_ofx_statement([], account_number="00A&x")
    with pytest.raises(InvalidFileContentError, match="conta"):
        build_ofx_statement([], account_number="0" * 22 + "X")


@pytest.mark.parametrize("change", [{"bank_branch": "1234"}, {"bank_code": "237"}, {"account_number": "12345"}])
def test_bank_branch_and_leading_zero_are_binding(tmp_path, change):
    data = analyze(ORIGINAL)
    save(tmp_path, data)
    storage = TempAnalysisStorage(tmp_path)
    storage.apply_convert_edits(data.analysis_id, [], bank_code="033")
    with pytest.raises(InvalidFileContentError, match="conta"):
        storage.get_convert_report_path(data.analysis_id, "ofx", **change)


def test_identical_movements_and_balances_keep_their_account_after_permutation(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_MULTI_ACCOUNT_ENABLED", "true")
    a = account_page()
    b = account_page(account="98765-4", branch="0039")
    original = {}
    for index, pages in enumerate(([a, b, a], [b, a, a])):
        root = tmp_path / str(index)
        data = analyze(positioned_pdf(pages))
        text = save(root, data)

        def by_branch(ofx, branch):
            return [s for s in re.findall(r"<STMTRS>(.*?)</STMTRS>", ofx, re.S) if fields(s, "BRANCHID") == [branch]]

        assert len(set(fields(text, "FITID"))) == 6
        current = {branch: by_branch(text, branch) for branch in ("0017", "0039")}
        assert len(current["0017"]) == 2 and len(current["0039"]) == 1
        if index:
            assert current == original
        original = current
        row = next(r for r in data.preview_transactions if r.statement_account["bank_branch"] == "0017")
        for action in ("delete", "restore"):
            storage = TempAnalysisStorage(root)
            storage.apply_convert_edits(data.analysis_id, [dict(action=action, row_id=row.transaction_id,
                                        date=row.date, description=row.description, credit=50)])
            revised = storage.get_convert_report_path(data.analysis_id, "ofx").read_text(encoding="cp1252")
            assert by_branch(revised, "0039") == current["0039"]
            assert fields(revised, "BALAMT") == ["130.00"] * 3
            assert len(fields(revised, "FITID")) == (5 if action == "delete" else 6)
        assert fields(revised, "FITID") == fields(text, "FITID")


@pytest.mark.parametrize("field,value", [("block_id", "unknown"), ("closing_balance", 500), ("period_end", "2026-12-31")])
def test_first_row_cannot_rebind_block_controls(monkeypatch, field, value):
    monkeypatch.setenv("PDF_MULTI_ACCOUNT_ENABLED", "true")
    data = analyze(positioned_pdf([account_page(), account_page(account="98765-4", branch="0039")]))
    for row in data.report_transactions[:2]:
        row.statement_account = dict(row.statement_account, **{field: value})
    with pytest.raises(InvalidFileContentError):
        account_groups(data.report_transactions, statement_scopes(data.document_parts))


def test_two_distinct_owners_cannot_share_one_ofx_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_MULTI_ACCOUNT_ENABLED", "true")
    data = analyze(positioned_pdf([account_page(), account_page(account="98765-4")]))
    for scope in [data.document_parts[1]["statement_account"], *(r.statement_account for r in data.report_transactions[2:])]:
        scope["account_number"] = "123456"
    with pytest.raises(InvalidFileContentError, match="mesma identificação"):
        save(tmp_path, data)
    assert (tmp_path / data.analysis_id / "converted.csv").exists()
