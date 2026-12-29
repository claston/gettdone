"""Only fictional statements. Optical recognition is replaced at the gateway."""
from copy import deepcopy
from dataclasses import replace

import pytest

from app.application import pdf_parser
from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
from app.application.errors import InvalidFileContentError
from app.application.textract_transaction_adapter import adapt_textract_extraction_to_transactions
from tests.h3_finance.ownership import ledger
from tests.test_passive_conversion import cents
from tests.test_review_balances import change, review


def window(*texts):
    lines = [ExtractedLine(str(i), 1, i, t) for i, t in enumerate(texts, 1)]
    return adapt_textract_extraction_to_transactions(RawDocumentExtraction("synthetic", "test", [ExtractedPage(1, lines)], {}))


def test_window_stops_on_current_posting():
    rows = window("01/01/2035 PIX A +10,00", "02/01/2035 PIX B -7,00").transactions
    assert [(r.date, r.amount) for r in rows] == [("2035-01-01", 10), ("2035-01-02", -7)]


@pytest.mark.parametrize("field", ["PIX A -RS 10,00", "PAGAMENTO X +10,00", "ENTRADA X -10,00",
                                   "TRANSFERENCIA CLIENTE 1.250,00", "PIX A 10,00", "PIX A -10,00-"])
def test_untyped_direction_is_not_an_implicit_credit(field):
    with pytest.raises(InvalidFileContentError):
        window("01/01/2035 " + field)
    assert window("01/01/2035 PIX RECEBIDO A 10,00").transactions[0].amount == 10
    assert window("01/01/2035 PIX A 10,00 D").transactions[0].amount == -10


@pytest.mark.parametrize("value", ["-RS 10,00", "10,00 15,00", "-10,00-", "10,001", "--10,00"])
def test_value_column_rejects_partial_tokens(value):
    from tests.test_statement_ocr_roles import ocr

    with pytest.raises(InvalidFileContentError):
        ocr(rows=[("Data", "Histórico", "Valor", "Saldo"), ("01/04/2035", "PIX A", value, "15,00")])


@pytest.mark.parametrize("header, row", [
    (("Data", "Tipo", "Descrição", "Valor"), ("01/04/2035", "DÉBITO", "PIX A", "-10,00-")),
    (("Data", "Histórico", "Crédito", "Débito"), ("01/04/2035", "PIX A", "", "-10,00-")),
])
def test_type_cannot_repair_double_sign(header, row):
    from tests.test_statement_ocr_roles import ocr

    with pytest.raises(InvalidFileContentError):
        ocr(rows=[header, row])


@pytest.mark.parametrize("defect", ["control", "header", "empty", "position"])
def test_cell_roles_require_consistent_columns(defect):
    from app.application.document_extraction_models import ExtractedCell, ExtractedTable

    grid = [["Data", "Histórico", "Crédito", "Débito"], ["01/04/2033", "PIX A", "", "10,00"]]
    if defect == "position":
        grid = [["Data", "Histórico", "Valor", "Saldo"], ["01/04/2033", "PIX A", "10,00", "110,00"]]
    rows = [[ExtractedCell(i, j, t, 99, dict(left=.2*j, top=.1*i, height=.015, width=.1))
             for j, t in enumerate(row, 1)] for i, row in enumerate(grid, 1)]
    if defect != "control":
        target = rows[0 if defect == "header" else 1]
        target[2], target[3] = replace(target[3], column_index=3), replace(target[2], column_index=4)
    page = ExtractedPage(1, tables=[ExtractedTable("t", 1, 1, rows)])
    source = RawDocumentExtraction("synthetic", "test", [page], {})
    if defect == "control":
        assert adapt_textract_extraction_to_transactions(source).transactions[0].amount == -10
    else:
        with pytest.raises(InvalidFileContentError):
            adapt_textract_extraction_to_transactions(source)


@pytest.mark.parametrize("case", ["complete", "lost_word", "history_only", "crossed", "inverted"])
@pytest.mark.parametrize("mode", ["text", "analysis"])
def test_merged_rows_and_compensating_substitution(case, mode):
    from tests.h3_finance.ownership import gateway_parser
    from tests.h3_finance.reader import render

    _, source = ledger().rows
    blocks = list(source)
    if case == "inverted":
        blocks[5]["Text"] = "Data contábil Data lançamento Tipo Descrição Valor"
        for i in (6, 13, 18):
            blocks[i]["Text"], blocks[i+1]["Text"] = blocks[i+1]["Text"], blocks[i]["Text"]
    if case == "crossed":
        # On the same day replace a full-date credit by an equal, dated
        # position. Totals and every balance equation are unchanged.
        blocks[6]["Text"], blocks[7]["Text"] = "03/04/2033", "04/04/2033"
        blocks[11]["Text"], blocks[12]["Text"] = "03/04 04/04 Saldo do dia", "R$ 50,00"
        blocks[-1]["Text"] = "R$ 30,00"
    parts = blocks[13:18]
    if case == "history_only":
        parts.pop()
        parts[-1]["Text"] = "LAGO -R$ 5,00"
    children = [dict(b, BlockType="WORD", Id="w"+b["Id"]) for b in parts]
    merged = dict(parts[0], Text=" ".join(b["Text"] for b in parts),
                  Relationships=[dict(Type="CHILD", Ids=[b["Id"] for b in children])],
                  Geometry=dict(BoundingBox=dict(Left=.04, Top=.315, Width=.92, Height=.01)))
    blocks[13:18] = [merged, *(children[:-1] if case == "lost_word" else children)]
    rows = mode, blocks
    if case in ("lost_word", "history_only"):
        with pytest.raises(InvalidFileContentError):
            gateway_parser(rows)(render("ocr", rows))
    else:
        result = gateway_parser(rows)(render("ocr", rows))
        assert [(t.date, t.description, cents(t.amount)) for t in result.transactions] == [
            (f.day, f.memo, f.cents) for f in ledger().expected]
        assert not result.parse_metrics.get("statement_validation_failed")


