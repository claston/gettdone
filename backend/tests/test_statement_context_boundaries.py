"""Administrative bands must not own movements or hide incomplete rows."""
from decimal import Decimal

import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.position_labels import inventory, pages
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.fixtures.statement_issuer import book, cells, positioned_pdf
from tests.test_bb_positioned_cash import specimen
from tests.test_native_posting_columns import grid
from tests.test_sicoob_channel_pending import parse_pages


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")


def _contacts(*, spaced=True, scheduled=False):
    sheets = cells(True, *book(True))
    sheets[0].pop(0)  # The full contact block and ledger identify the cooperative.
    sheets[1] = [cell for cell in sheets[1] if cell[1] >= 754 or scheduled and "Fone" not in cell[2]]
    sheets[1].extend([
        (237, 101, ("Sicredi Fone" if spaced else "SicrediFone") + " 0800 000 1234"),
        (251, 84, "SAC 0800 000 1235"),
        (240, 67, "Ouvidoria 0800 000 1236"),
    ])
    return sheets


@pytest.mark.parametrize("spaced", [False, True])
@pytest.mark.parametrize("scheduled", [False, True])
def test_contact_numbers_are_not_positioned_fields(spaced, scheduled):
    result = parse_pdf_transactions(positioned_pdf(_contacts(spaced=spaced, scheduled=scheduled)))
    assert [(r.date, r.description, r.external_reference_id, Decimal(str(r.amount)) * 100,
             Decimal(str(r.running_balance)) * 100, r.source_page)
            for r in result.canonical_transactions] == [
        (f.day, f.memo, f.reference, f.cents, f.position, f.page) for f in book(True)[1]
    ]
    assert result.parse_metrics["scheduled_entries_excluded"] == (3 if scheduled else 0)
    assert result.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("additional", ["1,00", "Conta: 000005-0", "05/01/2032 PIX -2,00", "SAC pendente"])
def test_contact_block_does_not_terminate_validation(additional):
    sheets = _contacts()
    sheets[1].append((21, 44, additional))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(sheets))


def test_contact_in_a_transaction_is_its_history():
    sheets = _contacts()
    sheets[1] = [(x, y, "SAC 0800 000 1235" if x == 98 and y == 770 else t) for x, y, t in sheets[1]]
    result = parse_pdf_transactions(positioned_pdf(sheets))
    assert result.canonical_transactions[3].description == "SAC 0800 000 1235"


@pytest.mark.parametrize("phone", [False, True])
@pytest.mark.parametrize("status", ["STATUS: AGENDADO", "STATUS: PENDENTE", "NÃO LIQUIDADO", "PROGRAMADO"])
def test_phone_does_not_override_explicit_status_in_an_attached_line(phone, status):
    sheets = cells(True, *book(True))
    if not phone:
        sheets[1].pop()
    sheets[1].append((98, 746, status))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(sheets))


@pytest.mark.parametrize("phone", [False, True])
@pytest.mark.parametrize("state", ["EFETIVADO", "LIQUIDADO", "CONCLUÍDO", "REALIZADO"])
def test_completed_payment_in_future_section_requires_resolution(phone, state):
    sheets = cells(True, *book(True))
    if not phone:
        sheets[1].pop()
    sheets[1] = [(x, y, {"BOLETO": "PIX " + state, "04/02/2032": "25/01/2032"}.get(t, t))
                 for x, y, t in sheets[1]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(sheets))
    sheets[1] = [(x, y, "PIX NÃO " + state if t == "PIX " + state else t) for x, y, t in sheets[1]]
    parsed = parse_pdf_transactions(positioned_pdf(sheets))
    assert len(parsed.canonical_transactions) == 5
    assert parsed.parse_metrics["scheduled_entries_excluded"] == 3


@pytest.mark.parametrize("party", ["MONTANHA", "BANCO BRADESCO"])
def test_issuer_header_owns_the_cash_grid_even_without_a_phone(party):
    expected = book(True, party=party)
    sheets = cells(True, *expected)
    sheets[1].pop()
    flow = build_default_conversion_pipeline().run(
        filename="cooperativa.pdf", raw_bytes=positioned_pdf(sheets), analysis_id="assinatura")
    a = flow.analysis_data
    flow.publication.check(a)
    assert [(r.description, r.document_number, Decimal(str(r.amount)) * 100) for r in a.report_transactions] == [
        (p.memo, p.reference, p.cents) for p in expected[1]]
    assert (a.bank_code, a.bank_branch, a.account_number) == ("748", None, "005127-3")
    assert a.pdf_processing_metrics["scheduled_entries_excluded"] == 3


