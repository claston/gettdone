"""Monthly account with no individual balances. The investment book is separate."""
import pytest

from app.application.errors import PdfFinancialValidationError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf

HEADER = (("data", .03), ("descrição", .12), ("entradas R$", .50), ("saídas R$", .65), ("saldo R$", .80))
EXPECTED = [
    ("2026-09-02", "PIX ALFA", 100),
    ("2026-09-02", "PIX ALFA", 100),
    ("2026-09-02", "Apl Aplic Aut Mais", -200),
    ("2026-09-04", "PAGAMENTO BETA", -50),
    ("2026-09-04", "Res Aplic Aut Mais", 50),
]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")


def statement(*, cash_only=False, individual=False, replace=None, extra=(), extra_first=(), shuffled=False,
              cover=None, tail=()):
    def header(n):
        counter = f"{n + bool(cover):03d}|{2 + bool(cover) + bool(tail):03d}"
        return [(f"extrato mensal Itau ag 1234 cc 56789-0 set 2026 {counter}", .03, .03),
                *((text, x, .22) for text, x in HEADER)]

    first = header(1) + [
        ("01. Conta Corrente e Aplicações Automáticas", .03, .06),
        ("saldo em 31/08/26 R$ 1.000,00 saldo em 30/09/26 R$ 1.150,00", .03, .09),
        ("entradas (créditos) total R$ 200,00", .03, .12),
        ("saídas (débitos) total R$ 50,00", .03, .15),
        ("31/08", .03, .26), ("Saldo anterior", .12, .26), ("1.000,00", .80, .26),
        ("02/09", .03, .30), ("PIX ALFA", .12, .30), ("100,00", .51, .30),
        *extra_first,
    ]
    if individual:
        first.append(("1.100,00" if cash_only else "110,00", .80, .30))
    second = header(2) + [
        ("PIX ALFA", .12, .26), ("100,00", .51, .26),
        ("04/09", .03, .40), ("PAGAMENTO BETA", .12, .40), ("50,00-", .66, .40),
        ("Saldo em C/C", .12, .54), ("1.150,00" if cash_only else "10,00", .80, .54),
        ("Saldo final", .12, .58), ("1.150,00", .80, .58),
        ("02. Investimentos | CDB Renda Fixa", .03, .74),
        ("05/09", .03, .78), ("Posição patrimonial", .12, .78), ("700,00", .51, .78),
        *extra,
    ]
    if not cash_only:
        second.extend([
            ("Apl Aplic Aut Mais", .12, .30), ("200,00-", .66, .30),
            ("SALDO APLIC AUT MAIS", .12, .34), ("1.190,00", .80, .34),
            ("Res Aplic Aut Mais", .12, .44), ("50,00", .51, .44),
            ("SALDO APLIC AUT MAIS", .12, .48), ("1.140,00", .80, .48),
            ("totalizador de aplicações automáticas entrada R$ saída R$", .03, .62),
            ("na conta corrente (1) 50,00 200,00-", .03, .65),
        ])
    changes = replace or {}
    pages = [first, second]
    if cover:
        pages.insert(0, [(f"extrato mensal Itau {cover} 001|003", .03, .03),
                         ("01. Conta Corrente e Aplicações Automáticas", .03, .06),
                         ("Saldo consolidado em 30/09/26 R$ 1.150,00", .03, .12)])
    if tail:
        pages.append([header(3)[0], *tail])
    order = (lambda c: (-c[1], c[2])) if shuffled else (lambda c: (c[2], c[1]))
    return grid_pdf([[(changes.get(t, t), x, y) for t, x, y in sorted(page, key=order)
                      if changes.get(t, t)] for page in pages])


@pytest.mark.parametrize("cash_only", [True, False])
@pytest.mark.parametrize("individual", [True, False])
def test_monthly_cash_and_positions(cash_only, individual):
    result = parse_pdf_transactions(statement(cash_only=cash_only, individual=individual))
    expected = [EXPECTED[i] for i in (0, 1, 3)] if cash_only else EXPECTED
    assert [(r.date, r.description, r.amount) for r in result.transactions] == expected
    assert result.parse_metrics["selected_parser"] == "layout_specific_itau_monthly_native"
    key = "derived_opening_balance" if not individual and not cash_only else "native_cash_opening_balance"
    assert result.parse_metrics[key] == (1000 if cash_only else 10)
    assert result.parse_metrics["native_cash_closing_balance"] == (1150 if cash_only else 10)
    assert [r.source_page for r in result.canonical_transactions] == [1] + [2] * (len(expected) - 1)
    assert all(r.source_regions for r in result.canonical_transactions)
    if not individual:
        assert all(r.running_balance is None for r in result.canonical_transactions)


@pytest.mark.parametrize("changes", [
    {"1.190,00": "1.190,01"}, {"10,00": "10,01"}, {"04/09": "??/09"}, {"04/09": "01/09"},
    {"Apl Aplic Aut Mais": "Res Aplic Aut Mais"}, {"PAGAMENTO BETA": "Posição patrimonial"},
    {"na conta corrente (1) 50,00 200,00-": "na conta corrente (1) 50,01 200,00-"},
    {"entradas (créditos) total R$ 200,00": "entradas (créditos) total R$ 200,01"},
])
def test_aggregate_cannot_release_uncertain_grid(changes):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(replace=changes))


