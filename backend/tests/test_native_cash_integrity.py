"""REL-04.3.2. Printed cells are the oracle, including pairs invisible in the net."""
import csv
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from app.application.storage_service import TempAnalysisStorage
from tests.fixtures.positioned_cash_statements import grid, positioned_pdf
from tests.test_native_document_recovery import projection
from tests.test_ofx_accounts import fields
from tests.test_statement_account_blocks import account_page
from tests.test_statement_review_parity import convert


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def bradesco():
    return [(25, 780, "Bradesco Net Empresa Extrato Mensal / Por Período"),
            (25, 760, "Extrato de: Ag: 0017 | CC: 0012345-6 | Entre 01/09/2026 e 30/09/2026"),
            (25, 740, "Não há lançamentos para este tipo de extrato."),
            (25, 700, "Últimos Lançamentos"),
            *((x, y, {"Histórico": "Lançamento", "Docto": "Dcto."}.get(t, t)) for x, y, t in grid(650)),
            (25, 610, "01/09/2026"), (80, 610, "Saldo Anterior"), (540, 610, "0,00"),
            (25, 570, "02/09/2026"), (80, 570, "PIX RECEBIDO"), (270, 570, "1001"),
            (365, 570, "50,00"), (540, 570, "50,00"),
            (80, 450, "Total"), (365, 450, "50,00"), (445, 450, "0,00"), (540, 450, "50,00")]


def santander():
    return [(x, y, "50,00" if t == "30,00" else t)
            for x, y, t in account_page(opening=0) if y not in (635, 470)]


def itau():
    return [(25, 775, "extrato mensal Itau ag 0017 cc 0012345-6 set 2026 001|001"),
            (25, 750, "01. Conta Corrente e Aplicações Automáticas"),
            (25, 725, "saldo em 01/09/26 R$ 0,00 saldo em 30/09/26 R$ 50,00"),
            (25, 705, "entradas (créditos) total R$ 50,00"),
            (25, 685, "saídas (débitos) total R$ 0,00"),
            (30, 650, "data"), (95, 650, "descrição"), (320, 650, "entradas R$"),
            (410, 650, "saídas R$"), (515, 650, "saldo R$"),
            (30, 610, "01/09"), (95, 610, "Saldo anterior"), (510, 610, "0,00"),
            (30, 570, "01/09"), (95, 570, "PIX RECEBIDO"), (330, 570, "50,00"), (510, 570, "50,00"),
            (95, 470, "Saldo em C/C"), (510, 470, "50,00"), (95, 450, "Saldo final"), (510, 450, "50,00")]


def pair(bank, amount, day):
    date, history, credit, debit, balance = (30, 95, 330, 420, 510) if bank == itau else (25, 80, 365, 445, 540)
    rows = [(date, 390, day), (history, 390, "PIX AZUL"), (credit, 390, f"{amount},00"),
            (balance, 390, f"{50+amount},00"), (history, 360, "PIX VERDE"),
            (debit, 360, f"{amount},00-"), (balance, 360, "50,00")]
    return rows if bank == itau else rows + [(270, 390, "0027"), (270, 360, "0028")]


def transformed(bank, amount, split, *, contradictory=False):
    first = bank()
    tail = pair(bank, amount, ("08/09" if split else "06/09") + ("/2026" if bank == bradesco else ""))
    if bank == bradesco:
        # Move the final total with the pair. A page turn alone does not end a day.
        tail = [(x, y+120, t) for x, y, t in tail if x != 25]
        tail += [(80, 420, "Total"), (365, 420, f"{50+amount},00"), (445, 420, f"{amount},00"), (540, 420, "50,00")]
        first = [c for c in first if c[1] != 450]
    elif bank == santander:
        first = [c for c in first if c[1] != 410]
        if not contradictory:
            first = [(x, y, f"{50+amount},00" if (x, y) == (400, 655) else t) for x, y, t in first]
            first += [(25, 635, "(-) Total de Débitos"), (400, 635, f"{amount},00")]
        tail += [(25, 320, "Saldos por Período"), (25, 290, "03/09"), (540, 290, "999,00")]
        if split:
            tail += grid(650, santander=True)
    else:
        if not contradictory:
            first = [(x, y, t.replace("50,00", f"{50+amount},00") if y == 705 else
                      t.replace("0,00", f"{amount},00") if y == 685 else t) for x, y, t in first]
        if split:
            first[0] = (25, 775, first[0][2].replace("001|001", "001|002"))
            tail += [(25, 775, first[0][2].replace("001|002", "002|002")), *first[5:10]]
    return positioned_pdf([first, tail] if split else [first + tail])