@pytest.mark.parametrize("field,value", [(0, "BANCO DO BRASIL"), (1, "Agência: 0001 Conta: 742537"),
                                          (1, "Agência: 0002 Conta: 742531"), (17, "-R$ 12,35"), (None, "")])
def test_two_available_layers_must_agree_on_scope(field, value):
    from tests.fixtures.positioned_cash_statements import positioned_pdf
    from tests.h3_finance.ownership import gateway_parser

    mode, blocks = ledger().rows
    raw = positioned_pdf([[(round(b["Geometry"]["BoundingBox"]["Left"] * 600),
                            round((1 - b["Geometry"]["BoundingBox"]["Top"]) * 800), b["Text"]) for b in blocks]], shuffled=True)
    if field is None:
        assert [t.amount for t in gateway_parser((mode, blocks))(raw).transactions] == [50, -12.34, -7.66]
    else:
        blocks[field]["Text"] = value
        with pytest.raises(InvalidFileContentError):
            gateway_parser((mode, blocks))(raw)


@pytest.mark.parametrize("case", ["competing", "permuted", "plain", "orphan", "scheduled"])
def test_window_requires_same_physical_row(case):
    items = [("01/01/2035 PIX A", .05, .10), ("+10,00", .8, .10),
             ("02/01/2035 PIX B", .05, .20), ("-7,00", .8, .20)]
    if case == "competing":
        items[0] = ("01/01/2035 PIX A TAXA +2,00", .05, .10)
    if case == "permuted":
        items[1], items[3] = items[3], items[1]
    if case == "orphan":
        items[1] = ("+10,00", .8, .30)
    if case == "scheduled":
        items.insert(0, ("Agendamentos futuros", .05, .05))
    lines = [ExtractedLine(str(i), 1, i, t, 99, dict(left=x, top=y, height=.012, width=.12))
             for i, (t, x, y) in enumerate(items, 1)]
    source = RawDocumentExtraction("synthetic", "test", [ExtractedPage(1, lines)], {})
    if case in ("plain", "permuted"):
        assert [r.amount for r in pdf_parser._parse_textract_tables(source, {}).transactions] == [10, -7]
    else:
        with pytest.raises(InvalidFileContentError):
            pdf_parser._parse_textract_tables(source, {})


@pytest.mark.parametrize("case", ["history", "displaced", "memo", "type", "account", "agency", "currency", "section", "same"])
@pytest.mark.parametrize("native", [False, True])
def test_physical_roles_and_boundaries(case, native):
    from tests.fixtures.positioned_cash_statements import positioned_pdf
    from tests.h3_finance.ownership import gateway_parser
    from tests.h3_finance.reader import render

    blocks = list(deepcopy(ledger().rows[1]))

    def field(text):
        return next(b for b in blocks if b["Text"] == text)

    if case == "history":
        blocks.remove(field("-R$ 12,34"))
        field("LAGO")["Text"] = "LAGO -R$ 5,00"
    elif case == "displaced":
        field("-R$ 12,34")["Geometry"]["BoundingBox"]["Left"] = .65
    elif case == "memo":
        blocks.remove(field("LAGO"))
        field("Pagamento")["Text"] = "Pagamento PIX"
    elif case == "type":
        blocks.remove(field("Pagamento"))
        field("LAGO")["Text"] = "LAGO AZUL"
    else:
        meta = deepcopy(blocks[1])
        meta["Id"] = "extra"
        meta["Geometry"]["BoundingBox"]["Top"] = .28
        meta["Text"] = {"account": "C/C 9988", "agency": "AG: 0002 CC: 742531", "currency": "Moeda USD",
                        "section": "Transações pendentes", "same": meta["Text"]}[case]
        blocks.insert(13, meta)

    def parse():
        if native:
            return pdf_parser.parse_pdf_transactions(positioned_pdf([[
                (round(b["Geometry"]["BoundingBox"]["Left"] * 600),
                 round((1 - b["Geometry"]["BoundingBox"]["Top"]) * 800), b["Text"]) for b in blocks
            ]], shuffled=True))
        rows = "text", blocks
        return gateway_parser(rows)(render("ocr", rows))

    if case == "same":
        assert [cents(r.amount) for r in parse().transactions] == [5000, -1234, -766]
    else:
        with pytest.raises(InvalidFileContentError):
            parse()


