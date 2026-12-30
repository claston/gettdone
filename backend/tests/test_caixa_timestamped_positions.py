"""Timestamped Caixa movements. Balances are per row and dates need not be sorted."""
from dataclasses import replace

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.ocr_conversion_http_helpers import configure_ocr
from tests.test_oct20_followup_ocr import ocr
from tests.test_review_balances import change, review


def source(defect="", *, reverse=False, shift=0):
    rows = [("CAIXA", .05, .03), ("Extrato por período", .05, .08),
            ("Cliente", .05, .10), ("EMPRESA MODELO", .27, .10),
            ("Conta", .05, .12), ("0182 / 0007.000000008532-5", .27, .12),
            ("Data", .05, .14), ("13/02/2031 10:10", .27, .14),
            ("Mês", .05, .16), ("Fevereiro", .27, .16),
            ("Período dos lançamentos", .05, .18), ("01/02/2031 até 12/02/2031", .27, .18),
            ("SALDO ANTERIOR", .53, .21), ("R$ 10,00 C", .84, .21),
            ("Lançamentos", .05, .24)]
    heads = ("Data Mov.", "Nr. Doc", "Histórico/Complemento", "Favorecido", "CPF/CNPJ", "Valor", "Saldo")
    columns = (.05, .20, .29, .51, .65, .75, .84)
    rows.extend((label, x, .27) for label, x in zip(heads, columns))
    entries = [
        ["04", "000000", "SALDO DIA", "", "", "0,00 C", "14,00 C"],
        ["04", "000000", "PIX RECEBIDO", "PAPELARIA", "PARCEIRO", "4,00 C", "14,00 C"],
        ["02", "000101", "TARIFA", "", "", "1,00D", "10,00 C"],
        ["03", "000000", "SALDO DIA", "", "", "0,00 C", "12,00 C"],
        ["03", "000102", "CREDITO", "", "", "2,00C", "12,00 C"],
        ["01", "000103", "PIX ENVIADO", "", "LOJA", "1,00 D", "10,00 C"],
        ["01", "000104", "PIX RECEBIDO", "", "", "1,00 C", "11,00 C"],
    ]
    if defect == "logo":
        rows.append(("#EXEMPLO", .85, .029))
    if defect == "no_gap":
        entries[0][-1] = entries[1][-1] = "15,00 C"
        entries[2][-1] = "11,00 C"
    if defect == "control":
        entries[0][-2] = "0,17 C"
    if defect == "label":
        entries[3][2] = "SALDO LIMITE"
    if defect == "unsigned":
        entries[2][-2] = "1,00"
    if defect == "doc":
        entries[2][1] = ""
    if defect == "day":
        entries[2][0] = "31"
    if defect == "future":
        entries[1][2] = "PAGAMENTO AGENDADO"
    if defect == "ambiguous":
        entries[2][-2], entries[2][-1] = "1,00 C", "1,00 D"
    if reverse:
        entries.reverse()
    for index, entry in enumerate(entries):
        entry[0] += "/02/2031 12:03:09"
        rows.extend((v, x + shift, .32 + .05*index) for v, x in zip(entry, columns) if v)
    if defect == "duplicate":
        rows.append(("7,00 C", .75, .42))
    if defect == "orphan":
        rows.append(("7,00 C", .75, .802))
    if defect == "scope":
        rows.append(("Conta", .05, .20))
    if defect == "schedule":
        rows.append(("Lançamentos futuros", .05, .45))
    if defect == "clock":
        rows = [(t.replace("12:03:09", "25:00:15"), x, y) for t, x, y in rows]
    if defect == "close":
        rows.append(("SALDO FINAL", .05, .75))
    page = [("CAIXA", .05, .03), ("SAC CAIXA: 0000 000 000", .05, .20)]
    if defect == "later":
        page.append(("01/02/2031 09:00:00", .05, .30))
    src = ocr([rows, page])
    src.pages[0].lines[:] = [replace(line, confidence=68 if line.text == "1,00D" else 99)
                             for line in src.pages[0].lines]
    return src


def run(monkeypatch, *args, **kwargs):
    pdf = configure_ocr(monkeypatch, source(*args, **kwargs))
    return build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=pdf, analysis_id="test")


@pytest.mark.parametrize("reverse,shift", [(False, 0), (True, .003), (False, -.004)])
def test_do_not_sort_dates_or_mistake_a_daily_control_for_a_movement(monkeypatch, reverse, shift):
    result = run(monkeypatch, reverse=reverse, shift=shift)
    data = result.analysis_data
    assert (data.bank_code, data.bank_branch, data.account_number) == ("104", "0182", "000000008532-5")
    rows = [r for r in result.publication.by_sequence if r]
    assert len(rows) == 5
    if reverse:
        rows.reverse()
    assert [r.reference for r in rows] == ["000000", "000101", "000102", "000103", "000104"]
    assert [str(r.date)[-2:] for r in rows] == ["04", "02", "03", "01", "01"]
    assert [r.position for r in rows] == [14, 10, 12, 10, 11]
    assert [r.amount for r in rows] == [4, -1, 2, -1, 1]
    assert rows[0].description == "PIX RECEBIDO PAPELARIA PARCEIRO"
    assert rows[3].description == "PIX ENVIADO LOJA"
    assert data.opening_balance == 10 and data.closing_balance is None
    m = data.pdf_processing_metrics
    assert m["printed_interval_discrepancies"] == 1 and not m["financial_controls_validated"]
    assert m["balance_consistency_failed"] == 1
    assert [r.document_number for r in data.preview_transactions if r.balance_check] == ["000101"]
    assert m["export_recommendation"] == "review_recommended"
    assert sum("ocr_amount_confidence_unconfirmed" in r.warning_types for r in data.preview_transactions) == 1
    assert sum("position_interval_mismatch" in r.warning_types for r in data.preview_transactions) == 2
    hint = build_pdf_review_guidance(data)
    assert hint["category"] == "financial_discrepancy"
    assert "ordem" in hint["message"] and "saldo final" in hint["message"]
    assert ("3 e 4 da prévia" if reverse else "2 e 3 da prévia") in hint["message"]


