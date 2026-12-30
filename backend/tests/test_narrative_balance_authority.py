"""Independent controls spanning PF30–PF33, with positions and summary dates."""
import pytest

from tests.h3_finance.narratives import ledger
from tests.h3_finance.postings import ledger as postings
from tests.h3_finance.reader import render
from tests.test_review_balances import review
from tests.test_statement_review_parity import convert, fields


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for name in ("TEXTRACT_ENABLED", "PDF_OCR_ENABLED", "AI_RECOVERY_BEDROCK_ENABLED"):
        monkeypatch.setenv(name, "false")


@pytest.mark.parametrize("text", ["SALDO ANTERIOR", "SALDO INICIAL", "SALDO FINAL",
                                  "FAVORECIDO AGÊNCIA 0123 CONTA 765432"])
@pytest.mark.parametrize("owner", [False, True])
def test_group_posting_is_never_a_header(tmp_path, text, owner):
    page, = ledger("narrative", 0).rows
    header = ("Agência: 0421 Conta: 881122",) if owner else ()
    page = (*page[:2], *header, page[2], page[3].replace("04 DE ABRIL DE 2025", text), page[4])
    data, path = convert(tmp_path, render("pdf", (page,)))
    wire = path.read_text("cp1252")
    assert [r.amount for r in data.preview_transactions] == [-36.99, 36.99]
    assert data.opening_balance is data.closing_balance is None
    assert "<LEDGERBAL>" not in wire
    assert fields(wire, "ACCTID") == (["881122"] if owner else ["000000"])
    assert fields(wire, "BRANCHID") == (["0421"] if owner else ["0001"])


def examples(kind):
    if kind == "footer":
        first, _ = ledger(kind, 1).rows
        return ((*first, "Página 1/2"),)
    pages = ledger("memo", int(kind == "split")).rows
    if kind == "partial":
        return ((*pages[0], "Página 1/2"),)
    return tuple(tuple(line.replace("1.682,09", "1.682,10") if "30/04/2025 S A L D O" in line else line
                       for line in page) for page in pages)


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
@pytest.mark.parametrize("kind", ["footer", "partial", "single", "split"])
def test_summary_is_independent_of_coverage_and_daily_positions(tmp_path, pro, kind):
    footer, conflict = kind == "footer", kind in {"single", "split"}
    closing = 1640.90 if footer else 1682.10 if conflict else 1682.09
    reference = "2025-04-11" if footer else "2025-04-30"
    opening = None if footer else 150
    positions = [None] if footer else [None, None, 1682.09]
    with review(tmp_path, render("pdf", examples(kind)), pro) as (initial, save, export, reopen):
        row = initial["preview_transactions"][0]
        cmd = dict(row_id=row["transaction_id"], date=row["date"], description=row["description"],
                   credit=1532.09, document_number=row.get("document_number"))

        def check():
            data = reopen()
            metrics = data["pdf_processing_metrics"]
            assert metrics["export_recommendation"] == "review_recommended"
            assert not metrics["financial_controls_validated"]
            assert bool(metrics["partial_statement"]) == (not conflict)
            assert (data["opening_balance"], data["closing_balance"]) == (opening, closing)
            assert data["original_closing_reference"]["date"] == reference
            assert not data.get("original_opening_inferred_from")
            if conflict:
                assert data["statement_balance_check"]["difference"] == .01
            for key in ("preview_transactions", "report_transactions"):
                assert [r.get("running_balance") for r in data[key]] == positions
            book = export("xlsx")
            assert [r[1] for r in book["Resumo"][1:3]] == [opening, closing]
            assert [r[4] for r in book["Conversao"][1:]] == positions
            ofx = export("ofx")
            assert len(ofx["FITID"]) == len(positions)
            assert ofx["BALAMT"] == [f"{closing:.2f}"]
            assert [d[:8] for d in ofx["DTASOF"]] == [reference.replace("-", "")]
            return ofx

        original = check()
        save([dict(cmd, description="CRÉDITO REVISTO")])
        assert export("ofx")["FITID"][0] != original["FITID"][0]
        save([dict(cmd, action="restore")])
        assert check() == original
        save([dict(cmd, credit=1532.11)])
        assert not reopen()["pdf_processing_metrics"]["financial_controls_validated"]
        save([dict(cmd, action="restore")])
        assert check() == original


