"""Temporal evidence is local to a statement, never a serial neighbour or a memo."""
from copy import deepcopy
from random import Random

import pytest

from app.application import pdf_parser
from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.h3_finance.oracle import signature
from tests.h3_finance.reader import observe
from tests.h3_finance.sicoob import ledger, posting_cells
from tests.test_recovery_sweep_ocr import extraction
from tests.test_sicoob_statement_context import modern_cells, parse_cells


def permute(blocks, seed):
    rng = Random(seed)
    nodes = list(deepcopy(blocks))
    rng.shuffle(nodes)
    for node in nodes:
        for edge in node.get("Relationships", ()):
            rng.shuffle(edge["Ids"])
    return tuple(nodes)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("descending", [False, True])
@pytest.mark.parametrize("same_day", [False, True])
def test_physical_identity_survives_accounting_reversal(representation, descending, same_day):
    cells = modern_cells(descending=descending, same_day=same_day)
    expected_order = [3, 2, 1] if descending else [1, 2, 3]
    identities = []
    for seed in (None, 17, 82):
        if seed is not None:
            Random(seed).shuffle(cells)
        options = {}
        if representation == "ocr":
            options["pdf_parser"] = lambda *a, **kw: parse_cells(cells, "ocr")
        result = build_default_conversion_pipeline().run(
            filename="grade.pdf", raw_bytes=grid_pdf([cells]), analysis_id="grade", **options)
        preview = result.analysis_data.preview_transactions
        assert [r.amount for r in preview] == [50, -10, -10]
        assert [r.source_sequence for r in preview] == expected_order
        physical = [r.amount for r in result.publication.by_sequence if r is not None]
        assert physical == ([-10, -10, 50] if descending else [50, -10, -10])
        identities.append([r.transaction_id for r in preview])
    assert len(set(identities[0])) == 3
    assert identities[0] == identities[1] == identities[2]


@pytest.mark.parametrize("kind", ["quoted_period", "period_order", "agenda", "fragment"])
@pytest.mark.parametrize("seed", [17, 82, 101])
def test_graph_order_preserves_the_printed_book(kind, seed):
    doc = ledger(kind, 1, 4321, year=2038, crossing=kind == "period_order")
    blocks = permute(doc.rows[1], seed)
    out = observe("ocr", ("text", blocks))
    assert signature(out.entries) == signature(doc.expected)
    assert signature(out.parsed) == signature(doc.expected[::-1] if kind == "agenda" else doc.expected)
    assert (out.account, out.opening, out.closing) == ("58002-4", 25600, 27973)
    assert out.checks == 2 and out.validated and out.scheduled == doc.scheduled
    lines = [node for node in blocks if node["BlockType"] == "LINE" and node["Page"] == 1]
    assert out.cells == posting_cells(lines)


def altered_header(*fields, memo="PIX RECEBIDO", full=False, month=7, year=2026):
    cells = modern_cells(month=month, year=year)
    return [(memo if text == "PIX RECEBIDO" else
             f"{text}/{year}" if full and text in ("01/07", "02/07") else text, x, y)
            for text, x, y in cells if y != .17] + list(fields)


PERIOD = "01/07/2026 - 31/07/2026"
QUOTE = "Período: 01/07/2024 - 31/07/2024"


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("header", [
    [("Período:", .05, .17), (PERIOD, .45, .17)],
    [("Período:", .05, .17), ("01/07/2026", .27, .171), ("até", .42, .17), ("31/07/2026", .55, .169)],
    [("Período: " + PERIOD, .05, .17), ("Período: " + PERIOD, .05, .19)],
    [("Período: " + PERIOD, .05, .17), ("Emitido em 03/08/2028", .78, .17)],
])
def test_only_the_header_can_date_the_ledger(representation, header):
    cells = altered_header(*header, memo=QUOTE)
    Random(81).shuffle(cells)
    result = parse_cells(cells, representation)
    assert [(tx.date, tx.amount) for tx in result.transactions] == [
        ("2026-07-01", 50), ("2026-07-02", -10), ("2026-07-02", -10)]
    assert "2024" in result.transactions[0].description
    assert result.parse_metrics["financial_controls_validated"] == 1