@pytest.mark.parametrize("defect", ["control", "label", "unsigned", "doc", "day", "future", "duplicate",
                                    "orphan", "scope", "schedule", "clock", "close", "later"])
def test_no_generic_fallback_for_conflicting_or_incomplete_cells(monkeypatch, defect):
    with pytest.raises(InvalidFileContentError):
        run(monkeypatch, defect)


def test_a_consistent_position_is_not_a_dated_closing(monkeypatch):
    data = run(monkeypatch, "no_gap").analysis_data
    assert not data.pdf_processing_metrics.get("printed_interval_discrepancies")
    assert data.opening_balance == 10 and data.closing_balance is None
    assert not data.pdf_processing_metrics["financial_controls_validated"]


def test_unordered_capture_uses_the_positioned_account_even_with_a_header_mark(monkeypatch):
    src = source("logo")
    src.pages[0].lines.reverse()
    pdf = configure_ocr(monkeypatch, src)
    data = build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=pdf, analysis_id="test").analysis_data
    assert (data.bank_branch, data.account_number) == ("0182", "000000008532-5")


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_account_and_references_survive_review(monkeypatch, tmp_path, pro):
    pdf = configure_ocr(monkeypatch, source())
    with review(tmp_path, pdf, pro) as (initial, save, export, reopen):
        assert initial["review_guidance"]["category"] == "financial_discrepancy"
        assert "2 e 3 da prévia" in initial["review_guidance"]["message"]
        assert initial["bank_branch"] == "0182" and initial["account_number"] == "000000008532-5"
        assert [float(x["amount"]) for x in export("csv")] == [4, -1, 2, -1, 1]
        assert [r[4] for r in export("xlsx")["Conversao"][1:]] == [14, 10, 12, 10, 11]
        original = export("ofx")
        assert not original["BALAMT"] and len(set(original["FITID"])) == 5
        target = initial["preview_transactions"][2]
        save([change(target, credit=2, action="delete")])
        assert len(export("ofx")["FITID"]) == 4
        save([change(target, credit=2, action="restore")])
        assert reopen()["closing_balance"] is None
        assert export("ofx") == original

@pytest.mark.parametrize("label", ["PIX ENVIADO AGENDADO", "PAGAMENTO PROGRAMADO", "SUBTOTAL", "PIX EM ANÁLISE"])
def test_payment_intent_or_total_must_not_enter_cash(monkeypatch, label):
    src = source("no_gap")
    lines = src.pages[0].lines
    lines[:] = [replace(line, text=label) if line.text == "PIX ENVIADO" else line for line in lines]
    pdf = configure_ocr(monkeypatch, src)
    with pytest.raises(InvalidFileContentError):
        build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=pdf, analysis_id="test")


@pytest.mark.parametrize("compact", [False, True])
def test_identity_requires_readable_account_even_when_compact(monkeypatch, compact):
    src = source("no_gap")
    lines = src.pages[0].lines
    for confidence in (98, 12):
        lines[:] = [replace(line, text=line.text.replace(" / ", "/") if compact else line.text,
                            confidence=confidence) if "0007." in line.text else line for line in lines]
        pdf = configure_ocr(monkeypatch, src)
        if confidence < 85:
            with pytest.raises(InvalidFileContentError):
                build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=pdf, analysis_id="test")
        else:
            data = build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=pdf, analysis_id="test").analysis_data
            assert (data.bank_branch, data.account_number) == ("0182", "000000008532-5")
            assert not data.pdf_processing_metrics["balance_consistency_failed"]
            assert build_pdf_review_guidance(data)["category"] == "validation_incomplete"


@pytest.mark.parametrize("defect", ["account", "sign", "uncertain", "detached", "duplicate"])
def test_inconsistent_word_evidence_is_rejected(defect):
    from app.application.document_extraction_models import ExtractedWord
    from app.application.parsers.pdf.caixa_timestamped_positions import parse_timestamped_positions

    src = source("no_gap")
    page = src.pages[0]
    index = next(i for i, c in enumerate(page.lines) if
                 ("0007." in c.text if defect in ("account", "uncertain") else c.text == "1,00D"))
    cell = page.lines[index]
    page.lines[index] = replace(cell, word_ids=("word",))
    word = ExtractedWord("word", 1, 1, {"sign": "1,00C", "account": "0000/0007.000000008532-5"}.get(defect, cell.text),
                         15 if defect == "uncertain" else 99, {**cell.bbox, "top": .97} if defect == "detached" else cell.bbox)
    page.words.append(word)
    if defect == "duplicate":
        page.words.append(word)
    with pytest.raises(InvalidFileContentError):
        parse_timestamped_positions(src)


def test_day_control_does_not_prove_a_different_posting_date(monkeypatch):
    src = source("no_gap")
    page = src.pages[0]
    i = next(i for i,c in enumerate(page.lines) if c.text.startswith("04/02/2031"))
    page.lines[i] = replace(page.lines[i], text="12/02/2031 12:03:09")
    pdf = configure_ocr(monkeypatch, src)
    data = build_default_conversion_pipeline().run(filename="case.pdf", raw_bytes=pdf, analysis_id="test").analysis_data
    assert "daily_position_date_unconfirmed" in data.preview_transactions[0].warning_types
    assert data.pdf_processing_metrics["financial_controls_validated"] == 0
    assert "diários" in build_pdf_review_guidance(data)["message"]
