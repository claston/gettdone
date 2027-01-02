"""REL-04.3.4. The cells below determine the expected ledger, independently of the readers."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import grid, positioned_pdf
from tests.test_native_cash_integrity import bradesco, itau, santander
from tests.test_native_document_recovery import projection
from tests.test_ofx_accounts import fields
from tests.test_statement_review_parity import convert


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def ledger(bank, *, memo="PIX AZUL", stale=False, header="none", split=False):
    first = [cell for cell in bank() if cell[1] != 410]
    if bank == santander:
        date, history, credit, debit, balance = 25, 80, 365, 445, 540
        columns = grid(650, santander=True)
        title = [(25, 730, "Conta Corrente Movimentação (continuação)")]
        if not stale:
            first = [(x, y, "72,00" if (x, y) == (400, 655) else t) for x, y, t in first]
            first.extend([(25, 635, "(-) Total de Débitos"), (400, 635, "22,00")])
    else:
        date, history, credit, debit, balance = 30, 95, 330, 420, 510
        columns = first[5:10]
        counter = "003" if split else "002"
        first[0] = (25, 775, first[0][2].replace("|001", "|" + counter))
        title = [(25, 775, first[0][2].replace("001|", "002|"))]
        if not stale:
            first[3] = (25, 705, "entradas (créditos) total R$ 72,00")
            first[4] = (25, 685, "saídas (débitos) total R$ 22,00")
    tail = title + {"none": [], "partial": columns[:2], "full": columns}[header]
    pages = [first, tail]
    for i, (label, value, position) in enumerate([(memo, -13, 37), ("TED MAR", 9, 46),
                                                 ("PIX VERDE", 13, 59), ("TED RIO", -9, 50)]):
        if split and i == 2:
            pages.append([] if bank == santander else [(25, 775, first[0][2].replace("001|", "003|"))])
        y = 590 - 42*i
        if i == 0:
            pages[-1].append((date, y, "14/09"))
        for j, line in enumerate(label.split("\n")):
            pages[-1].append((history, y-11*j, line))
        if bank == santander:
            pages[-1].append((270, y, f"003{i}"))
        pages[-1].extend([(credit if value > 0 else debit, y, f"{abs(value)},00" + ("-" if value < 0 else "")),
                          (balance, y, f"{position},00")])
    return pages


@pytest.mark.parametrize("bank", [santander, itau])
@pytest.mark.parametrize("header,split", [("none", False), ("partial", False), ("full", False), ("none", True)])
def test_pagination(bank, header, split, tmp_path):
    raw = positioned_pdf(ledger(bank, header=header, split=split))
    result = parse_pdf_transactions(raw)
    expected = list(zip(["2026-09-01"] + ["2026-09-14"]*4, [50, -13, 9, 13, -9],
                        ["PIX RECEBIDO", "PIX AZUL", "TED MAR", "PIX VERDE", "TED RIO"],
                        ["1001", "0030", "0031", "0032", "0033"] if bank == santander else [None]*5,
                        [1, 2, 2, 2+split, 2+split]))
    assert projection(result) == expected
    assert [r.running_balance for r in result.canonical_transactions] == [50, 37, 46, 59, 50]
    for row in result.canonical_transactions:
        assert row.source_regions and all(region.page == row.source_page for region in row.source_regions)
        assert row.source_line_refs
    baseline, original = convert(tmp_path / "before", positioned_pdf([bank()]))
    data, after = convert(tmp_path / "after", raw)
    assert data.total_inflows == baseline.total_inflows + 22 == 72
    assert abs(data.total_outflows) == abs(baseline.total_outflows) + 22 == 22
    assert baseline.net_total == data.net_total == baseline.closing_balance == data.closing_balance == 50
    assert data.pdf_processing_metrics["export_recommendation"] == "safe_to_export"
    assert (data.bank_code, data.account_number) == (baseline.bank_code, baseline.account_number)
    before, text = [p.read_text(encoding="cp1252") for p in (original, after)]
    assert len(set(fields(text, "FITID"))) == 5
    if fields(before, "CURDEF") == fields(text, "CURDEF"):
        assert fields(before, "FITID") == fields(text, "FITID")[:1]


@pytest.mark.parametrize("memo", [
    "PIX AZUL INVESTIMENTOS", "INVESTIMENTO E CIA", "APLICACOES PIX", "Pix Aplicações Silva",
    "RENDIMENTOS DO SUL", "SALDO FINAL", "SALDO ANTERIOR LTDA", "SALDO ANTERIOR", "PIX SALDO ANTERIOR",
    "EXTRATO AZUL", "RESUMO",
    "PIX POSIÇÃO", "RESGATE", "CONTA CORRENTE", "PIX DÉBITOS AUTOMÁTICOS", "RENDIMENTO BRUTO",
    "Investimentos | Costa", "PIX   Ana\nINVESTIMENTOS", "PIX\nAPLICAÇÕES LIMA",
])
def test_history(memo, tmp_path):
    raw = positioned_pdf(ledger(itau, memo=memo))
    result = parse_pdf_transactions(raw)
    assert [r.amount for r in result.transactions] == [50, -13, 9, 13, -9]
    assert result.parse_metrics["export_recommendation"] == "safe_to_export"
    changed = result.canonical_transactions[1]
    assert changed.description == " ".join(memo.split())
    if "\n" in memo:
        assert len(changed.source_line_refs) >= 2
    _, a = convert(tmp_path / "plain", positioned_pdf(ledger(itau, header="full")))
    _, b = convert(tmp_path / "changed", raw)
    old, new = [fields(p.read_text(encoding="cp1252"), "FITID") for p in (a, b)]
    assert len(old) == len(new) == 5
    assert old[1] != new[1]
    assert old[:1] + old[2:] == new[:1] + new[2:]


@pytest.mark.parametrize("bank", [santander, itau])
def test_residual(bank):
    pages = ledger(bank, memo="PIX AZUL INVESTIMENTOS", stale=True)
    if bank == santander:
        pages[1] = pages[1][1:]
        pages[1].extend([(25, 350, "Saldos por Período"), (25, 310, "14/09"), (540, 310, "50,00")])
    result = parse_pdf_transactions(positioned_pdf(pages))
    assert [r.amount for r in result.transactions] == [50, -13, 9, 13, -9]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("bank", [santander, itau])
@pytest.mark.parametrize("defect", ["day", "amount", "account", "period"])
def test_ambiguous(bank, defect):
    pages = ledger(bank, memo="PIX AZUL INVESTIMENTOS", stale=True)
    if defect == "day":
        pages[1] = [c for c in pages[1] if c[2] != "14/09"]
    elif defect == "amount":
        pages[1] += [(25 if bank == santander else 30, 390, "15/09"), (95, 390, "PIX LARANJA")]
    elif defect == "period":
        pages[1] = [(x, y, t.replace("14/09", "14/10")) for x, y, t in pages[1]]
    elif bank == itau:
        pages[1][0] = (25, 775, pages[1][0][2].replace("0017", "0019"))
    else:
        pages[1].insert(0, (25, 770, "Agência: 0017 Conta: 99999-0"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("bank", [santander, itau])
def test_annex(bank):
    pages = ledger(bank)
    title = "Saldos por Período" if bank == santander else "02. Investimentos | Posição"
    pages[1] += [(25, 390, title), (30, 360, "14/09"), (95, 360, "CDB RENDA FIXA"), (510, 360, "950,00")]
    notice = [(25, 700, "Atendimento ao cliente"), (25, 60, "Oferta válida até 12/09 por R$ 79,99")]
    if bank == itau:
        title = pages[0][0][2].replace("|002", "|003")
        pages[0][0] = (25, 775, title)
        pages[1][0] = (25, 775, title.replace("001|", "003|"))
        notice.insert(0, (25, 775, title.replace("001|", "002|")))
    pages.insert(1, notice)
    result = parse_pdf_transactions(positioned_pdf(pages))
    assert [r.amount for r in result.transactions] == [50, -13, 9, 13, -9]
    assert result.parse_metrics["export_recommendation"] == "safe_to_export"
    assert [r.source_page for r in result.canonical_transactions] == [1, 3, 3, 3, 3]


def test_displaced_account():
    pages = ledger(santander, stale=True)
    pages[0] = [c for c in pages[0] if c[1] not in (708, 696)]
    pages[0].append((25, 710, "Agência: 0017 Conta: 12345-6"))
    pages[1].insert(0, (25, 770, "Agência: 0017 Conta: 99999-0"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("title", ["02. Investimentos", "Conta Corrente | Aplicações automáticas"])
def test_separate_schedule(title):
    first = itau()
    first[0] = (25, 775, first[0][2].replace("|001", "|002"))
    appendix = [(25, 775, first[0][2].replace("001|", "002|")), (25, 710, title),
                (30, 650, "12/09"), (95, 650, "CDB"), (330, 650, "200,00"), (510, 650, "200,00")]
    result = parse_pdf_transactions(positioned_pdf([first, appendix]))
    assert [r.amount for r in result.transactions] == [50]
    assert result.parse_metrics["export_recommendation"] == "safe_to_export"


def test_same_sheet_orphan_after_closing():
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf([itau() + [(30, 395, "14/09"), (95, 395, "PIX AZUL")]]))


def test_later_cash_position_is_still_a_control():
    first = [cell for cell in santander() if cell[1] != 410]
    later = [(80, 420, "SALDO EM 30/09"), (540, 420, "51,00")]
    result = parse_pdf_transactions(positioned_pdf([first, later]))
    assert [r.amount for r in result.transactions] == [50]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("bank", [itau, santander, bradesco])
@pytest.mark.parametrize("heading", [
    "Lançamentos futuros", "Operações canceladas", "Agendamentos", "Transações pendentes",
    "Agência: 0017 Conta: 77777-1", "Ag 0017 CC 77777-1", "Titular - Ag 0017 CC 77777-1",
])
def test_cash_geometry_does_not_override_scope(bank, heading):
    pages = [bradesco()] if bank is bradesco else ledger(bank)
    # Last in the content stream, above the postings on the printed page.
    pages[-1].append((25, 630 if bank is bradesco else 700, heading))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("value", ["+13,00", "+ 13,00", "13,00 +", "13,00+"])
def test_positive_sign_in_debit_column_conflicts_even_with_matching_balances(value):
    pages = ledger(itau)
    pages[1] = [(x, y, value if (x, y) == (420, 590) else t) for x, y, t in pages[1]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("y", [520, 400])
def test_recent_orphan_date_before_or_after_total(y):
    cells = bradesco() + [(25, y, "04/09/2026"), (80, y, "PIX LOJA"), (365, y, "1?,00")]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf([cells]))


@pytest.mark.parametrize("bank", [itau, santander])
def test_indented_pending_title_above_the_ledger(bank):
    pages = ledger(bank)
    pages[1].append((95, 700, "Lançamentos futuros"))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))