@pytest.mark.parametrize("kind,failures", [("intraday", 0), ("cent_conflict", 1)])
def test_unique_order_distinguishes_inference_from_discrepancy(tmp_path, kind, failures):
    data, _ = convert(tmp_path, render("pdf", postings(kind).rows))
    metrics = data.pdf_processing_metrics
    assert metrics["balance_consistency_checked"] == 1
    assert metrics["balance_consistency_failed"] == failures
    assert metrics["export_recommendation"] == "review_recommended"
    assert sum("balance_consistency_failed" in r.warning_types for r in data.preview_transactions) == failures


def test_scheduled_amount_is_not_an_opening(tmp_path):
    page, = ledger("narrative", 0).rows
    page = (*page, "Agendamentos futuros", "Segunda, 14 de abril de 2025",
            "PAGAMENTO REF. SALDO ANTERIOR DÉBITO R$ 7,00")
    data, path = convert(tmp_path, render("pdf", (page,)))
    assert [r.amount for r in data.preview_transactions] == [-36.99, 36.99]
    assert data.opening_balance is data.closing_balance is None
    assert "<LEDGERBAL>" not in path.read_text("cp1252")


@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_summaries_are_not_ordered_by_page_position(tmp_path, reverse):
    page, = ledger("memo", 0).rows
    controls = (page[-1], page[-1].replace("1.682,09", "1.682,10"))
    page = page[:-1] + (controls[::-1] if reverse else controls)
    data, path = convert(tmp_path, render("pdf", (page,)))
    assert data.opening_balance == 150
    assert data.closing_balance is data.original_closing_reference is None
    assert data.pdf_processing_metrics["export_recommendation"] == "review_recommended"
    assert [r.running_balance for r in data.preview_transactions] == [None, None, 1682.09]
    assert "<LEDGERBAL>" not in path.read_text("cp1252")


def test_missing_period_does_not_erase_dated_summary(tmp_path):
    page, = examples("partial")
    page = tuple(line for line in page if not line.startswith("Período:"))
    data, path = convert(tmp_path, render("pdf", (page,)))
    assert data.pdf_processing_metrics["partial_statement"]
    assert not data.pdf_processing_metrics["financial_controls_validated"]
    assert (data.opening_balance, data.closing_balance) == (150, 1682.09)
    assert data.original_closing_reference["date"] == "2025-04-30"
    assert fields(path.read_text("cp1252"), "BALAMT") == ["1682.09"]


def test_rejected_control_is_not_promoted_by_destination_settings(tmp_path):
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_balance_provenance import read

    data, _ = convert(tmp_path, render("pdf", examples("single")))
    store = TempAnalysisStorage(tmp_path)
    _, _, _, balances, saved = read(store, data.analysis_id, bank_code="001")
    assert saved["statement_balance_check"]["difference"] == .01
    assert not balances
    assert saved["original_closing_reference"]["date"] == "2025-04-30"
    first = data.preview_transactions[0]
    command = dict(row_id=first.transaction_id, date=first.date, description=first.description, credit=1532.09)
    for change in (dict(command, description="CRÉDITO REVISTO"), dict(command, action="restore")):
        store.apply_convert_edits(data.analysis_id, [change])
        assert read(store, data.analysis_id)[3] == []
        assert read(store, data.analysis_id, bank_code="001")[3] == []