@pytest.mark.parametrize("extra", [
    [("03/0?", .03, .28)],
    [("Referência sem dono", .12, .28)],
    [("Lançamentos futuros", .03, .28)],
    [("Conta Corrente | Lançamentos futuros", .03, .17)],
    [("Conta Corrente | Lançamentos futuros (previstos)", .03, .17)],
    [("Saldo a liberar", .12, .37), ("20,00", .51, .37)],
    [("08/09", .03, .60), ("PIX TARDIO", .12, .60), ("80,00", .51, .60)],
    [("PIX OMITIDO", .12, .37), ("90,0?", .51, .37)],
    [("1", .49, .26)],
    [("-", .505, .26)],
    [("ag 9999 cc 56789-0", .03, .06)],
])
def test_unbound_evidence_does_not_disappear_between_controls(extra):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(extra=extra))


@pytest.mark.parametrize("header", [
    "ag. 1234 c/c 56789-9", "ag: 1234 cc: 56789-9", "agência 1234 conta 56789-9",
    "cc 56789-9", "ag 1234 cc 56789-0 out 2026", "agência 8888", "ag 1234 cc 56789-0 10/2026",
])
def test_no_inheritance_across_another_scope(header):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(cash_only=True, replace={
            "extrato mensal Itau ag 1234 cc 56789-0 set 2026 002|002": f"extrato mensal Itau {header} 002|002"}))


def test_consolidated_cover_and_later_cash_section():
    result = parse_pdf_transactions(statement(cover="ag 1234 cc 56789-0 set 2026"))
    assert [r.source_page for r in result.canonical_transactions] == [2, 3, 3, 3, 3]
    for scope in ("ag. 1234 c/c 56789-9 set 2026", "agência 1234 conta 56789-9", "ag 1234 cc 56789-0 out 2026"):
        with pytest.raises(PdfFinancialValidationError):
            parse_pdf_transactions(statement(cover=scope))
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(tail=[("Conta Corrente | Movimentação", .03, .1), ("07/09", .03, .27),
                                               ("PIX NOVO", .12, .27), ("200,00", .51, .27)]))


@pytest.mark.parametrize("changes", [
    {"100,00": value} for value in ("- 100,00", "100,00 -", "100,00 D", "(100,00)", "1 100,00")
] + [{"50,00-": value} for value in ("+ 50,00", "50,00 +", "50,00 C")] + [
    {"PIX ALFA": value} for value in ("(+) TOTAL DE ENTRADAS", "Lançamentos futuros", "RESUMO DE CRÉDITOS",
                                       "CDB | Posição de Investimentos", "Lançamentos futuros (previstos)",
                                       "PIX AGENDADO PENDENTE DE EFETIVAÇÃO",
                                       "Ativos financeiros", "Rendimento previsto", "Valor aplicado")
] + [{"31/08": "03/09"}, {"Saldo em C/C": "Saldo em C/C disponível"}, {"PIX ALFA": "PIX AGENDADO PENDENTE"},
     {"entradas (créditos) total R$ 200,00": "entradas (créditos) subtotal R$ 200,00"}])
def test_cash_only_requires_complete_cells_and_postings(changes):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(cash_only=True, replace=changes))


def test_settled_scheduled_transfer_is_cash():
    raw = statement(cash_only=True, replace={"PIX ALFA": "PIX AGENDADO EFETIVADO"},
                    extra=[("Conta Corrente | Movimentação", .03, .17)])
    assert [r.amount for r in parse_pdf_transactions(raw).transactions] == [100, 100, -50]


@pytest.mark.parametrize("options", [
    {"extra": [("05/10", .03, .58)]},
    {"extra": [("saldo em 31/08/26 R$ 1.002,00 saldo em 30/09/26 R$ 1.152,00", .03, .09)]},
    {"extra_first": [("entradas (créditos) total R$ 205,00", .03, .11)]},
    {"replace": {"na conta corrente (1) 50,00 200,00-": "na conta corrente (1) 50,00- 200,00-"}},
    {"replace": {"na conta corrente (1) 50,00 200,00-": "na conta corrente (1) 50,00 +200,00"}},
    {"replace": {"na conta corrente (1) 50,00 200,00-": "na conta corrente (1) 50,00 + 200,00"}},
    {"replace": {"entradas (créditos) total R$ 200,00": "entradas (créditos) total R$ 250,00"},
     "extra_first": [("PIX recebidos 200,00", .03, .14)]},
    {"replace": {"saídas (débitos) total R$ 50,00": "saídas (débitos) total R$ 80,00"},
     "extra_first": [("Pagamentos diversos 50,00", .03, .19)]},
    {"extra": [("Conta Corrente | Movimentação", .03, .81), ("07/09", .03, .85),
               ("PIX NOVO", .12, .85), ("200,00", .51, .85)]},
    {"extra": [("03/09", .03, .34)], "replace": {"04/09": ""}},
    {"replace": {"SALDO APLIC AUT MAIS": "", "1.190,00": "", "1.140,00": ""}},
    {"replace": {"totalizador de aplicações automáticas entrada R$ saída R$": "",
                 "na conta corrente (1) 50,00 200,00-": ""}},
])
def test_aggregate_controls_must_be_unambiguous(options):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(**options))


