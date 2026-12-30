"""Independent signed statement ledger and positioned synthetic pages."""
from itertools import product

import pytest

from app.application.errors import InvalidFileContentError
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.test_review_balances import change, review

EXPECTED = [("2031-03-03", 1701, "VENDA OFICINA NORTE"), ("2031-03-04", -413, "TAXA AZUL"),
            ("2031-03-04", -413, "TAXA AZUL")]


def sample(opening=False, multi=False, mismatch=False, variant="", reverse=False, scale=1, title="VENDA OFICINA NORTE",
           lot=None, middle="37,01 (+)", transform=None):
    def header(account="12345-6"):
        return [("Extrato de Conta Corrente", .05, .03), ("Cliente: EMPRESA FICTICIA", .05, .06),
                ("Período: 01 a 31/03/2031", .05, .09), ("Agência 1234 Conta " + account, .55, .09),
                ("Lançamentos", .05, .12), ("Dia", .05, .16), ("Lote", .18, .16), ("Documento", .28, .16),
                ("Histórico", .47, .16), ("Valor", .92, .16)]
    def row(d, y, memo, amount, ref="", lot="11111"):
        return [(d + "/03/2031", .05, y), *(([(lot, .18, y)]) if lot else []),
                *([(ref, .28, y)] if ref else []),
                *[(t, .47, y + (i - (len(memo)-1)/2)*.014) for i, t in enumerate(memo)], (amount, .87, y)]
    p = header()
    if opening:
        p += row("01", .20, ["Saldo Anterior"], "20,00 (+)")
    p += row("03", .27, ["VENDA", "OFICINA NORTE"] if multi else [title], "17,01 (+)", "807")
    p += row("03", .34, ["Saldo do dia"], middle)
    q = header("98888-1") if variant == "account" else header()
    q += row("04", .25, ["TAXA AZUL"], "4,13" if variant == "unsigned" else "4,13 (-)", "808",
             "11111" if (not multi if lot is None else lot) else "")
    q += row("04", .31, ["TAXA AZUL"], "4,13 (-)", "809")
    q += row("31", .39, ["S A L D O"], "28,76 (+)" if mismatch else "28,75 (+)", lot="")
    if variant == "orphan":
        q += [("90,00 (+)", .85, .47)]
    if variant == "ambiguous":
        q += [("SEM DONO", .47, .28)]
    if variant == "future":
        q += [("Lançamentos futuros", .47, .22)]
    pages = [p, q]
    if variant == "admin":
        pages.append(header()[:4])
    if transform:
        transform(pages)
    return grid_pdf([page[::-1] if reverse else page for page in pages], scale=scale)


@pytest.mark.parametrize("opening,multi,lot,mismatch,reverse,scale", product(*([[False, True]] * 5), [.77, 1.5]))
def test_signed_cells(opening, multi, lot, mismatch, reverse, scale):
    result = parse_pdf_transactions(sample(opening, multi, mismatch, reverse=reverse, scale=scale, lot=lot))
    assert [(t.date, round(t.amount*100), t.description) for t in result.transactions] == EXPECTED
    assert [(t.source_page, t.external_reference_id) for t in result.canonical_transactions] == [
        (1, "807"), (2, "808"), (2, "809")]
    assert bool(result.parse_metrics["financial_controls_validated"]) == (opening and not mismatch)
    assert bool(result.parse_metrics.get("statement_validation_failed")) == mismatch


@pytest.mark.parametrize("suffix,valid", [("X", True), ("x", True), ("Q", False), ("XX", False)])
def test_check_digit_letter_is_limited_to_the_terminal_digit(suffix, valid):
    def change_digit(pages):
        for page in pages:
            page[3] = (f"Agência: 0032-{suffix} Conta: 002345-{suffix}", .55, .09)

    raw = sample(opening=True, transform=change_digit)
    if not valid:
        with pytest.raises(InvalidFileContentError):
            parse_pdf_transactions(raw)
        return
    result = parse_pdf_transactions(raw)
    assert [(t.date, round(t.amount*100), t.description) for t in result.transactions] == EXPECTED