def test_out_of_period_summary_is_not_a_discrepancy_against_april(tmp_path):
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_balance_provenance import read

    page, = examples("single")
    page = (*page[:-1], page[-1].replace("30/04/2025", "01/05/2025"))
    data, _ = convert(tmp_path, render("pdf", (page,)))
    assert data.closing_balance == 1682.10
    assert data.original_closing_reference["date"] == "2025-05-01"
    assert not data.pdf_processing_metrics["financial_controls_validated"]
    assert data.statement_balance_check is None
    first = data.preview_transactions[0]
    store = TempAnalysisStorage(tmp_path)
    store.apply_convert_edits(data.analysis_id, [dict(row_id=first.transaction_id, date=first.date,
                                                     description=first.description, credit=1532.11)])
    assert not read(store, data.analysis_id)[4].get("statement_balance_check")


@pytest.mark.parametrize("total,partial", [(2, False), (3, True)])
def test_repeated_and_conflicting_pagination_keep_distinct_authority(tmp_path, total, partial):
    first, last = ledger("footer", 1).rows
    page = (*first, "Página 1/2", f"Página 1/{total}")
    data, _ = convert(tmp_path, render("pdf", (page, last)))
    assert bool(data.pdf_processing_metrics["partial_statement"]) == partial
    assert [r.amount for r in data.preview_transactions] == [-36.99, 1532.09]
    assert data.closing_balance == 1640.90
    assert data.opening_balance == (None if partial else 145.80)


@pytest.mark.parametrize("kind", ["single", "split", "missing_period"])
def test_summary_source_remains_linked_to_the_last_posting(kind):
    from app.application.default_conversion_pipeline import build_default_conversion_pipeline

    if kind == "missing_period":
        page, = examples("partial")
        pages = (tuple(line for line in page if not line.startswith("Período:")),)
    else:
        pages = examples(kind)
    result = build_default_conversion_pipeline().run(filename="ledger.pdf", raw_bytes=render("pdf", pages),
                                                     analysis_id="scope")
    last = result.parsed_document.canonical_transactions[-1]
    page = len(pages)
    lines = tuple((page, n) for n, line in enumerate(pages[-1], 1)
                  if any(token in line for token in ("010003", "Saldo do dia", "S A L D O")))
    assert len(lines) == 3 and last.source_line_refs == lines
    assert last.running_balance == 1682.09
    assert result.analysis_data.closing_balance == (1682.09 if kind == "missing_period" else 1682.10)
    for rows in (result.analysis_data.preview_transactions, result.analysis_data.report_transactions):
        assert len(rows[-1].source_regions) == 3


@pytest.mark.parametrize("complement", [False, True])
def test_destination_veto_and_original_publication_follow_financial_versions(tmp_path, complement):
    from app.application.storage_service import TempAnalysisStorage
    from tests.test_balance_provenance import read

    page, = examples("single")
    if complement:
        page = tuple(line for line in page if not line.startswith("Agência:"))
    data, _ = convert(tmp_path, render("pdf", (page,)))
    key = data.analysis_id
    row = data.preview_transactions[0]
    cmd = dict(row_id=row.transaction_id, date=row.date, description=row.description, credit=1532.09)
    destination = dict(bank_code="001", account_number="000012-0")

    def download(**options):
        from app.application.review_commands import ReviewCommandService

        *_, emitted, saved = read(TempAnalysisStorage(tmp_path), key, **options)
        rebuilt = ReviewCommandService().prepare_export(saved).effective_overrides["closing_balance"]
        assert emitted == ([] if rebuilt is None else [f"{rebuilt:.2f}"])
        return emitted

    def change(**fields):
        TempAnalysisStorage(tmp_path).apply_convert_edits(key, [dict(cmd, **fields)])

    assert download() == ["1682.10"]
    change(description="CRÉDITO ORIGINAL")
    assert download() == ["1682.10"]
    assert download(**destination) == []
    change(description="CRÉDITO")
    assert download() == []
    change(credit=1532.11)
    reported = [] if complement else ["1682.10"]
    assert download() == reported
    change(credit=1532.11, description="HISTÓRICO")
    assert download() == reported
    change(action="restore")
    assert download() == reported
    assert download(**destination) == []
    change(description="REVISADO")
    assert download() == []
    assert download(closing_balance=0) == ["0.00"]