def test_physical_order_wins_over_pdf_object_order():
    result = parse_pdf_transactions(statement(shuffled=True))
    assert [(r.date, r.description, r.amount) for r in result.transactions] == EXPECTED


@pytest.mark.parametrize("summary", [
    "saldo em 31/08/26 R$ - 1.000,00 saldo em 30/09/26 R$ 1.150,00",
    "saldo em 31/08/26 R$ 1.000,00 saldo em 30/09/26 R$ (1.150,00)",
    "saldo em 31/08/25 R$ 1.000,00 saldo em 30/09/26 R$ 1.150,00",
    "saldo em 31/08/25 R$ 1.000,00 saldo em 30/09/25 R$ 1.150,00",
])
def test_summary_requires_explicit_period_and_amounts(summary):
    with pytest.raises(PdfFinancialValidationError):
        parse_pdf_transactions(statement(replace={
            "saldo em 31/08/26 R$ 1.000,00 saldo em 30/09/26 R$ 1.150,00": summary}))


def test_dated_administrative_and_investment_controls_do_not_add_cash():
    raw = statement(extra=[("(-) Saldo a liberar", .12, .56), ("60,00", .80, .56),
                           ("30/09", .03, .58), ("04/09", .03, .48)])
    result = parse_pdf_transactions(raw)
    assert [(r.date, r.description, r.amount) for r in result.transactions] == EXPECTED


@pytest.mark.real_http
def test_unproven_investment_position_has_no_partial_export(tmp_path):
    from tests.ocr_conversion_http_helpers import public_client, worker_case

    raw = statement(replace={"1.140,00": "1.140,01"})
    with public_client(tmp_path) as client:
        response = client.post("/convert", data={"anonymous_fingerprint": "synthetic-aggregate"},
                               files={"file": ("case.pdf", raw, "application/pdf")})
        assert response.status_code == 400 and "analysis_id" not in response.json()
    with worker_case(tmp_path, raw, expected_status="failed") as (_, job):
        assert not job.get("result")
    assert not list(tmp_path.rglob("converted.*"))


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True], ids=["free", "pro"])
@pytest.mark.parametrize("cash_only", [True, False])
def test_monthly_downloads(tmp_path, pro, cash_only):
    from tests.test_review_balances import review

    with review(tmp_path, statement(cash_only=cash_only), pro) as (initial, save, export, reopen):
        first = initial["preview_transactions"][0]
        edit = {"row_id": first["transaction_id"], "date": first["date"], "credit": 100}
        for action in (None, "edit", "restore"):
            if action:
                save([{**edit, "description": "REVISTO" if action == "edit" else "PIX ALFA",
                       **({"action": "restore"} if action == "restore" else {})}])
            state = reopen()
            assert (state["bank_branch"], state["account_number"]) == ("1234", "56789-0")
            assert (state["opening_balance"], state["closing_balance"]) == ((1000, 1150) if cash_only else (10, 10))
            if not cash_only:
                assert state["original_opening_inferred_from"] == "closing"
                assert not state["ofx_evidence"]["blocks"]["statement-1"].get("opening_observed")
                assert state["pdf_processing_metrics"]["export_recommendation"] == "review_recommended"
                assert not state["pdf_processing_metrics"]["financial_controls_validated"]
            expected = [(d, memo.upper(), v) for d, memo, v in EXPECTED if not cash_only or v in (100, -50)]
            if action == "edit":
                expected[0] = ("2026-09-02", "REVISTO", 100)
            for rows in (state["preview_transactions"], state["report_transactions"], state["structured_result"]["transactions"]):
                assert [(r["date"], r["description"], r["amount"]) for r in rows] == expected
            ofx = export("ofx")
            assert ofx["BALAMT"] == (["1150.00"] if cash_only else ["10.00"])
            assert ofx["DTASOF"] == ["20260930000000[-3:BRT]"]
            assert ofx["ACCTID"] == ["567890"]
            assert [(d[:8], m.upper(), float(v)) for d, m, v in zip(
                ofx["DTPOSTED"], ofx["MEMO"], ofx["TRNAMT"], strict=True
            )] == [(d.replace("-", ""), m, v) for d, m, v in expected]
            assert len(set(ofx["FITID"])) == len(expected)
            if not action:
                original = ofx["FITID"]
            elif action == "edit":
                assert ofx["FITID"][1] == original[0]
                assert ofx["FITID"][2:] == original[2:]
            else:
                assert ofx["FITID"] == original
            assert [(r["date"], r["description"], float(r["amount"])) for r in export("csv")] == expected
            assert [("-".join(reversed(r[0].split("-"))), r[1], (r[2] or 0) - (r[3] or 0))
                    for r in export("xlsx")["Conversao"][1:]] == expected
