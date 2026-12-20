"""EXP-033. Source observations must survive the actual artifact boundary."""
from dataclasses import asdict, replace
from datetime import datetime, timezone
from hashlib import sha256

import pytest

from app.application.errors import InvalidFileContentError
from app.application.ofx_evidence import diagnose_ofx
from app.application.statement_account_export import statement_currency
from app.application.storage_service import TempAnalysisStorage
from tests.test_bank_association import save
from tests.test_grouped_balance_controls import ORIGINAL, analyze, variant
from tests.test_multi_period_statements import bb_month, pdf
from tests.test_oct28_late_statement_recovery import bradesco_reordered_period
from tests.test_oct28_remaining_statements import bb_zero_with_blocked
from tests.test_ofx_accounts import analyze as reimport
from tests.test_ofx_accounts import fields
from tests.test_review_balances import change, review


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


@pytest.mark.parametrize("code", ["BRL", "USD", "EUR", "CHF", "CAD"])
def test_documentary_currency_and_civil_window_round_trip(tmp_path, code):
    data = analyze(variant(replace={"BRL": code}))
    text = save(tmp_path, data)
    assert fields(text, "CURDEF") == [code]
    assert statement_currency(asdict(data)) == code
    assert fields(text, "DTSTART") == ["20261101000000[-3:BRT]"]
    assert fields(text, "DTEND") == ["20261201000000[-3:BRT]"]
    assert fields(text, "DTASOF") == ["20261130000000[-3:BRT]"]
    for cycle in range(3):
        current = save(tmp_path / str(cycle), reimport(text.encode("cp1252")))
        for tag in ("CURDEF", "DTSTART", "DTEND", "DTASOF", "BALAMT", "FITID", "TRNAMT", "DTPOSTED"):
            assert fields(current, tag) == fields(text, tag)
        text = current


@pytest.mark.parametrize("label", ["R$", "ZZZ", "BRL\nMoeda USD"])
def test_unproven_or_conflicting_currency_is_not_a_default(tmp_path, label):
    data = analyze(variant(replace={"BRL": label}))
    assert not fields(save(tmp_path, data), "CURDEF")
    assert statement_currency(asdict(data)) == "BRL"


def test_same_unit_transaction_currency_is_not_an_exchange(tmp_path):
    from tests.test_ofx_accounts import block, document, entry

    unit = "<CURRENCY><CURRATE>1.0000<CURSYM>EUR</CURRENCY>"
    purchase = entry("A", "-55.00").replace("</STMTTRN>", unit + "</STMTTRN>")
    raw = document(block("007", purchase, currency="EUR"))
    for i in range(2):
        text = save(tmp_path / str(i), reimport(raw))
        assert fields(text, "CURDEF") == ["EUR"] and fields(text, "TRNAMT") == ["-55.00"]
        assert "<CURRENCY>" in text and "<ORIGCURRENCY>" not in text
        assert fields(text, "CURSYM") == ["EUR"] and fields(text, "CURRATE") == ["1.0000"]
        raw = text.encode("cp1252")


def monthly(first, second):
    pages = [bb_month(i)[0].replace("Cliente:", header + "\nCliente:") for i, header in [(1, first), (3, second)]]
    return pdf(pages)


@pytest.mark.real_http
def test_mixed_blocks_refusal_reaches_free_and_worker(tmp_path):
    from tests.ocr_conversion_http_helpers import public_client, worker_case

    raw = monthly("Moeda: USD", "Moeda de contabilização: EUR")
    message = ("Este extrato contém movimentações em moedas diferentes. "
               "Para garantir que os valores estejam corretos, envie um extrato separado para cada moeda.")
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-mixed"},
                               files={"file": ("case.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and message in str(response.json())
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert message in str(job) and not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))


def test_independent_block_units_must_not_share_one_total():
    raw = monthly("Moeda de contabilização: USD", "Moeda: BRL")
    with pytest.raises(InvalidFileContentError) as exc:
        analyze(raw)
    assert str(exc.value) == ("Este extrato contém movimentações em moedas diferentes. "
                              "Para garantir que os valores estejam corretos, envie um extrato separado para cada moeda.")


@pytest.mark.parametrize("header", ["", "Moeda original: USD", "Câmbio em moeda USD", "Cotação da moeda USD",
                                    "Valor original da operação em moeda USD", "Moeda USD\nMoeda BRL", "Moeda: ZZZ"])
