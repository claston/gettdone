"""A signed debit in the ledger and a dated instruction in an appendix are different evidence."""
import pytest

from app.application.errors import InvalidFileContentError
from app.application.pdf_parser import parse_pdf_transactions
from tests.test_bb_native_cells import sample


def statement(*, defect="", scale=1, split=True, reverse=False, appendix=True, annotation='',
              instruction="PIX AGENDADO"):
    def transform(pages):
        early, last = pages
        if defect == "stale":
            early[10] = ("27/02/2031", .05, .20)
            early[12] = ("Saldo do dia", .47, .20)
        last.remove(("TAXA AZUL", .47, .25))
        last.extend([("Pix - Agendamento", .47, .243),
                     ({"late": "05/03 09:15 TESTE", "cancelled": "04/03 09:15 CANCELADO",
                       "clock": "04/03 29:01 TESTE", "day": "31/02 08:10 TESTE",
                       "short": "04/03 09:15"}.get(defect, "03/03 09:15 PAPELARIA" + (" " + annotation if annotation else "")), .47, .257)])
        if defect == "lot":
            last.remove(("11111", .18, .25))
        if defect == "reference":
            last.remove(("808", .28, .25))
        if defect == "credit":
            last.remove(("4,13 (-)", .87, .25))
            last.append(("4,13 (+)", .87, .25))
        if defect != "unbounded":
            last.extend([("04/03/2031", .05, .35), ("Saldo do dia", .47, .35),
                         ({"gap": "28,76 (+)", "credit": "37,01 (+)"}.get(defect, "28,75 (+)"), .87, .35)])
        if defect == "credit":
            last.remove(("28,75 (+)", .87, .39))
            last.append(("37,01 (+)", .87, .39))
        if not appendix:
            return
        last.extend([("Informações adicionais", .05, .46),
                     ("Invest. Resgate Autom.", .05, .50), ("6,01 (+)", .87, .50),
                     ("Saldo", .05, .54), ("34,78 (+)" if defect == "total" else "34,76 (+)", .87, .54),
                     ("Juros *", .05, .58), ("0,13", .91, .58),
                     ("Data de Débito de Juros", .05, .62), ("01/04/2031", .87, .62)])
        if split:
            last = early[:4] + [("Informações adicionais", .05, .13)]
            if defect == "identity":
                last[3] = ("Agência 0134 Conta 9876-1", .55, .09)
            pages.append(last)
        y = .17 if split else .66
        last.extend([("IOF *", .05, y), ("0,01", .91, y),
                     ("Data de Débito de IOF", .05, y+.03), ("02/04/2031", .87, y+.03),
                     ("Lançamentos futuros", .05, y+.06),
                     ("Dia", .05, y+.09), ("Histórico", .19, y+.09), ("Valor", .91, y+.09),
                     ("31/03/2031" if defect == "current" else "02/04/2031", .05, y+.12),
                     (instruction, .19, y+.12), ("4,13 (-)", .87, y+.12),
                     ("03/04/2031", .05, y+.15), ("PAGAMENTO", .19, y+.15),
                     ("3,01" if defect == "unsigned" else "3,01 (-)", .87, y+.15),
                     ("Aplicações Financeiras", .05, y+.18), ("BB Rende Fácil", .05, y+.21),
                     ("6,08", .87 if defect != "column" else .33, y+.21)])
        if defect == "extra":
            last.extend([("04/03/2031", .05, y+.25), ("TARIFA", .19, y+.25), ("4,13 (-)", .87, y+.25)])
        if defect == "heading":
            last.append(("Lançamentos", .05, y+.134))
        if defect == "misaligned":
            last.remove(("PAGAMENTO", .19, y+.15))
            last.append(("PAGAMENTO", .19, y+.14))

    return sample(opening=defect != "opening", transform=transform, scale=scale, reverse=reverse,
                  middle="37,02 (+)" if defect == "compensated" else "37,01 (+)")


@pytest.mark.parametrize("status", ["EFETIVADO", "EFETUADO", "REALIZADO", "CONCLUÍDO", "PROCESSADO"])
def test_execution_status_conflicts_with_investment_appendix_instruction(status):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(statement(instruction="PIX " + status))
    parsed = parse_pdf_transactions(statement(instruction="PIX NÃO " + status))
    assert [round(t.amount*100) for t in parsed.transactions] == [1701, -413, -413]
    assert parsed.parse_metrics["scheduled_entries_excluded"] == 2