def test_compensating_differences_are_not_a_clean_statement():
    r = parse_pdf_transactions(sample(opening=True, middle="37,02 (+)"))
    assert r.parse_metrics["printed_balance_checks"] == 2
    assert r.parse_metrics["printed_interval_discrepancies"] == 2
    assert not r.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("opening", [True, False])
def test_single_factor(opening):
    r = parse_pdf_transactions(sample(opening))
    assert [(t.date, round(t.amount*100), t.description) for t in r.transactions] == EXPECTED
    assert bool(r.parse_metrics.get("financial_controls_validated")) == opening


@pytest.mark.parametrize("variant", ["unsigned", "orphan", "account", "ambiguous", "future"])
@pytest.mark.parametrize("opening", [True, False])
def test_block(variant, opening):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(sample(opening, multi=True, variant=variant))


@pytest.mark.parametrize("title", ["SALDO DISPONIVEL", "DEPOSITO PENDENTE DE LIBERACAO", "TRANSFERENCIA AGENDADA",
                                   "CREDITO A LIBERAR", "123456", "PIX NÃO REALIZADO", "PIX RECUSADO",
                                   "TRANSFERENCIA NAO PROCESSADA", "DEPOSITO EM COMPENSACAO", "PIX EM APROVAÇÃO",
                                   "DEPOSITO A CONFIRMAR", "PIX A PROCESSAR", "PIX A LIQUIDAR",
                                   "PIX NÃO-EFETIVADO", "TRANSFERÊNCIA EM ANÁLISE", "PAGAMENTO PROGRAMADO"])
@pytest.mark.parametrize("opening", [True, False])
def test_non_posting(title, opening):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(sample(opening, title=title))


@pytest.mark.parametrize("title", ["TRANSFERÊNCIA DISPONÍVEL", "PIX RECEBIDO LOJA FUTURA", "ESTORNO DE TARIFA"])
def test_available_transfer_is_not_a_balance(title):
    assert parse_pdf_transactions(sample(title=title)).transactions[0].description == title


@pytest.mark.parametrize("reverse,scale", [(True, 1), (False, .77), (False, 1.5)])
def test_geometry(reverse, scale):
    r = parse_pdf_transactions(sample(multi=True, mismatch=True, variant="admin", reverse=reverse, scale=scale))
    assert [(t.date, round(t.amount*100), t.description) for t in r.transactions] == EXPECTED
    assert [t.source_page for t in r.canonical_transactions] == [1, 2, 2]
    assert [t.external_reference_id for t in r.canonical_transactions] == ["807", "808", "809"]
    assert r.parse_metrics["statement_validation_failed"] and not r.parse_metrics["financial_controls_validated"]


@pytest.mark.parametrize("index", [0, 2])
def test_raster_cannot_hide_rows(index):
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(BytesIO(sample(variant="admin"))))
    content = writer.pages[index]["/Contents"]
    content.set_data(b"q 1000 0 0 800 0 0 cm BI /W 1 /H 1 /BPC 8 /CS /RGB ID \xff\xff\xff EI Q\n" + content.get_data())
    result = BytesIO()
    writer.write(result)
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(result.getvalue())


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_downloads(tmp_path, pro):
    with review(tmp_path, sample(multi=True, mismatch=True), pro) as (a, save, export, reopen):
        def check():
            s = reopen()
            for rows in (s["preview_transactions"], s["report_transactions"], export("csv")):
                assert [(t["date"], round(float(t["amount"])*100), t["description"]) for t in rows] == EXPECTED
            assert s["opening_balance"] is None and s["closing_balance"] is None
            assert s["pdf_processing_metrics"]["financial_controls_validated"] == 0
            assert a["pdf_processing_metrics"]["printed_interval_discrepancies"] == 1
            assert a["review_guidance"]["category"] == "financial_discrepancy"
            assert "preservamos" in a["review_guidance"]["message"].lower()
            sheet = export("xlsx")
            assert [("-".join(reversed(r[0].split("-"))), round(((r[2] or 0)-(r[3] or 0))*100), r[1])
                    for r in sheet["Conversao"][1:]] == EXPECTED
            ofx = export("ofx")
            assert [round(float(x)*100) for x in ofx["TRNAMT"]] == [1701, -413, -413]
            assert [d[:8] for d in ofx["DTPOSTED"]] == ["20310303", "20310304", "20310304"]
            assert not ofx["BALAMT"] and len(set(ofx["FITID"])) == 3
            return ofx
        before = check()
        first = a["preview_transactions"][0]
        save([change(first, credit=17.01, description="VENDA EDITADA")])
        after = export("ofx")
        assert before["FITID"][0] != after["FITID"][0] and before["FITID"][1:] == after["FITID"][1:]
        save([change(first, credit=17.01, action="restore")])
        assert check() == before