@pytest.mark.parametrize("tail", ["02/01/2035 PIX B -7,00", "Saldo do dia 10,00", "Conta: 0001",
                                  "Agendamentos futuros", "LIMITE 10,00 -7,00", "-0$ 10,00"])
def test_window_never_borrows(tail):
    with pytest.raises(InvalidFileContentError):
        window("01/01/2035 PIX A", tail, "10,00")


@pytest.mark.parametrize("route", ["analysis", "pro"])
@pytest.mark.parametrize("swap", ["cell", "word", "missing_box"])
def test_cell_indices_cannot_overrule_geometry(route, swap):
    from app.application.conversion.pro_pdf_parser import project_pro_extraction
    from tests.test_ocr_structure_experiment import evidence

    source = evidence(tables=True, tilt=0)
    page = source.pages[0]
    title = ("ASAAS CNPJ Agência 0001 Conta 123456 - 7\nPeríodo 01 de Janeiro de 2026 a 31 de Janeiro de 2026\n"
             "Extrato gerado em 01/02/2026\nSaldo inicial do período\nSaldo final do período\nData Movimentações Valor")
    page.lines.insert(0, ExtractedLine("meta", 1, 0, title))
    parse = project_pro_extraction if route == "pro" else lambda e: pdf_parser._parse_textract_tables(e, {})
    assert [t.amount for t in parse(source).transactions] == [20, -5, -5]
    a, b = page.tables[0].rows[1:3]
    if swap == "missing_box":
        a[2], b[2] = replace(a[2], bbox=None), replace(b[2], bbox=None)
        assert [t.amount for t in parse(source).transactions] == [20, -5, -5]
    if swap == "word":
        a[2], b[2] = replace(a[2], word_ids=b[2].word_ids), replace(b[2], word_ids=a[2].word_ids)
    else:
        a[2], b[2] = replace(b[2], row_index=2), replace(a[2], row_index=3)
    with pytest.raises(InvalidFileContentError):
        parse(source)


@pytest.mark.real_http
@pytest.mark.parametrize("pro", [False, True])
def test_downloads(tmp_path, monkeypatch, pro):
    from app.application.textract_extraction_mapper import map_textract_blocks_to_extraction
    from tests.ocr_conversion_http_helpers import configure_ocr
    from tests.test_ofx_identity import ids
    from tests.test_statement_review_parity import convert

    doc = ledger(variant=5)
    raw = configure_ocr(monkeypatch, map_textract_blocks_to_extraction(document_hash="test", blocks=doc.rows[1]))
    with review(tmp_path, raw, pro) as (initial, save, export, reopen):
        first = initial["preview_transactions"][0]

        def check(credit):
            state = reopen()
            expected = [(f.memo, f.cents if i else credit) for i, f in enumerate(doc.expected)]
            assert state["account_number"] == doc.account
            assert not state["pdf_processing_metrics"]["financial_controls_validated"]
            for rows in (state["preview_transactions"], state["report_transactions"], export("csv")):
                assert [(r["description"], cents(r["amount"])) for r in rows] == expected
            sheet = export("xlsx")["Conversao"][1:]
            assert [(r[1], cents(r[2] or 0) - cents(r[3] or 0)) for r in sheet] == expected
            ofx = export("ofx")
            assert ofx["BALAMT"] == []
            assert ofx["BANKID"] == ["336"] and ofx["ACCTID"] == [doc.account]
            assert ofx["CURDEF"] == ["BRL"]
            assert [d[:8] for d in ofx["DTPOSTED"]] == [f.day.replace("-", "") for f in doc.expected]
            assert list(zip(ofx["MEMO"], map(cents, ofx["TRNAMT"]), strict=True)) == expected
            assert len(set(ofx["FITID"])) == 4
            root = tmp_path / ("worker-analyses" if pro else "analyses")
            path = root / initial["analysis_id"] / "converted.ofx"
            assert ids(path.read_text(encoding="cp1252")) == ofx["FITID"]
            data, new_path = convert(tmp_path / f"reimport-{credit}", path.read_bytes(), "ofx")
            assert [(r.description, cents(r.amount)) for r in data.preview_transactions] == expected
            assert ids(new_path.read_text(encoding="cp1252")) == ofx["FITID"]
            return ofx

        original = check(5000)
        save([change(first, credit=50.01)])
        edited = check(5001)
        assert original["FITID"][0] != edited["FITID"][0]
        assert original["FITID"][1:] == edited["FITID"][1:]
        save([change(first, credit=50, action="restore")])
        assert check(5000) == original