def test_no_transfer_or_refusal_on_missing_ambiguous_or_informational_unit(tmp_path, header):
    data = analyze(monthly("Moeda: BRL", header))
    text = save(tmp_path, data)
    assert fields(text, "CURDEF") == ["BRL"]
    assert "<CURDEF>" not in text.split("<STMTRS>")[2]
    assert len(fields(text, "TRNAMT")) == 4


def test_x_partial_main_reimports_but_new_block_scoped_ofx_is_refused(tmp_path, monkeypatch):
    """Accepted EXP-033 exception. Reassess interoperability in EXP-035."""
    from app.application import ofx_writer
    from app.application.parsers.ofx_statements import CURRENCY_ERROR

    clock = datetime(2026, 12, 19, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(ofx_writer, "_generation_time", lambda: clock)
    data = analyze(monthly("Moeda: BRL", "Moeda original: USD"))

    def export(folder, snapshot):
        storage = TempAnalysisStorage(tmp_path / folder, now_provider=lambda: clock)
        storage.save_analysis(snapshot)
        return storage.get_convert_report_path(snapshot.analysis_id, "ofx").read_bytes()

    # Exercise the legacy projection and verify the exact bytes audited on efed046.
    previous = export("main", replace(data, ofx_evidence=None))
    assert sha256(previous).hexdigest() == "6fc5d7234c1a9cea36189ae1eda9fc2e39a54cb0e1272e1f94063e3c33bc5d97"
    assert previous.count(b"<STMTRS>") == 1 and b"<CURDEF>" not in previous
    for cycle in range(3):
        restored = reimport(previous)
        assert len(restored.report_transactions) == 4
        previous = export(str(cycle), restored)

    current = export("candidate", data)
    _, january, march = current.split(b"<STMTRS>")
    assert b"<CURDEF>BRL" in january and b"<CURDEF>" not in march
    assert january.count(b"<STMTTRN>") == march.count(b"<STMTTRN>") == 2
    with pytest.raises(InvalidFileContentError) as error:
        reimport(current)
    assert str(error.value) == CURRENCY_ERROR


def test_same_unit_separate_accounts(tmp_path, monkeypatch):
    from tests.fixtures.positioned_cash_statements import positioned_pdf
    from tests.test_statement_account_blocks import account_page

    monkeypatch.setenv("PDF_MULTI_ACCOUNT_ENABLED", "true")
    pages = [account_page(branch=branch) for branch in ("0017", "0039")]
    for page in pages:
        page.insert(2, (270, 758, "Moeda: BRL"))
    text = save(tmp_path, analyze(positioned_pdf(pages)))
    assert fields(text, "CURDEF") == ["BRL"] * 2
    assert fields(text, "BRANCHID") == ["0017", "0039"]
    assert fields(text, "BALAMT") == ["130.00"] * 2
    pages[1][2] = (270, 758, "Moeda: EUR")
    with pytest.raises(InvalidFileContentError, match="movimentações em moedas diferentes"):
        analyze(positioned_pdf(pages))


def test_card_two_printed_columns_only_brl_is_billed(tmp_path):
    from tests.test_pdf_parser_bradesco_card_web import native_pdf, statement_pages

    pages = statement_pages()
    pages[0] = pages[0].replace("0,00 60,00", "12,50 60,00").replace("TOTAL: 0,00", "TOTAL: 12,50")
    data = analyze(native_pdf(pages))
    assert data.net_total == -399.30
    text = save(tmp_path, data)
    assert fields(text, "CURDEF") == ["BRL"]
    assert fields(text, "TRNAMT")[1] == "-60.00"
    assert not fields(text, "CURRATE")


def test_stored_canonical_conflict_keeps_evidence_but_does_not_relabel(tmp_path):
    from app.application.review_commands import ReviewCommandResult, ReviewCommandService

    data = analyze(variant(replace={"BRL": "EUR"}))
    snapshot = dict(asdict(data), _canonical_currency="BRL")
    prepared = ReviewCommandService().prepare_export(snapshot)
    TempAnalysisStorage(tmp_path)._publish_review_artifacts(tmp_path, snapshot, ReviewCommandResult(
        report_rows=prepared.report_rows, preview_rows=prepared.report_rows, effective_overrides=prepared.effective_overrides))
    text = (tmp_path / "converted.ofx").read_text("cp1252")
    assert not fields(text, "CURDEF") and len(fields(text, "TRNAMT")) == 6
    diagnosis, = diagnose_ofx(snapshot, canonical_currency="BRL")
    assert diagnosis.value("currency") == "EUR" and "canonical_currency_conflict" in diagnosis.blocked


def test_wise_uses_each_own_offset_on_an_empty_statement(tmp_path):
    from tests.test_wise_statements import wise_lines

    page = "\n".join(wise_lines("USD", empty=True))
    for zone in ("+05:30", "+06:00", "+05:45"):
        page = page.replace("-03:00", zone, 1)
    text = save(tmp_path, analyze(pdf([page])))
    assert fields(text, "CURDEF") == ["USD"] and not fields(text, "FITID")
    assert fields(text, "DTSTART") == ["20260401000000[5.5]"]
    assert fields(text, "DTEND") == ["20260501000000[6]"]
    assert fields(text, "DTASOF") == ["20260430000000[5.75]"]


def test_available_zero_is_separate(tmp_path):
    data = analyze(variant(closing="0,00", replace={"SALDO FINAL": "SALDO FINAL DISPONÍVEL"}))
    text = save(tmp_path, data)
    assert "<LEDGERBAL>" not in text and "<AVAILBAL>" in text
    assert fields(text, "BALAMT") == ["0.00"]
    assert fields(text, "DTASOF") == ["20261130000000[-3:BRT]"]


def test_dated_zero_day_ledger_control(tmp_path):
    data = analyze(pdf([bb_zero_with_blocked()]))
    assert data.original_closing_reference == {"amount": "150.00", "date": "2026-07-31"}
    assert fields(save(tmp_path, data), "DTASOF") == ["20260731000000[-3:BRT]"]


@pytest.mark.parametrize("mismatch", [True, False])
def test_reader_window_survives_arithmetic_warning(tmp_path, mismatch):
    data = analyze(bradesco_reordered_period(mismatch=mismatch))
    text = save(tmp_path, data)
    assert fields(text, "DTSTART") == ["20261201000000[-3:BRT]"]
    assert fields(text, "DTEND") == ["20270101000000[-3:BRT]"]
    assert diagnose_ofx(asdict(data))[0].ledger_eligible is (not mismatch)


def test_disjoint_periods_do_not_form_one_ledger(tmp_path):
    data = analyze(pdf(bb_month(1) + bb_month(3, opening=1030)))
    assert data.closing_balance is None
    text = save(tmp_path, data)
    assert fields(text, "DTSTART") == ["20250101000000[-3:BRT]", "20250301000000[-3:BRT]"]
    assert fields(text, "DTEND") == ["20250201000000[-3:BRT]", "20250401000000[-3:BRT]"]
    assert fields(text, "BALAMT") == ["1030.00", "1060.00"]
    assert fields(text, "TRNAMT") == ["50.00", "-20.00"] * 2
    assert fields(text, "FITID") == fields(save(tmp_path / "again", reimport(text.encode("cp1252"))), "FITID")


@pytest.mark.parametrize("pro", [False, True])
def test_authorized_review_and_reopen(tmp_path, pro):
    with review(tmp_path, ORIGINAL, pro) as (analysis, apply, export, reopen):
        row = analysis["preview_transactions"][0]
        original = export("ofx")
        assert original["CURDEF"] == ["BRL"]
        assert original["DTEND"] == ["20261201000000[-3:BRT]"]
        for action in ("text", "financial", "delete", "restore"):
            edit = change(row, credit=350.50 if action in ("text", "restore") else 351.50)
            if action == "text":
                edit["description"] = "Histórico revisto"
            elif action != "financial":
                edit["action"] = action
            apply([edit])
            current = export("ofx")
            assert diagnose_ofx(reopen())[0].value("currency") == "BRL"
            for tag in ("CURDEF", "DTSTART", "DTEND", "BALAMT", "DTASOF"):
                assert current[tag] == original[tag]
            expected = 5 if action == "delete" else 6
            assert len(current["FITID"]) == len(export("csv")) == len(export("report")) == expected
            assert len(export("xlsx")["Conversao"]) == expected + 1
        assert current == original


def test_date_edit_suppresses_pair_until_restored(tmp_path):
    data = analyze(ORIGINAL)
    initial = save(tmp_path, data)
    store = TempAnalysisStorage(tmp_path)
    edit = change(asdict(data.preview_transactions[0]), credit=350.50)
    for action in ("update", "restore"):
        store.apply_convert_edits(data.analysis_id, [dict(edit, action=action, date="2026-12-01" if action == "update" else edit["date"])])
        text = store.get_convert_report_path(data.analysis_id, "ofx").read_text("cp1252")
        for tag in ("DTSTART", "DTEND"):
            assert fields(initial, tag)
            assert fields(text, tag) == ([] if action == "update" else fields(initial, tag))
