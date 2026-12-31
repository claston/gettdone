"""Offline historical contrasts. Run with python -m tests.h3_finance.causal_replay from backend."""
import json
import subprocess
import sys
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from traceback import walk_tb
from unittest.mock import patch
from zipfile import ZipFile

BACKEND = Path(__file__).resolve().parents[2]
BEFORE = "b1f7216336381d338eaad02a5e7b7dbb5484b206"
AFTER = "2004692a63d9a1687979b033ebc0e2581847b3fd"
ORDER = "b5aa06a8e01e0712bda71cf42566381a64702735"
OLD_DAY = "1aa3ef8b0e4784be1a3d1c81ccd62b6a129a5a29"
NEW_DAY = "a7780aeae08aa1b5b66104fa9e4d40ec763e606f"
QUOTED = "a1d19af4f83b27a3aef73d63004ae5897ba3b746"
REVISIONS = (BEFORE, AFTER, ORDER, OLD_DAY, NEW_DAY, QUOTED)


def contrast(revision, kind, variant, doc):
    from app.application import pdf_parser
    from app.application.errors import InvalidFileContentError
    from app.application.parsers.pdf import bradesco_monthly_ocr as monthly
    from app.application.parsers.pdf import reviewed_cash_columns as cash
    from app.application.textract_extraction_mapper import map_textract_blocks_to_extraction
    from tests.h3_finance.oracle import Fact, signature

    source = map_textract_blocks_to_extraction(document_hash="synthetic", blocks=doc.rows[1])
    expected = signature(doc.expected)
    periods = []

    def period(text):
        value = original(text)
        periods.append(value)
        return value

    original = cash.labelled_row_period
    with patch.object(cash, "labelled_row_period", period), patch.object(monthly, "_row", wraps=monthly._row) as rows:
        try:
            result = pdf_parser._parse_scanned_pdf_with_textract_text_pages(source)
        except InvalidFileContentError as error:
            frames = {f.f_code.co_name: f.f_locals for f, _ in walk_tb(error.__traceback__)}
            assert variant and frames["parse_reviewed_cash"]["kind"] == "sicoob_modern"
            if kind == "fragment" and revision == BEFORE:
                parts = frames["parse_reviewed_cash"]["references"]
                assert len(parts) == 2 and " ".join(p.text for p in parts) == doc.expected[0].ref
                assert "referências de documento ambíguas" in str(error)
                return "parse_reviewed_cash: two references"
            context = frames["contextual_row_date"]
            assert periods == [context["period"]] and context["fallback_year"] is None
            if kind == "agenda" and revision == BEFORE:
                assert context["value"] == "03/08" and periods[0][1].endswith("-07-31")
                return "contextual_row_date: scheduled 03/08 outside cash period"
            assert kind == "period_order" and periods == [(None, None)] and context["value"] == "03/07"
            return "labelled_row_period: no range, contextual_row_date: no year"

    actual = []
    for tx, row in zip(result.transactions, result.canonical_transactions, strict=True):
        assert row.source_page == 1
        cents = Decimal(str(tx.amount)) * 100
        assert cents == int(cents)
        actual.append(Fact(tx.date, int(cents), tx.description, row.external_reference_id or ""))
    if kind == "linked_day":
        assert result.layout.layout_name == "bradesco_extrato_mensal_dia_historico_valor_ocr_v1"
        if revision == OLD_DAY and variant:
            assert rows.call_args_list[1].args[2] == doc.expected[0].day
            assert signature(actual) == (expected[0], (expected[0][0], *expected[1][1:]), expected[2])
            return "parse_bradesco_monthly: inherited 02 instead of printed 03"
    else:
        assert result.layout.layout_name == "sicoob_modern_printed_cash_columns_v1"
        assert periods == [(doc.expected[0].day[:7] + "-01", doc.expected[0].day[:7] + "-31")]
        assert not variant or (revision != BEFORE and kind != "period_order")
        if variant:
            assert doc.warning in result.canonical_transactions[0].warnings
            assert result.parse_metrics["scheduled_entries_excluded"] == doc.scheduled
    assert signature(actual) == expected
    return "exact"


def quoted_contrast():
    """The memo can supply a wrong year to both stages even with two valid checks."""
    from app.application.parsers.pdf import reviewed_cash_columns as cash
    from app.application.parsers.pdf import statement_row_context as dates
    from tests.h3_finance.cases import Scenario, build
    from tests.h3_finance.oracle import signature
    from tests.h3_finance.reader import observe

    for kind, variant in (("quoted_period", 0), ("quoted_period", 1), ("quoted_full", 0)):
        doc = build(Scenario(kind, "ocr", cents=4321, variant=variant))
        with (patch.object(cash, "contextual_row_date", wraps=cash.contextual_row_date) as resolve,
              patch.object(dates, "unique_document_period", wraps=dates.unique_document_period) as coverage):
            out = observe("ocr", doc.rows)
        if kind == "quoted_period" and not variant:
            assert out.blocked and not resolve.called
            assert coverage.call_args.args[0] == [("01/07/2038", "31/07/2038"), ("01/07/2037", "31/07/2037")]
            decision = "conflicting periods before dating"
        else:
            assert resolve.call_args_list[0].args[1] == ("2037-07-01", "2037-07-31")
            wanted = signature(doc.expected)
            if variant:
                wanted = tuple(("2037" + day[4:], *fields) for day, *fields in wanted)
            assert signature(out.entries) == signature(out.parsed) == wanted
            assert out.validated and out.checks == 2 and out.advice == "safe_to_export"
            decision = "memo supplied 2037 instead of 2038" if variant else "exact"
        print(json.dumps(dict(revision=QUOTED[:7], kind=kind, variant=variant, decision=decision)))


def replay(revision):
    from tests.h3_finance.sicoob import PAIRS, ledger
    from tests.h3_finance.temporal import linked_day

    if revision == QUOTED:
        return quoted_contrast()
    kinds = ("linked_day",) if revision in (OLD_DAY, NEW_DAY) else PAIRS
    for kind in kinds:
        for seed in ((0,) if kind == "linked_day" else (17, 29, 58, 94)):
            for variant in (0, 1):
                doc = linked_day(variant) if kind == "linked_day" else ledger(
                    kind, variant, 1700 + seed * 19, year=2030 + seed % 7, shift=seed / 10000)
                decision = contrast(revision, kind, variant, doc)
                print(json.dumps(dict(revision=revision[:7], kind=kind, seed=seed, variant=variant, decision=decision)))


def run_isolated(revision):
    # Only fixed, trusted product revisions. Keep today's fixtures in every process.
    if not __debug__ or revision not in REVISIONS:
        raise ValueError("use a pinned revision with assertions enabled")
    data = subprocess.check_output(["git", "archive", "--format=zip", revision, "backend/app"], cwd=BACKEND.parent)
    with TemporaryDirectory(prefix="h3-history-") as directory:
        with ZipFile(BytesIO(data)) as archive:
            archive.extractall(directory)
        root = Path(directory) / "backend"
        sys.path[:0] = [str(root), str(BACKEND)]
        import app

        assert Path(app.__file__).resolve().is_relative_to(root.resolve())
        replay(revision)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for commit in REVISIONS:
            subprocess.run([sys.executable, "-I", "-B", __file__, commit], check=True)
    else:
        run_isolated(sys.argv[1])
