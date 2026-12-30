from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.application import pdf_parser
from app.application.errors import PdfFinancialValidationError
from tests.fixtures.recovery_acceptance import grid_pdf
from tests.ocr_conversion_http_helpers import public_client, worker_case


def printable(*, scale=1, mutation="", offset=0):
    main = [
        ("Agência: 0007 / Conta: 05432-1 Nome do pagador: Empresa Exemplo", 0.05, 0.07),
        ("Período: 01/07/2026 a 31/07/2026 Tipo de pagamento: Todos Status: Efetuado", 0.05, 0.105),
    ]
    labels = ["Nome do funcionário", "CPF/CNPJ", "Tipo", "Agência", "Conta", "Data", "Valor (R$)", "Situação"]
    columns = [0.07, 0.258, 0.39, 0.48, 0.57, 0.66, 0.77, 0.88]
    main.extend((t, x, 0.17) for t, x in zip(labels, columns))
    for y in [0.23, 0.30]:
        main += [("Fictícia", 0.07, y - 0.006), ("Alfa", 0.069, y + 0.006)]
        fields = ["000.000.000-00", "Crédito", "0012", "00883-0", "02/07/2026", "135,75", "Efetuado"]
        main.extend((t, x, y) for t, x in zip(fields, columns[1:]))
    main += [("Total", 0.70, 0.38), ("R$ 271,50", 0.77, 0.38), ("2 pagamentos", 0.88, 0.38)]
    support = [("Dúvidas sobre o comprovante e informações", 0.08, 0.10), ("SAC e reclamações", 0.08, 0.13), ("Ouvidoria", 0.08, 0.16)]
    if mutation == "bullets":
        for i in range(2):
            text, x, y = main[i]
            main[i] = (text.replace(" Nome do", " • Nome do").replace(" Tipo de", " • Tipo de").replace(" Status:", " • Status:"), x, y)
    elif mutation == "filter":
        main[1] = (main[1][0].replace("Efetuado", "Agendado"), 0.05, 0.105)
    elif mutation == "plus":
        main[17] = ("+135,75", 0.77, 0.23)
    elif mutation == "embedded":
        main[10] = ("Outra 2,00", 0.07, 0.224)
    elif mutation == "hidden":
        support.append(("28/07/2026 Outro pagamento 15,00", 0.25, 0.23))
    elif mutation == "annex":
        support.append(("Extrato de conta corrente", 0.07, 0.25))
    elif mutation == "orphan":
        main.append(("27,00", 0.77, 0.35))
    elif mutation == "collision":
        main.append(("Outra pessoa", 0.07, 0.266))
    elif mutation == "duplicate":
        main.append(("0013", 0.48, 0.30))
    elif mutation == "missing":
        main.pop(14)
    elif mutation == "column":
        main[15] = ("00883-0", 0.46, 0.23)
    elif mutation:
        before, after = {
            "count": ("2 pagamentos", "3 pagamentos"),
            "total": ("R$ 271,50", "R$ 271,51"),
            "negative": ("135,75", "-135,75"),
            "date": ("02/07/2026", "01/08/2026"),
            "status": ("Efetuado", "Agendado"),
            "partial": ("Efetuado", "Efetuado parcialmente"),
            "malformed": ("135,75", "135.75"),
        }[mutation]
        pos = next(i for i, cell in enumerate(main) if cell[0] == before)
        main[pos] = (after, *main[pos][1:])
    return grid_pdf([[(t, x + offset, y) for t, x, y in main], support], scale)


@pytest.mark.parametrize("scale,offset", [(1, 0), (0.8, 0.012), (1.6, -0.022)])
def test_payment_report_has_settled_events_without_inventing_bank_postings(scale, offset):
    r = pdf_parser.parse_pdf_transactions(printable(scale=scale, offset=offset, mutation="bullets" if offset else ""))
    doc = r.financial_document
    assert doc["document_type"] == "accounts_payable_report"
    assert len(doc["events"]) == 2 and len(set(t["event_id"] for t in doc["events"])) == 2
    assert all(t["cash_effect"] is None and t["amount"] == "135.75" and t["status"] == "settled" for t in doc["events"])
    assert all(r.type == "non_cash" for r in r.transactions)
    assert doc["events"][0]["counterparty"] == "Fictícia Alfa"
    assert doc["events"][0]["dates"]["payment"] == "2026-07-02"
    assert doc["events"][0]["attributes"]["source_fields"]["Conta"] == "00883-0"
    assert all(row.source_regions and row.source_page == 1 for row in r.canonical_transactions)
    assert len(doc["validations"]) >= 2 and all(v["status"] == "passed" for v in doc["validations"])
    assert doc["export"]["available_formats"] == ["csv", "xlsx"] and not doc["export"]["supports_row_edits"]


@pytest.mark.parametrize(
    "mutation",
    [
        "count",
        "total",
        "negative",
        "date",
        "status",
        "partial",
        "malformed",
        "filter",
        "plus",
        "embedded",
        "hidden",
        "annex",
        "orphan",
        "collision",
        "duplicate",
        "missing",
        "column",
    ],
)
def test_preserve_refusal_for_unreconciled_or_incomplete_payment_grid(mutation):
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(printable(mutation=mutation))


@pytest.mark.parametrize("offset", [0.10, -0.11])
def test_cells_outside_the_physical_page_do_not_produce_a_report(offset):
    with pytest.raises(PdfFinancialValidationError):
        pdf_parser.parse_pdf_transactions(printable(offset=offset))


@pytest.mark.real_http
@pytest.mark.parametrize("worker", [True, False])
def test_payment_deliveries_preserve_source_cells_and_never_create_ofx(worker, tmp_path, monkeypatch):
    monkeypatch.setenv("TEXTRACT_ENABLED", "false")
    monkeypatch.setenv("PDF_OCR_ENABLED", "false")
    data = printable()
    owner = {} if worker else {"anonymous_fingerprint": "fp-payments-report"}
    with worker_case(tmp_path, data) if worker else public_client(tmp_path) as subject:
        if worker:
            client, job = subject
            a = job["result"]["analysis"]
        else:
            client = subject
            a = client.post("/convert", data=owner, files={"file": ("pagamentos.pdf", data, "application/pdf")}).json()["analysis"]
        assert a["document_type"] == "accounts_payable_report"
        assert a["total_inflows"] == a["total_outflows"] == a["net_total"] == 0
        path = "/convert-report/" + a["analysis_id"]
        assert client.get(path, params={**owner, "format": "ofx"}).status_code == 400
        csv = client.get(path, params={**owner, "format": "csv"})
        xlsx = client.get(path, params={**owner, "format": "xlsx"})
        assert csv.status_code == xlsx.status_code == 200 and "00883-0" in csv.text
        sheet = load_workbook(BytesIO(xlsx.content))["Campos originais"]
        assert sheet.max_row == 3 and "00883-0" in list(sheet.values)[1]