@pytest.mark.parametrize("bank", [bradesco, santander, itau])
@pytest.mark.parametrize("amount,split", [(7, False), (250, True)])
def test_pair(bank, amount, split, tmp_path):
    before, _ = convert(tmp_path / "before", positioned_pdf([bank()]))
    root = tmp_path / "after"
    after, ofx = convert(root, transformed(bank, amount, split))
    assert after.transactions_total == before.transactions_total + 2 == 3
    assert after.total_inflows == before.total_inflows + amount
    assert abs(after.total_outflows) == abs(before.total_outflows) + amount
    assert before.net_total == after.net_total == before.closing_balance == after.closing_balance == 50
    assert after.pdf_processing_metrics["export_recommendation"] == "safe_to_export"
    if bank == itau:
        metrics = parse_pdf_transactions(transformed(bank, amount, split)).parse_metrics
        assert metrics["statement_validation_failed"] == 0
        assert metrics["native_cash_closing_balance"] == 50
    else:
        assert after.pdf_processing_metrics["financial_controls_validated"] == 1
    assert (before.bank_code, before.account_number) == (after.bank_code, after.account_number)
    first = "2026-09-02" if bank == bradesco else "2026-09-01"
    day = first if bank == bradesco else "2026-09-08" if split else "2026-09-06"
    refs = [""] * 3 if bank == itau else ["1001", "0027", "0028"]
    expected = list(zip([first, day, day], [50, amount, -amount], ["PIX RECEBIDO", "PIX AZUL", "PIX VERDE"], refs))
    text = ofx.read_text(encoding="cp1252")
    assert len(set(fields(text, "FITID"))) == 3
    assert list(zip([f"{v[:4]}-{v[4:6]}-{v[6:8]}" for v in fields(text, "DTPOSTED")],
                    map(Decimal, fields(text, "TRNAMT")), fields(text, "MEMO"),
                    fields(text, "CHECKNUM") or [""] * 3)) == expected
    storage = TempAnalysisStorage(root)
    path = storage.get_convert_report_path(after.analysis_id, "csv")
    with path.open(encoding="utf-8-sig") as stream:
        assert [(r["date"], Decimal(r["amount"]), r["description"], r.get("document_number", ""))
                for r in csv.DictReader(stream)] == expected
    workbook = load_workbook(storage.get_convert_report_path(after.analysis_id, "xlsx"), data_only=True)
    assert [("-".join(r[0].split("-")[::-1]), (r[2] or 0)-(r[3] or 0), r[1], r[5] if len(r) > 5 else "")
            for r in list(workbook["Conversao"].values)[1:]] == expected


@pytest.mark.parametrize("bank", [itau, santander])
@pytest.mark.parametrize("split", [True, False])
def test_itau_and_santander_tail_with_contradictory_totals(bank, split):
    result = parse_pdf_transactions(transformed(bank, 7, split, contradictory=True))
    assert [r.amount for r in result.transactions] == [50, 7, -7]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert result.parse_metrics["financial_controls_validated"] == 0


def test_bradesco_investment_after_total():
    annex = [(25, 405, "Saldos Invest Fácil / Plus"), (25, 375, "Data Histórico Valor (R$)"),
             (25, 350, "03/09/2026"), (80, 350, "SALDO INVEST FÁCIL"), (540, 350, "900,00")]
    result = parse_pdf_transactions(positioned_pdf([bradesco() + annex]))
    assert [r.amount for r in result.transactions] == [50]
    assert result.parse_metrics["financial_controls_validated"] == 1


def test_bradesco_tail():
    pages = [bradesco(), [(25, 710, "Atendimento ao cliente")]]
    assert len(parse_pdf_transactions(positioned_pdf(pages)).transactions) == 1
    pages[1] = [(85, 735, "Folha 2/2"), *pair(bradesco, 7, "03/09/2026")[1:]]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf(pages))