@pytest.mark.parametrize("variant", ["no_client", "institution", "footer", "continuation", "no_ref", "dotted"])
def test_optional_headers_and_references(variant):
    def transform(pages):
        if variant == "no_client":
            for page in pages:
                page.pop(1)
        if variant == "institution":
            pages[0].append(("Banco do Brasil", .7, .02))
        if variant == "footer":
            pages[1].append(("Informações adicionais", .1, .57))
        if variant == "continuation":
            del pages[1][:10]
        if variant == "no_ref":
            pages[0].remove(("807", .28, .27))
        if variant == "dotted":
            pages[0][pages[0].index(("807", .28, .27))] = ("58.807", .28, .27)
    r = parse_pdf_transactions(sample(True, transform=transform))
    assert [(t.date, round(t.amount*100), t.description) for t in r.transactions] == EXPECTED
    assert [t.external_reference_id for t in r.canonical_transactions] == [
        {"no_ref": None, "dotted": "58.807"}.get(variant, "807"), "808", "809"]


@pytest.mark.parametrize("kind", ["crop", "clip", "invisible", "offpage"])
def test_invisible_sign_is_not_financial_evidence(kind):
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(BytesIO(sample())))
    page = writer.pages[0]
    if kind == "crop":
        page.cropbox.upper_right = (880, 800)
    else:
        content = page["/Contents"]
        operator = {"clip": b"0 0 880 800 re W n", "invisible": b"3 Tr", "offpage": b"1 0 0 1 0 800 cm"}[kind]
        content.set_data(b"q " + operator + b"\n" + content.get_data() + b"\nQ")
    result = BytesIO()
    writer.write(result)
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(result.getvalue())


@pytest.mark.parametrize("title", ["COMPRA FUTURA", "PIX A SER EFETIVADO", "PAGAMENTO EM VALIDAÇÃO",
                                  "PIX EM AUTORIZAÇÃO", "PIX EM CONFIRMAÇÃO", "PIX A APROVAR",
                                  "PIX SOB ANÁLISE", "PIX SUJEITO A CONFIRMAÇÃO", "PIX EM ABERTO"])
def test_posting_requires_effective_status(title):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(sample(title=title))


@pytest.mark.parametrize("variant", ["pending", "blocked", "future", "scheduled", "third_line", "outside"])
def test_separate_controls_and_cash_sections(variant):
    def transform(pages):
        if variant in {"pending", "blocked"}:
            pages[1].extend([("04/03/2031", .05, .35), ("11111", .18, .35), ("810", .28, .35),
                             ("DEPOSITOS BLOQUEADOS" if variant == "blocked" else "DEPOS CHQ IMAGEM 2 DIAS", .47, .35),
                             ("10,00 *", .87, .35)])
        if variant in {"future", "scheduled"}:
            pages[1].extend([("Lançamentos futuros", .05, .57), ("01/04/2031", .05, .62),
                             ("811", .28, .62), ("PIX AGENDADO" if variant == "scheduled" else "TAXA", .47, .62),
                             ("7,02 (-)", .87, .62)])
        if variant == "third_line":
            pages[0].remove(("VENDA OFICINA NORTE", .47, .27))
            pages[0].extend([("VENDA", .47, .256), ("OFICINA", .47, .27), ("NORTE", .47, .284)])
        if variant == "outside":
            pages[1] = [(text.replace("31/03/2031", "21/03/2031") if y == .39 else text, x, y)
                        for text, x, y in pages[1]]

    r = parse_pdf_transactions(sample(True, transform=transform, mismatch=variant == "outside"))
    assert [(t.date, round(t.amount*100), t.description) for t in r.transactions] == EXPECTED
    assert r.parse_metrics["financial_controls_validated"] == int(variant != "outside")
    if variant == "outside":
        assert r.parse_metrics["partial_statement"] and r.parse_metrics["printed_interval_discrepancies"] == 1


