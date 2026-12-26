"""Synthetic native tables, from printed cells to downloaded files."""
from dataclasses import replace
from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter

from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.h3_finance.multiline_cells import HEADER, cells, neighbors
from tests.h3_finance.reader import observe
from tests.test_passive_conversion import cents
from tests.test_review_balances import change, review


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for key in ("TEXTRACT_ENABLED", "PDF_OCR_ENABLED", "AI_RECOVERY_BEDROCK_ENABLED"):
        monkeypatch.setenv(key, "false")
    monkeypatch.setenv("AI_RECOVERY_MODE", "off")


def delivered(state, export, book, memos, closing):
    expected = [(r.day, r.cents, r.memo) for r in book]
    for rows in (state["preview_transactions"], state["report_transactions"], export("csv")):
        assert [(r["date"], cents(r["amount"]), r["description"]) for r in rows] == expected
    sheet = export("xlsx")
    assert [("-".join(reversed(r[0].split("-"))), cents(r[2] or 0)-cents(r[3] or 0), r[1])
            for r in sheet["Conversao"][1:]] == expected
    assert [cents(r[1]) for r in sheet["Resumo"][1:3]] == [10000, closing]
    ofx = export("ofx")
    assert ofx["MEMO"] == memos
    assert ofx["ACCTID"] == ["123450"]
    assert [d[:8] for d in ofx["DTPOSTED"]] == [r.day.replace("-", "") for r in book]
    assert [cents(v) for v in ofx["TRNAMT"]] == [r.cents for r in book]
    assert [cents(v) for v in ofx["BALAMT"]] == [closing]
    assert len(set(ofx["FITID"])) == len(ofx["FITID"]) == len(book)
    return ofx


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
@pytest.mark.parametrize("make,variant", [(cells, 0), (cells, 1), (cells, 2), (neighbors, 2)])
def test_multiline_downloads_and_restoration(tmp_path, pro, make, variant):
    doc = make(variant)
    book = doc.expected
    if make == cells:
        memos = ["COMPRA LIVROS OFICINA AZUL 00.000.000/0000-00",
                 "CREDITO OFICINA LARANJA 11.111.111/1111-11", "TARIFA PLANO"]
        closing = 15175
    else:
        memos = [r.memo.replace("DOC ", "DOC: ") for r in book]
        closing = 16000
    with review(tmp_path, grid_pdf([doc.rows]), pro) as (initial, save, export, reopen):
        first = initial["preview_transactions"][0]
        original = delivered(reopen(), export, book, memos, closing)
        amount = {"credit": 12} if make == neighbors else {"debit": 12.75, "credit": None}
        save([change(first, **amount, description="COMPRA REVISTA")])
        edited = delivered(reopen(), export, (replace(book[0], memo="COMPRA REVISTA"), *book[1:]),
                           ["COMPRA REVISTA", *memos[1:]], closing)
        assert edited["FITID"][0] != original["FITID"][0]
        assert edited["FITID"][1:] == original["FITID"][1:]
        save([change(first, **amount, action="restore")])
        assert delivered(reopen(), export, book, memos, closing) == original


def test_page_boundaries_and_repeated_header():
    rows = neighbors(2).rows
    pages = [[cell for cell in rows if cell[2] < .35] + [("FIM DA PAGINA", .38, .90)],
             [("CABECALHO", .17, .05), *HEADER[4:], *(cell for cell in rows if cell[2] >= .35)]]
    result = parse_pdf_transactions(grid_pdf(pages))
    assert [r.description.replace(":", "") for r in result.transactions] == [r.memo for r in neighbors(0).expected]
    assert [r.source_page for r in result.canonical_transactions] == [1, 1, 2, 2, 2]
    for r in result.canonical_transactions:
        assert r.source_regions and all(region.page == r.source_page for region in r.source_regions)


@pytest.mark.parametrize("text,x,y", [
    ("SEM DONO", .38, .305), ("DOC: 9101", .17, .305), ("999", .61, .292),
    ("OUTRA CONTA", .38, .492), ("Aviso: confira", .17, .492), ("EXTERNO", .38, .78),
])
def test_do_not_invent_ownership(text, x, y):
    raw = grid_pdf([(*neighbors(0).rows, (text, x, y))])
    result = parse_pdf_transactions(raw)
    assert [r.description.replace(":", "") for r in result.transactions] == [r.memo for r in neighbors(0).expected]


@pytest.mark.parametrize("fragment", ["SEM VINCULO", "PIX TERCEIRO", "AVULSO TERCEIRO"])
def test_empty_party_cannot_reuse_a_word_from_the_memo(fragment):
    page = [(text, x, .474 if text == "PIX AVULSO" else y) for text, x, y in neighbors(0).rows]
    result = parse_pdf_transactions(grid_pdf([[*page, (fragment, .38, .486)]]))
    assert result.transactions[-1].description == "PIX AVULSO"
    assert "manual_review_recommended" in result.canonical_transactions[-1].warnings


@pytest.mark.parametrize("title", ["Lançamentos futuros", "Total do dia", "Limite da conta", "Saldo disponível",
                                   "Débitos agendados", "Extrato do dia", "Lançamentos agendados"])
