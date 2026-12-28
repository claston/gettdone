"""Amounts and histories are defined before placement or fragmentation."""
import re
from random import Random

import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.positioned_cash_statements import positioned_pdf
from tests.test_bradesco_monthly_history import money

MODEL = (("28/12/2030", "TAXA NORTE", -123456, "0047"),
         ("02/01/2031", "RECEBIMENTO", 123456, "0048"))
PERIOD = ("2030-12-24", "2031-01-08")


def statement(model=MODEL, *, issued="08/01/2031", section="", dated=True, other=1200,
              continuation=False, fragment=False, seed=0, unit="R$", extra_unit="R$",
              after=False, before=False, account=False, separate=False, wrap=0, detail="",
              interval="24/12/2030 e 08/01/2031", error=0, orphan=False, shade=False, indent=17):
    def line(y, *items):
        return [(x, y, text) for x, text in zip((24, 99, 264, 351, 433, 524), items) if text]

    def columns(y, currency):
        return line(y, "Data", "Lançamento", "Dcto.", *[f"{s} ({currency})" for s in ("Crédito", "Débito", "Saldo")])

    def value(cents):
        return f"{cents / 100:,.2f}".translate(str.maketrans(".,", ",."))

    head = [(24, 780, "Bradesco net empresa Extrato Mensal / Por Período"),
            (24, 760, "Extrato de: Ag: 4321 | CC: 00976-1 | Entre " + interval),
            (24, 741, "Data da operação: " + issued)]
    pages = [head + columns(713, unit) + line(685 if not before else 666, "23/12/2030", "SALDO ANTERIOR", "", "", "", "20,00")]
    balance = 2000
    for i, (day, history, cents, ref) in enumerate(model):
        if continuation and i == 1:
            pages.append([])
        y = 650 - 24 * i
        balance += cents
        pages[-1] += line(y, day, history if not before or i else "", ref, value(cents) if cents > 0 else "",
                          value(cents) if cents < 0 else "", value(balance))
        if not i and before:
            pages[-1] += [(99, y + 5, "TAXA"), (99, y - 5, "NORTE")]
        if not i and detail:
            pages[-1].append((99 + indent, y - wrap, detail))
    cr = sum(max(t[2], 0) for t in model)
    db = sum(min(t[2], 0) for t in model)
    pages[-1] += line(520, "", "Total", "", value(cr + error), value(db), value(balance))
    if orphan:
        pages[-1].append((264, 565, "0091"))
    if after:
        pages[-1] += line(495, "04/01/2031", "AJUSTE", "0050", "7,00", "", "27,00")
        pages[-1] += line(463, "04/01/2031", "AJUSTE", "0051", "", "-7,00", "20,00")
    if section:
        if separate:
            pages.append([])
        pages[-1].append((24, 412, section))
        if account:
            pages[-1].append((24, 398, "Ag: 4321 | CC: 00977-2"))
        pages[-1] += columns(374, extra_unit)
        pages[-1] += line(348, "10/01/2031", "SALDO ANTERIOR", "", "", "", money(other))
        pages[-1] += line(321, "11/01/2031" if dated else "", "OUTRO", "0099", "2,00", "", money(other + 200))
        pages[-1] += line(288, "", "Total", "", "2,00", "0,00", money(other + 200))
    if fragment:
        rng = Random(seed)
        for page in pages:
            cells = []
            for x, y, s in page:
                if re.fullmatch(r"[-\d.,]+", s):
                    for char in s:
                        cells.append((x, y, char))
                        x += 4.45 if char.isdigit() else 2.67 if char == "-" else 2.23
                else:
                    cells.append((x, y, s))
            rng.shuffle(cells)
            page[:] = cells
    raw = positioned_pdf(pages)
    if shade:
        from io import BytesIO

        from pypdf import PdfReader, PdfWriter

        writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
        stream = writer.pages[0]["/Contents"]
        bottom, height = (634, 23) if shade is True else shade
        stream.set_data(f"q 0.9 g 15 {bottom} 565 {height} re f Q\n".encode() + stream.get_data())
        out = BytesIO()
        writer.write(out)
        return out.getvalue()
    return raw


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def check(model=MODEL, *, period=PERIOD, **options):
    result = parse_pdf_transactions(statement(model, **options))
    assert [(t.date, t.description, round(t.amount * 100), t.external_reference_id)
            for t in result.canonical_transactions] == [
        ("-".join(reversed(d.split("/"))), h, c, ref) for d, h, c, ref in model]
    m = result.parse_metrics
    assert (m["document_start"], m["document_end"]) == period
    assert m["verified_closing_balance"] == (2000 + sum(t[2] for t in model)) / 100
    assert m["financial_controls_validated"] == 1
    assert m["export_recommendation"] == "safe_to_export"
    return result