def test_partial_comparison_does_not_attribute_the_difference():
    from app.application.pdf_review_guidance import build_pdf_review_guidance

    metrics = dict(printed_interval_discrepancies=1, statement_row_coverage_rate=1, statement_rows_expected=3,
                   statement_rows_parsed=3, partial_statement=1, canonical_warning_types="financial_validation_failed")
    guidance = build_pdf_review_guidance({"file_type": "pdf", "pdf_processing_metrics": metrics})
    assert guidance["category"] == "financial_discrepancy"
    assert "cobertura" in guidance["message"] and "confirmar a causa" in guidance["message"]
    assert "preservamos" not in guidance["message"]


@pytest.mark.parametrize("heading", ["Lançamentos efetivados", "Extrato de Conta Corrente", ""])
def test_later_posting_cannot_be_discarded_with_scheduled_section(heading):
    def resume(pages):
        pages[1].extend([("Lançamentos futuros", .05, .57), ("01/04/2031", .05, .62),
                         ("811", .28, .62), ("TAXA", .47, .62), ("7,02 (-)", .87, .62),
                         (heading, .05, .69), ("31/03/2031", .05, .8), ("812", .28, .8),
                         ("PIX RECEBIDO", .47, .8), ("0,01 (+)", .87, .8)])
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(sample(mismatch=True, transform=resume))


def test_visible_posting_as_image_must_not_disappear():
    from contextlib import closing
    from io import BytesIO

    import pypdfium2 as pdfium
    from pypdf import PdfReader, PdfWriter

    extra = [("03/03/2031", .05, .31), ("604", .28, .31), ("TARIFA", .47, .31), ("0,01 (-)", .87, .31)]

    def render(raw):
        with pdfium.PdfDocument(raw) as doc, closing(doc[0]) as page:
            return page.render().to_pil().convert("RGB").tobytes()

    visible = sample(transform=lambda pages: pages[0].extend(extra))
    assert [t.description for t in parse_pdf_transactions(visible).transactions][1] == "TARIFA"
    writer = PdfWriter(clone_from=PdfReader(BytesIO(sample())))
    content = writer.pages[0]["/Contents"]
    content.set_data(b"q 1000 0 0 800 0 0 cm BI /W 1000 /H 800 /BPC 8 /CS /RGB ID "
                     + render(grid_pdf([extra])) + b" EI Q\n" + content.get_data())
    output = BytesIO()
    writer.write(output)
    hybrid = output.getvalue()
    assert render(hybrid) == render(visible)
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(hybrid)


def test_pairing_priority_preserves_transfers_reversals_duplicates_and_distinct_cards():
    from app.application.models import NormalizedTransaction
    from app.application.reconciliation.engine import reconcile_transactions

    rows = [NormalizedTransaction(date="2031-05-03", amount=value, type="inflow" if value > 0 else "outflow",
                                  description=memo) for value, memo in [
        (5, "PIX CASA"), (-5, "PIX TESTE"), (8, "TARIFA"), (-8, "ESTORNO DE TARIFA"),
        (-7, "QUITANDA"), (-7, "QUITANDA"), (-9, "LOJA CARTAO FINAL 1010"), (-9, "LOJA CARTAO FINAL 2020")]]
    result = reconcile_transactions(rows)
    assert result.statuses == ["matched_transfer"]*2 + ["reversed"]*2 + ["grouped"]*2 + ["unmatched"]*2
    assert (result.matched_groups, result.reversed_entries, result.potential_duplicates) == (1, 2, 1)