@pytest.mark.parametrize("contact", [
    "SicrediFone", "SicrediFone 3003-2345", "Sicredi Fone 0800 000 1111 ou 3003 2345",
    "SicrediFone: 0800 000 1111 (atendimento)", "SicrediFone 0800 000 1111 ramal 318",
    "SicrediFone (51) 3003-1234", "Sicredi Fone 0800 000 1234 - Demais localidades",
    "SicrediFone 0800 123 4567 / Capitais 3003 1234",
])
def test_standalone_contact_variations_keep_the_ledger(contact):
    sheets = cells(True, *book(True))
    sheets[1][-1] = (20, 64, contact)
    result = parse_pdf_transactions(positioned_pdf(sheets))
    assert [(r.date, r.description, r.external_reference_id, Decimal(str(r.amount)) * 100)
            for r in result.canonical_transactions] == [(f.day, f.memo, f.reference, f.cents) for f in book(True)[1]]


@pytest.mark.parametrize("suffix", [" 19,37", " Conta: 000002-1", " 09/01/2032", " PIX 14,00 14,00"])
def test_contact_prefix_cannot_hide_another_field(suffix):
    sheets = cells(True, *book(True))
    sheets[1][-1] = (20, 64, "SicrediFone 0800 000 1111" + suffix)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(sheets))


def _repeated_scope():
    sheets = pages()
    for sheet in sheets:
        sheet.extend([
            ("Conta integração:", .04, .060),
            ("Período:", .04, .071), ("01/04/2026 a 17/04/2026", .17, .071),
            ("Data/Hora:", .04, .084), ("22/04/2026 - 14:05:51", .17, .084),
        ])
    return sheets


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_repeated_scope_dates_are_not_ledger_anchors(representation):
    result = parse_pages(_repeated_scope(), representation)
    assert [(r.date, Decimal(str(r.amount)) * 100, r.description, r.external_reference_id,
             r.source_page, r.running_balance) for r in result.canonical_transactions] == list(inventory())
    assert result.parse_metrics["printed_balance_checks"] == 17
    assert result.parse_metrics["scheduled_entries_excluded"] == 7
    assert result.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("extra", ["Conta: 900000-5", "12,34 C", "01/04/2026"])
def test_header_context_does_not_suppress_unresolved_evidence(representation, extra):
    sheets = _repeated_scope()
    sheets[1].append((extra, .87 if extra.endswith(" C") else .05, .035))
    with pytest.raises(PdfFinancialValidationError):
        parse_pages(sheets, representation)


def test_posting_above_repeated_columns_remains_in_cash():
    sheets = _repeated_scope()
    first = sheets[1]
    # Carry a full row on the top of the second page, before its heading.
    last = max(y for text, x, y in sheets[0] if x == .065)
    first.extend((t, x, .007) for t, x, y in sheets[0] if y == last)
    sheets[0] = [cell for cell in sheets[0] if cell[2] != last]
    parsed = parse_pages(sheets, "native")
    assert [(r.date, Decimal(str(r.amount)) * 100, r.description) for r in parsed.canonical_transactions] == [
        row[:3] for row in inventory()
    ]
    assert parsed.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("field", ["Conta integração", "Cooperativa"])
def test_repeated_scope_preserves_the_whole_account_identifier(representation, field):
    sheets = _repeated_scope()
    for i, sheet in enumerate(sheets):
        if field == "Cooperativa":
            sheet.append((f"Cooperativa: 003-0{i}", .05, .034))
        else:
            sheet.append((f"090012-{i}", .19, .060))
    with pytest.raises(PdfFinancialValidationError):
        parse_pages(sheets, representation)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("period", ["01/06/2026 a 17/06/2026", "42/04/2026 a 17/04/2026", "18/04/2026 a 17/04/2026"])
def test_contradictory_scope_preserves_cash_under_review(representation, period):
    sheets = _repeated_scope()
    sheets[1] = [(period if x == .17 and y == .071 else t, x, y) for t, x, y in sheets[1]]
    result = parse_pages(sheets, representation)
    assert [(r.date, Decimal(str(r.amount)) * 100, r.description) for r in result.canonical_transactions] == [
        row[:3] for row in inventory()
    ]
    assert not result.parse_metrics["financial_controls_validated"]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert result.parse_metrics["partial_statement"] or result.parse_metrics.get("document_period_unavailable")


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("marker", ["Conta n.º:", "Conta nº.:", "Moeda:"])
def test_other_labels_on_the_same_band_cannot_mask_scope_changes(representation, marker):
    sheets = _repeated_scope()
    for i, sheet in enumerate(sheets):
        if marker == "Moeda:":
            sheet.append(("Moeda: " + ("USD" if i else "BRL"), .49, .060))
        else:
            sheets[i] = [(f"Agência: 0142 {marker} 002371-{4+i}" if t.startswith("Agência:") else t, x, y)
                         for t, x, y in sheet]
    with pytest.raises(PdfFinancialValidationError):
        parse_pages(sheets, representation)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("changed", ["Conta: 77881-5", "Conta-Corrente: 000431-2", "Moeda: USD", "Agência: 9555"])