@pytest.mark.parametrize("options", [
    {"issued": "13/02/2031"}, {"section": "Últimos Lançamentos"},
    {"section": "Últimos Lançamentos", "dated": False, "separate": True},
    {"continuation": True}, {}, {"section": "Últimos Lançamentos", "other": -240},
    {"section": "Lançamentos Futuros", "dated": False, "separate": True}, {"fragment": True},
    {"before": True}, {"fragment": True, "seed": 56, "continuation": True},
], ids=["MS-01", "MS-02", "MS-03", "MS-04", "MS-05", "MS-06", "MS-07", "MS-08", "MS-09", "MS-16"])
def test_equivalent_primary_table(options):
    result = check(**options)
    if options.get("section"):
        main, annex = result.document_parts
        assert main["included_in_statement"] and not annex["included_in_statement"]
        assert annex["document_type"] == "additional_entries"
        assert annex["reason"] and len(annex["occurrences"]) == 1
        assert annex["occurrences"][0]["page"] == (2 if options.get("separate") else 1)
    assert result.parse_metrics["posting_currency"] == "BRL"


def test_generated_compensating_pairs_and_physical_permutations():
    rng = Random(617)
    for i in range(14):
        cents = rng.randrange(1, 300000)
        pair = (("03/01/2031", "ESTORNO", cents, "0060"), ("03/01/2031", "TARIFA", -cents, "0061"))
        check(MODEL + pair * (1 + i % 2), fragment=bool(i % 2), seed=i, continuation=bool(i % 3),
              section=rng.choice(["", "Agendamentos", "Últimos Lançamentos"]), dated=bool(i % 4))


@pytest.mark.parametrize("title", ["TOTAL", "ÚLTIMOS LANÇAMENTOS", "SALDO", "INVESTIMENTOS"])
def test_ms11_title_in_history_is_a_posting(title):
    check((("28/12/2030", title, *MODEL[0][2:]), MODEL[1]))


@pytest.mark.parametrize("options", [
    {"after": True}, {"section": "Últimos Lançamentos", "after": True},
    {"section": "Últimos Lançamentos", "account": True}, {"orphan": True},
    {"section": "Outro extrato"}, {"wrap": 12, "detail": "SEM PROVA"},
    {"wrap": 14, "detail": "LOTE 0047"},
])
def test_ms15_do_not_hide_or_reassign_uncertain_rows(options):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(**options))


@pytest.mark.parametrize("gap,detail,shade", [(12, "DETALHE DOC 0047", False), (14, "DETALHE DOC 0047", False),
                                             (12, "DETALHE NORTE", True)])
def test_indented_detail_belongs_to_the_documented_row(gap, detail, shade):
    a, b = parse_pdf_transactions(statement(wrap=gap, detail=detail, shade=shade)).canonical_transactions
    assert (a.description, b.description) == ("TAXA NORTE " + detail, "RECEBIMENTO")


@pytest.mark.parametrize("fault", ["isolated_sign", "orphan_digits", "currency", "account", "residual"])
def test_unassigned_financial_evidence_blocks_automatic_selection(monkeypatch, fault):
    render = positioned_pdf

    def damage(pages):
        if fault == "isolated_sign":
            pages[0].append((340, 626, "-"))
        if fault == "orphan_digits":
            pages[0].append((332, 626, "98"))
        if fault == "currency":
            pages[0].append((25, 728, "Moeda: USD"))
        if fault == "account":
            pages[0].append((25, 395, "Conta: 09123-4"))
        if fault == "residual":
            pages[0].append((265, 476, "0059"))
        return render(pages)

    monkeypatch.setattr(__name__ + ".positioned_pdf", damage)
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(section="Últimos Lançamentos"))


def test_schedule_on_separate_page_is_not_a_new_statement():
    result = check(section="Agendamentos", separate=True, dated=True)
    assert result.document_parts[-1]["role"] == "scheduled"


@pytest.mark.parametrize("gap,lines", [
    (20, [(0, "TAXA"), (-12, "DETALHE NORTE")]),
    (26, [(15, "TAXA"), (5, "LOJA"), (-5, "SETOR"), (-15, "DETALHE NORTE")]),
    (30, [(15, "TAXA"), (5, "LOJA"), (-5, "SETOR"), (-15, "DETALHE NORTE")]),
])
def test_multiline_paragraph_keeps_its_indented_last_line(monkeypatch, gap, lines):
    render = positioned_pdf

    def paragraph(pages):
        cells = [(x, 650 - gap if y == 626 else y, text) for x, y, text in pages[0] if text != "TAXA NORTE"]
        cells.extend((116 if i else 99, 650 + dy, text) for i, (dy, text) in enumerate(lines))
        return render([cells[::-1]])

    monkeypatch.setattr(__name__ + ".positioned_pdf", paragraph)
    a, b = parse_pdf_transactions(statement()).canonical_transactions
    assert a.description == " ".join(text for _, text in lines)
    assert b.description == "RECEBIMENTO"


def test_repeated_closed_grid_cannot_silently_truncate_the_document(monkeypatch):
    render = positioned_pdf
    monkeypatch.setattr(__name__ + ".positioned_pdf", lambda pages: render([*pages, *pages]))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement())


def test_conflicting_totals_in_primary_still_require_review():
    result = parse_pdf_transactions(statement(section="Últimos Lançamentos", dated=False, error=1))
    assert result.parse_metrics["financial_controls_validated"] == 0
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_no_currency_borrowed_from_an_independent_section():
    assert not check(unit="", section="Últimos Lançamentos").parse_metrics.get("posting_currency")
    assert check(extra_unit="USD", section="Últimos Lançamentos").parse_metrics["posting_currency"] == "BRL"
