"""A middle leaf may begin in the middle of a day. Only dated postings can be exported."""
import pytest

from app.application.default_conversion_pipeline import build_default_conversion_pipeline
from app.application.errors import InvalidFileContentError
from app.application.pdf_parser import parse_pdf_transactions
from app.application.pdf_review_guidance import build_pdf_review_guidance
from tests.fixtures.recovery_acceptance import grid_pdf


def undated_start(*, defect="", scale=1, one=False):
    def head(n):
        return [("Extrato Mensal / Por Período", .19, .035),
                ("LOJA EXEMPLO | CNPJ: 11.222.333/0001-99", .19, .06),
                ("Nome do usuário: TESTE", .19, .08),
                ("Data da operação: 09/06/2034 - 09h13", .19, .10), (f"Folha {n}/8", .85, .12)]

    def row(y, memo, ref, amount, balance):
        return [(memo, .16, y), (ref, .43, y), (amount, .735 if amount.startswith("-") else .595, y),
                (balance, .87, y)]

    first = head(3)
    if not one:
        first += row(.16, "PAGAMENTO", "0010", "-1,00", "42,00" if defect != "broken" else "47,00")
    first += row(.21, "PIX REM: TESTE 01/06", "0011", "10,00", "52,00")
    if defect != "missing":
        first += [("05/06/2034", .05, .26)]
    first += row(.26, "TRANSFERENCIA", "0012", "-2,00", "50,00" if defect != "bridge" else "59,00")
    first += row(.32, "CREDITO", "0013", "10,00", "60,00")
    second = head(4) + row(.17, "TARIFA", "0014", "-2,00", "58,00")
    if defect not in {"missing", "no_dates"}:
        second += [("06/06/2034", .05, .26)]
    second += row(.26, "TARIFA", "0015", "-2,00", "56,00")
    if defect == "scheduled":
        first += [("TRANSAÇÕES FUTURAS", .16, .188)]
    if defect == "date":
        first += [("32/04/2034", .05, .21)]
    if defect == "extra":
        first += [("10,00", .595, .19)]
    if defect == "missing_reference":
        first = [cell for cell in first if cell[0] != "0011"]
    return grid_pdf([first, second], scale=scale)


@pytest.mark.parametrize("scale,one", [(1, False), (.9, True), (1.15, False)])
def test_visible_prefix_is_checked_and_explicitly_excluded_without_inventing_dates(scale, one):
    analysis = build_default_conversion_pipeline().run(
        filename="fragment.pdf", raw_bytes=undated_start(scale=scale, one=one), analysis_id="test",
    ).analysis_data
    excluded = 1 if one else 2
    assert [r.amount for r in analysis.report_transactions] == [-2, 10, -2, -2]
    assert [str(r.date) for r in analysis.report_transactions] == ["2034-06-05"] * 3 + ["2034-06-06"]
    assert analysis.opening_balance is analysis.closing_balance is None
    metrics = analysis.pdf_processing_metrics
    assert metrics["partial_statement"] and not metrics["financial_controls_validated"]
    assert metrics["statement_rows_expected"] == 4 + excluded
    assert metrics["statement_rows_parsed"] == 4
    assert metrics["statement_row_coverage_rate"] == pytest.approx(4 / (4 + excluded), abs=.001)
    included, prefix = analysis.document_parts
    assert included["included_in_statement"] and included["requires_review"]
    assert not prefix["included_in_statement"] and prefix["requires_review"]
    assert prefix["pages"] == [1] and len(prefix["occurrences"]) == excluded
    assert all(o["date"] is None and o["page"] == 1 and o["line"] > 0 for o in prefix["occurrences"])
    guidance = build_pdf_review_guidance(analysis)
    assert "parcial" in guidance["title"].lower()
    assert ("1 lançamento" if one else "2 lançamentos") in guidance["message"]
    assert "sem data" in guidance["message"] and "início" in guidance["message"]


@pytest.mark.parametrize("defect", ["broken", "bridge", "missing", "scheduled", "date", "extra", "missing_reference"])
def test_exclusion_never_bypasses_controls_or_ambiguous_coverage(defect):
    with pytest.raises(InvalidFileContentError):
        parse_pdf_transactions(undated_start(defect=defect))


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_partial_coverage_survives_review_and_export(tmp_path, pro):
    from tests.test_review_balances import change, review

    with review(tmp_path, undated_start(), pro) as (initial, save, export, reopen):
        def check():
            stored = reopen()
            assert stored["closing_balance"] is stored["opening_balance"] is None
            assert stored["pdf_processing_metrics"]["statement_rows_expected"] == 6
            assert "2 lançamentos sem data" in build_pdf_review_guidance(stored)["message"]
            assert [float(r["amount"]) for r in export("csv")] == [-2, 10, -2, -2]
            assert len(export("xlsx")["Conversao"]) == 5
            ofx = export("ofx")
            assert [float(t) for t in ofx["TRNAMT"]] == [-2, 10, -2, -2]
            assert not ofx["BALAMT"] and len(set(ofx["FITID"])) == 4
            return ofx["FITID"]

        assert "2 lançamentos sem data" in initial["review_guidance"]["message"]
        before = check()
        target = initial["preview_transactions"][1]
        save([change(target, credit=10, action="delete")])
        assert len(export("ofx")["FITID"]) == 3
        save([change(target, credit=10, action="restore")])
        assert check() == before