@pytest.mark.parametrize("fields", [
    [], [("Período:", .05, .17), (PERIOD, .4, .10)],
    [("Período:", .05, .17), ("Emissão:", .21, .17), (PERIOD, .4, .17)],
    [("Período:", .05, .17), (PERIOD, .4, .17), ("01/07/2024 - 31/07/2024", .65, .17)],
    [("Vencimento: 01/07/2024", .3, .17)], [("Período: " + PERIOD, .24, .71)],
])
def test_missing_displaced_or_ambiguous_header_never_uses_a_quote(fields):
    with pytest.raises(InvalidFileContentError):
        parse_cells(altered_header(*fields, memo=QUOTE), "ocr")


def test_full_days_remain_readable_without_a_header():
    parsed = parse_cells(altered_header(memo=QUOTE, full=True), "ocr")
    assert [t.date for t in parsed.transactions] == ["2026-07-01", "2026-07-02", "2026-07-02"]


def test_isolated_stamp_and_balance_above_period_do_not_start_a_posting():
    stamps = [("01/08/2028", .05, .092), ("Saldo disponível", .52, .116), ("R$ 400,00", .84, .116)]
    result = parse_cells(stamps + modern_cells(), "ocr")
    assert [t.date for t in result.transactions] == ["2026-07-01", "2026-07-02", "2026-07-02"]


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_remote_print_margin_does_not_belong_to_period_field(representation):
    cells = [*modern_cells(), ("Margem da impressão", .09, 1.04)]
    result = parse_cells(cells, representation)
    assert [t.date for t in result.transactions] == ["2026-07-01", "2026-07-02", "2026-07-02"]


@pytest.mark.parametrize("year", [2026, 2027])
def test_page_number_survives_reordered_intermediate_pages(year):
    first = [cell for cell in modern_cells() if cell[2] < .41]
    second = [cell for cell in modern_cells(year=year) if cell[2] < .21 or .41 < cell[2] < .64]
    source = extraction(first)
    source.pages.insert(0, extraction(second, page=2).pages[0])
    result = pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
    assert [t.date for t in result.transactions] == ["2026-07-01", f"{year}-07-02", f"{year}-07-02"]
    assert [t.description for t in result.transactions] == ["PIX RECEBIDO", "PAGAMENTO TESTE", "PAGAMENTO TESTE"]
    assert [t.source_page for t in result.canonical_transactions] == [1, 2, 2]
    assert [page.page_number for page in source.pages] == [2, 1]


@pytest.mark.parametrize("representation", ["native", "ocr"])
def test_split_footer_can_contradict_but_never_supply_a_period(representation):
    cells = modern_cells() + [("Período:", .05, .79), ("01/07/2024 - 31/07/2024", .38, .79)]
    with pytest.raises(InvalidFileContentError):
        parse_cells(cells, representation)


@pytest.mark.parametrize("year", ["2027", "20?7"])
def test_later_declaration_resets_year_even_beside_issue_date(year):
    first = [cell for cell in modern_cells() if cell[2] < .41]
    last = [cell for cell in modern_cells() if cell[2] < .17 or cell[2] == .21 or cell[2] > .41]
    last += [("Período: " + PERIOD.replace("2026", year), .05, .17), ("Emitido em 03/08/2028", .78, .17)]
    source = extraction(first)
    source.pages.append(extraction(last, page=2).pages[0])
    if "?" in year:
        with pytest.raises(InvalidFileContentError):
            pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
        return
    result = pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
    assert [t.date for t in result.transactions] == ["2026-07-01", "2027-07-02", "2027-07-02"]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


def test_leap_day_requires_a_unique_civil_date():
    cells = altered_header(("29/02/2024 - 01/03/2024", .4, .17), ("Período:", .05, .17))
    cells = [({"01/07": "29/02", "02/07": "01/03"}.get(text, text), x, y) for text, x, y in cells]
    parsed = parse_cells(cells, "ocr")
    assert [t.date for t in parsed.transactions] == ["2024-02-29", "2024-03-01", "2024-03-01"]
    with pytest.raises(InvalidFileContentError):
        parse_cells([(t.replace("2024", "2023"), x, y) for t, x, y in cells], "ocr")


def two_pages(pages, representation):
    if representation == "native":
        return pdf_parser.parse_pdf_transactions(grid_pdf(pages))
    source = extraction(pages[0])
    source.pages.append(extraction(pages[1], page=2).pages[0])
    return pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("shuffled", [False, True])