@pytest.mark.parametrize("split", [False, True])
def test_bradesco_tail_with_new_day(split):
    first = bradesco()
    tail = pair(bradesco, 7, "03/09/2026")
    result = parse_pdf_transactions(positioned_pdf([first, tail] if split else [first + tail]))
    assert projection(result)[1:] == [("2026-09-03", 7, "PIX AZUL", "0027", 1 + split),
                                      ("2026-09-03", -7, "PIX VERDE", "0028", 1 + split)]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_subtotal_label_does_not_remove_currency_or_change_fitid(tmp_path):
    original = positioned_pdf([santander()])
    variant = positioned_pdf([santander() + [(25, 635, "Total Débitos"), (400, 635, "9,91")]])
    _, a = convert(tmp_path / "a", original)
    _, b = convert(tmp_path / "b", variant)
    for tag in ("CURDEF", "FITID"):
        assert fields(a.read_text(encoding="cp1252"), tag) == fields(b.read_text(encoding="cp1252"), tag)


def split_bradesco(header, *extra):
    first = [c for c in bradesco() if c[1] != 450]
    second = [(25, 750, header), *(c for c in bradesco() if c[1] in (650, 450)),
              (25, 530, "03/09/2026"), (80, 530, "PIX OUTRO"), (270, 530, "1002"),
              (365, 530, "5,00"), (540, 530, "55,00")]
    return positioned_pdf([first + list(extra), [(x, y, "55,00" if y == 450 and t == "50,00" else t)
                                                for x, y, t in second]])


@pytest.mark.parametrize("identity", ["Ag: 0017 | CC: 0012346-6", "Ag: 0018 | CC: 0012345-6"])
def test_account(identity):
    assert len(parse_pdf_transactions(split_bradesco("Agência: 0017 Conta: 0012345-6")).transactions) == 2
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(split_bradesco(identity))


def test_history(tmp_path):
    header = "Ag: 0017 | CC: 0012345-6"
    raw = split_bradesco(header, (80, 553, "FAVORECIDO AZUL"), (80, 541, "LOTE VERDE"),
                         (80, 527, "Atendimento ao cliente"))
    assert projection(parse_pdf_transactions(raw))[0][2] == "PIX RECEBIDO FAVORECIDO AZUL LOTE VERDE"
    _, a = convert(tmp_path / "a", split_bradesco(header))
    _, b = convert(tmp_path / "b", raw)
    old, new = [fields(p.read_text(encoding="cp1252"), "FITID") for p in (a, b)]
    assert old[0] != new[0] and old[1] == new[1]


@pytest.mark.parametrize("bank", [bradesco, itau])
def test_opening(bank):
    cells = bank()
    if bank == bradesco:
        cells.remove((25, 570, "02/09/2026"))
    else:
        cells += [(30, 540, "02/09"), (95, 540, "Saldo anterior"), (510, 540, "0,00"),
                  *((x, y+130, t) for x, y, t in pair(itau, 7, "03/09")[1:])]
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(positioned_pdf([cells]))


@pytest.mark.parametrize("title", [True, False])
def test_itau_opening_conflict(title):
    cells = itau()
    if title:
        cells[0] = (25, 775, cells[0][2].replace("set", "abr"))
    else:
        cells[10] = (30, 610, "31/08")
    result = parse_pdf_transactions(positioned_pdf([cells]))
    assert result.parse_metrics["export_recommendation"] == "review_recommended"
    assert result.parse_metrics["document_period_unavailable"] == 1
    assert not result.parse_metrics["statement_validation_failed"]


@pytest.mark.parametrize("label,value", [("Total Débitos", "9,91"), ("Total de Débito", "9,91"),
                                          ("Total de Déb?tos", "9,91"), ("", "9,91"), ("Total Déb", "")])
def test_subtotal(label, value):
    extra = ([(25, 635, label)] if label else []) + ([(400, 635, value)] if value else [])
    raw = positioned_pdf([santander() + extra])
    if label in {"Total Débitos", "Total de Débito"}:
        assert parse_pdf_transactions(raw).parse_metrics["export_recommendation"] == "review_recommended"
    else:
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(raw)


@pytest.mark.parametrize("x", [25, 80])
def test_orphan(x):
    raw = positioned_pdf([santander() + [(x, 475, "03/09"), (125, 475, "PIX LOJA")]])
    if x == 25:
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(raw)
    else:
        assert projection(parse_pdf_transactions(raw))[0][2] == "PIX RECEBIDO 03/09 PIX LOJA"