@pytest.mark.parametrize("split,scale,reverse,appendix", [(True, 1, False, True), (False, .92, True, True),
                                                          (True, 1.2, True, False)])
def test_only_posted_debits_are_included(split, scale, reverse, appendix):
    r = parse_pdf_transactions(statement(scale=scale, reverse=reverse, split=split, appendix=appendix))
    assert [round(t.amount*100) for t in r.transactions] == [1701, -413, -413]
    assert r.transactions[1].description == "Pix - Agendamento 03/03 09:15 PAPELARIA"
    assert [t.external_reference_id for t in r.canonical_transactions] == ["807", "808", "809"]
    assert [t.source_page for t in r.canonical_transactions] == [1, 2, 2]
    assert r.parse_metrics["financial_controls_validated"] == 1
    assert r.parse_metrics["printed_balance_checks"] == 3
    assert r.parse_metrics.get("scheduled_entries_excluded", 0) == (2 if appendix else 0)
    assert r.parse_metrics["verified_closing_balance"] == 28.75


@pytest.mark.parametrize("defect", ["opening", "stale", "compensated", "lot", "reference", "short", "clock", "day",
                                    "credit", "gap", "unbounded", "cancelled", "late", "total", "identity",
                                    "extra", "current", "unsigned", "column", "heading", "misaligned"])
def test_do_not_guess_effectiveness_or_discard_unknown_tail(defect):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(statement(defect=defect))


@pytest.mark.parametrize("annotation", [
    "STATUS FALHA", "SEM AUTORIZACAO", "AGUARDA AUTORIZACAO", "EXECUCAO EM 02/04/2031",
    "EM FILA", "NAO DEBITADO", "NAO EFETUADO", "DATA 05/03", "PARA AMANHA",
])
def test_an_instruction_with_a_conflicting_status_cannot_be_cash(annotation):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(statement(appendix=False, annotation=annotation))


@pytest.mark.parametrize("y", [219, 427, 607])
@pytest.mark.parametrize("before", [True, False])
def test_a_background_must_be_below_the_section_text(y, before):
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(BytesIO(statement(split=y == 607))))
    content = writer.pages[-1]["/Contents"]
    box = f"q 1 g 20 {y} 960 {191 if y == 607 else 16} re f Q\n".encode()
    content.set_data(box + content.get_data() if before else content.get_data() + b"\n" + box)
    output = BytesIO()
    writer.write(output)
    if before and y == 607:
        # Even with the text on top, a large graphic in the ledger is unsupported.
        with pytest.raises(InvalidFileContentError):
            parse_pdf_transactions(output.getvalue())
    elif before:
        assert parse_pdf_transactions(output.getvalue()).parse_metrics["scheduled_entries_excluded"] == 2
    else:
        with pytest.raises(InvalidFileContentError):
            parse_pdf_transactions(output.getvalue())


def test_short_branch_with_its_own_check_digit_only_in_a_paired_header():
    from app.application.default_conversion_pipeline import _extract_bank_account_metadata as extract

    assert extract("Agência: 37-5 Conta: 00051-3\nLançamentos") == ("37-5", "00051-3")
    assert extract("Agência: 37-5\nLançamentos")[0] is None
    assert extract("Lançamentos\nAgência: 37-5 Conta: 00051-3") == (None, None)


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_the_cash_balance_remains_separate_from_the_appendix_after_review(tmp_path, pro):
    from tests.test_review_balances import change, review

    with review(tmp_path, statement(), pro) as (initial, save, export, reopen):
        assert "2 lançamentos futuros" in initial["review_guidance"]["message"]
        assert "aplicações" in initial["review_guidance"]["message"]
        assert initial["opening_balance"] == 20 and initial["closing_balance"] == 28.75
        assert [float(r["amount"]) for r in export("csv")] == [17.01, -4.13, -4.13]
        assert len(export("xlsx")["Conversao"]) == 4
        original = export("ofx")
        assert [float(b) for b in original["BALAMT"]] == [28.75]
        assert [float(x) for x in original["TRNAMT"]] == [17.01, -4.13, -4.13]
        target = initial["preview_transactions"][1]
        save([change(target, credit=None, debit=4.13, action="delete")])
        assert len(export("ofx")["FITID"]) == 2
        save([change(target, credit=None, debit=4.13, action="restore")])
        assert export("ofx") == original
        assert reopen()["pdf_processing_metrics"]["scheduled_entries_excluded"] == 2