def test_period_on_a_continuation_without_column_titles(representation, split, shuffled):
    page = modern_cells(year=2036, expiry=False)
    first = [cell for cell in page if cell[2] < .41] + [("Página 1/2", .05, .94)]
    second = [cell for cell in page if cell[2] < .17 or .41 < cell[2] < .64] + [("Página 2/2", .05, .94)]
    header = ([("Período:", .05, .17), ("01/07/2037", .27, .17), ("até", .42, .17), ("31/07/2037", .55, .17)]
              if split else [("Período: 01/07/2037 até 31/07/2037", .05, .17)])
    later = sorted(second + header, key=lambda c: (c[2], c[1]))
    if shuffled:
        Random(55).shuffle(later)
    result = two_pages([first, later], representation)
    assert [t.date for t in result.transactions] == ["2036-07-01", "2037-07-02", "2037-07-02"]
    assert [(t.description, t.amount) for t in result.transactions[1:]] == [("PAGAMENTO TESTE", -10)] * 2
    assert [t.source_page for t in result.canonical_transactions] == [1, 2, 2]
    assert result.parse_metrics["export_recommendation"] == "review_recommended"


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("summary", [False, True])
def test_memo_on_a_continuation_cannot_open_a_period(representation, summary):
    page = modern_cells(year=2036, expiry=False)
    first = [(t + "/2036" if t == "01/07" else t, x, y) for t, x, y in page if y < .41 and y != .17]
    second = [cell for cell in page if cell[2] < .17 or .41 < cell[2] < (.93 if summary else .64)]
    second.append(("Período: 01/07/2030 - 31/07/2030", .24, .458))
    with pytest.raises(InvalidFileContentError):
        two_pages([first, sorted(second, key=lambda c: (c[2], c[1]))], representation)


@pytest.mark.parametrize("representation", ["native", "ocr"])
@pytest.mark.parametrize("missing", [False, True])
def test_separate_months_retain_their_own_header_when_objects_move(representation, missing):
    pages = [modern_cells(), modern_cells(month=8, opening=130, descending=True)]
    for page in pages:
        page[5], page[6] = page[6], page[5]
    if missing:
        pages[1][-1] = ("Página 1/2", .05, .94)
    result = two_pages(pages, representation)
    assert [t.date for t in result.transactions] == [
        f"2026-{month:02}-{day:02}" for month in (7, 8) for day in (1, 2, 2)]
    assert [row.source_page for row in result.canonical_transactions] == [1] * 3 + [2] * 3
    assert result.parse_metrics["statement_blocks_count"] == 2
    assert result.parse_metrics["financial_controls_validated"] == int(not missing)
    if missing:
        assert result.parse_metrics["partial_statement"] == 1
        assert result.parse_metrics["export_recommendation"] == "review_recommended"


PROFILES = {
    "santander_app": ("Aplicativo Santander Empresas", "Valor (R$)", .19, .72),
    "pagme": ("PAGME PAGAMENTOS CONTAPAG", "Lançamento (R$)", .38, .72),
    "caixa_enriched": ("gerenciador.caixa.gov.br/empresa/dashboard/extrato/historico-enriquecido", "Valor", .26, .65),
}


def columns(profile, header, memo, token):
    title, label, x, value = PROFILES[profile]
    return [(title, .04, .02), ("Extrato de conta corrente", .04, .05),
            ("Agência: 1234 Conta: 123456-7", .04, .08), (header, .04, .12),
            ("Saldo anterior", x, .16), ("100,00", .88, .16),
            ("Data", .05, .20), ("Histórico", x, .20), (label, value, .20), ("Saldo (R$)", .88, .20),
            (token, .05, .30), (memo, x, .30), ("50,00", value, .30), ("150,00", .88, .30)]


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("header,memo", [
    ("Emitido em 02/01/2028", "PIX"),
    ("Vencimento: 02/01/2028", "PIX"),
    ("Extrato", "PIX CONTRATO 02/01/2028"),
    ("Agendado para 02/01/2028", "PIX"),
])
def test_unrelated_year_cannot_supply_a_short_day(profile, header, memo):
    with pytest.raises(InvalidFileContentError):
        parse_cells(columns(profile, header, memo, "03/07"), "ocr")


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("day", ["03/07", "03/07/2026"])
def test_date_column_and_declared_period_outrank_memo(profile, day):
    result = parse_cells(columns(profile, "Período: " + PERIOD, "PIX CONTRATO 02/01/2028", day), "ocr")
    assert result.layout.layout_name == profile + "_printed_cash_columns_v1"
    assert [(t.date, t.amount) for t in result.transactions] == [("2026-07-03", 50)]
    assert result.parse_metrics["verified_closing_balance"] == 150