def test_detached_heading_is_not_a_cell(title):
    page = [*neighbors(0).rows, (title, .17, .292)]
    result = parse_pdf_transactions(grid_pdf([page]))
    assert [r.description.replace(":", "") for r in result.transactions] == [r.memo for r in neighbors(0).expected]


def test_real_history_can_contain_a_heading():
    page = [("JUROS LIMITE DA CONTA" if text == "PIX AVULSO" else text, x, y)
            for text, x, y in neighbors(2).rows]
    result = parse_pdf_transactions(grid_pdf([page]))
    assert result.transactions[-1].description == "JUROS LIMITE DA CONTA"
    assert result.transactions[0].description == "PIX DOC: 9101 CASA LAGO AZUL 101"


@pytest.mark.parametrize("label", ["DOC: 9101", "DOC. 9101", "DOC 9101", "COMPLEMENTO"])
def test_two_possible_owners_require_review(label):
    page = [(text, x, .304 if abs(y-.33) < .001 else y)
            for text, x, y in neighbors(0).rows if "9101" not in text]
    result = parse_pdf_transactions(grid_pdf([[*page, (label, .17, .295)]]))
    first, second = result.canonical_transactions[:2]
    assert first.description == "PIX CASA LAGO AZUL 101"
    assert second.description == "PIX DOC: 9102 LOJA VALE VERDE 102"
    assert all("manual_review_recommended" in row.warnings for row in (first, second))
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("prefix", ["SALDO ANTERIOR", "SALDO INICIAL", "Agência 1234 Conta 1234-9",
                                    "(SALDO ANTERIOR)", "SALDO-ANTERIOR", "TOTALSALDO ANTERIOR"])
def test_detached_label_cannot_reclassify_a_posting(prefix):
    doc = neighbors(0)
    out = observe("grid", [*doc.rows, (prefix, .17, .268)])
    assert out.entries == out.parsed == doc.expected
    assert (out.opening, out.closing) == (10000, 16000)


def with_rule(pages, index, y):
    writer = PdfWriter(clone_from=PdfReader(BytesIO(grid_pdf(pages))))
    stream = writer.pages[index]["/Contents"]
    stream.set_data(stream.get_data() + f"\nq 0 0 0 RG 10 {y} m 980 {y} l S Q".encode())
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("empty", ["before", "between", "margin"])
def test_physical_pages_with_same_dates_amounts_and_anchor_text(empty):
    first = [cell for cell in neighbors(2).rows if cell[2] < .35]
    second = [*HEADER[4:], *[(text.replace("910", "990").replace("CASA", "ALFA").replace("LOJA", "BETA"), x, y)
                             for text, x, y in first if y > .23],
              ("03/06/2024", .05, .55), ("SALDO TOTAL DISPONIVEL DIA", .17, .55),
              ("148,00", .90, .55), ("Saldo da conta corrente", .05, .74)]
    pages = [first, second]
    pages.insert({"before": 0, "between": 1, "margin": 2}[empty], [])
    raw = with_rule(pages, 2, 780) if empty == "margin" else grid_pdf(pages)
    result = parse_pdf_transactions(raw)
    assert [r.description for r in result.transactions] == [
        "PIX DOC: 9101 CASA LAGO AZUL 101", "PIX DOC: 9102 LOJA VALE VERDE 102",
        "PIX DOC: 9901 ALFA LAGO AZUL 101", "PIX DOC: 9902 BETA VALE VERDE 102",
    ]
    assert [r.source_page for r in result.canonical_transactions] == [
        i for i, page in enumerate(pages, 1) if page for _ in range(2)]
    assert all(region.page == r.source_page for r in result.canonical_transactions for region in r.source_regions)


def test_rule_separates_two_close_anchors():
    page = [(text, x, .304 if abs(y-.33) < .001 else y)
            for text, x, y in neighbors(0).rows if "9101" not in text]
    # The text is nearer the second date, but above the printed row boundary.
    result = parse_pdf_transactions(with_rule([[*page, ("DOC: 9101", .17, .295)]], 0, 561))
    assert [r.description.replace(":", "") for r in result.transactions] == [r.memo for r in neighbors(0).expected]


@pytest.mark.parametrize("doc", ["DOC: AB123", "DOC nº 8888", "DOC: 9101-9"])
def test_different_document_markers_do_not_merge(doc):
    result = parse_pdf_transactions(grid_pdf([[*neighbors(0).rows, (doc, .17, .292)]]))
    assert result.transactions[0].description == "PIX DOC: 9101 CASA LAGO AZUL 101"
    assert "manual_review_recommended" in result.canonical_transactions[0].warnings


@pytest.mark.parametrize("offset", [-.012, .012])
def test_one_sided_fragment_stays_before_the_document(offset):
    page = [*neighbors(0).rows, ("ANEXO", .38, .28+offset)]
    result = parse_pdf_transactions(grid_pdf([page]))
    party = "ANEXO CASA LAGO AZUL" if offset < 0 else "CASA LAGO AZUL ANEXO"
    assert result.transactions[0].description == f"PIX DOC: 9101 {party} 101"
    assert result.transactions[1].description == "PIX DOC: 9102 LOJA VALE VERDE 102"


@pytest.mark.parametrize("y", [400, 50])
def test_interior_path_on_textless_page_is_not_a_margin_rule(y):
    from app.application.errors import PdfFinancialValidationError

    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(with_rule([neighbors(2).rows, []], 1, y))