def test_scope_on_the_right_of_a_name_is_still_authoritative(representation, changed):
    sheets = _repeated_scope()
    sheets[1].extend([("Cliente Exemplo", .04, .035), (changed, .30, .035)])
    with pytest.raises(PdfFinancialValidationError):
        parse_pages(sheets, representation)


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_account_in_a_dated_description_is_not_a_header(representation):
    sheets = _repeated_scope()
    sheets[0] = [("PIX CREDITO CONTA: 124511-0" if t == "PIX CREDITO" else t, x, y)
                 for t, x, y in sheets[0]]
    result = parse_pages(sheets, representation)
    assert result.canonical_transactions[0].description == "PIX CREDITO CONTA: 124511-0"
    assert len(result.canonical_transactions) == len(list(inventory()))


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_scope_does_not_prove_two_compensating_movements(representation):
    sheets = _repeated_scope()
    # The first two postings change by opposite cents. Positions still agree.
    swapped = {"52,73 C": "52,74 C", "13,00 D": "13,01 D"}
    sheets[0] = [(swapped.pop(t, t), x, y) for t, x, y in sheets[0]]
    assert not swapped
    result = parse_pages(sheets, representation)
    actual = [Decimal(str(r.amount)) * 100 for r in result.canonical_transactions]
    expected = [r[1] for r in inventory()]
    assert sum(actual) == sum(expected)
    assert actual == [5274, -1301, *expected[2:]]
    assert [i for i, pair in enumerate(zip(actual, expected, strict=True)) if pair[0] != pair[1]] == [0, 1]


@pytest.mark.parametrize("layout", ["origin", "detail"])
@pytest.mark.parametrize("start,end", [
    ("PIX NÃO", "EFETIVADO"), ("PIX EM", "ANÁLISE"), ("PIX A", "LIQUIDAR"),
    ("PIX NÃO", "PROCESSADO"), ("PIX", "BLOQUEADO"), ("PIX", "EFETIVADO"),
    ("PIX NÃO", "LIQUIDADO"), ("PIX NÃO", "EFETUADO"), ("PIX", "STATUS: AGENDADO"),
    ("PIX", "STATUS: PENDENTE"), ("PIX", "RECUSADO"), ("PIX", "PROGRAMADO"),
])
def test_status_belongs_to_the_complete_history(layout, start, end):
    if layout == "detail":
        sheets, _ = grid(overlap=False)
        sheets[0] = [(x, y, start if (x, y) == (140, 672) else t)
                     for x, y, t in sheets[0] if (x, y) != (270, 672)]
        sheets[0].append((140, 657, end))
    else:
        sheets = specimen()
        sheets[1] = [(x, y, {"Transferência": start, "CLIENTE EXPERIMENTAL": end}.get(t, t))
                     for x, y, t in sheets[1]]
    raw = positioned_pdf(sheets)
    if start == "PIX" and end == "EFETIVADO":
        rows = parse_pdf_transactions(raw).canonical_transactions
        assert [r.description for r in rows].count("PIX EFETIVADO") == 1
    else:
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(raw)


@pytest.mark.parametrize("branch,expected", [
    ("0157 - 3 - UNIDADE AZUL", "0157-3"), ("0157 - UNIDADE AZUL", "0157"),
    ("0157 - 35 - UNIDADE AZUL", "0157"), ("0157-3", "0157-3"),
])
def test_branch_suffix_belongs_to_the_complete_agency_field(branch, expected):
    sheets = _repeated_scope()
    for sheet in sheets:
        sheet[:] = [(t, x, y) for t, x, y in sheet if not t.startswith("Agência:")]
        sheet.extend([("Agência:", .04, .035), (branch, .17, .035), ("Conta: 002371-4", .04, .05)])
    flow = build_default_conversion_pipeline().run(
        filename="unidades.pdf", raw_bytes=grid_pdf(sheets), analysis_id="identidade")
    a = flow.analysis_data
    flow.publication.check(a)
    assert (a.bank_branch, a.account_number) == (expected, "002371-4")
    assert len(a.report_transactions) == len(list(inventory()))
