import re

import pytest

from app.application import pdf_parser as pdf_parser_module
from app.application.errors import CrossPageTransactionSplitError, InvalidFileContentError
from app.application.normalization.text import normalize_upper_text
from app.application.pdf_parser import parse_pdf_transactions
from tests.fixtures.pdf_golden_samples import (
    PDF_GOLDEN_MINIMAL_EXPECTATIONS,
    PDF_GOLDEN_MINIMAL_SCENARIOS,
)

pytestmark = pytest.mark.pdf_golden

_MOJIBAKE_TOKENS = ("Ã", "Â", "â€", "�")


def test_pdf_golden_minimal_catalog_matches_expectations_keys() -> None:
    assert set(PDF_GOLDEN_MINIMAL_SCENARIOS.keys()) == set(PDF_GOLDEN_MINIMAL_EXPECTATIONS.keys())
    for scenario_name, scenario in PDF_GOLDEN_MINIMAL_SCENARIOS.items():
        sample_text = scenario.get("sample_text")
        sample_pages = scenario.get("sample_pages")
        assert sample_text is not None or sample_pages is not None, scenario_name
        if sample_text is not None:
            assert isinstance(sample_text, str), scenario_name
            assert sample_text.strip(), scenario_name
            assert any(char.isdigit() for char in sample_text), scenario_name
            assert not any(token in sample_text for token in _MOJIBAKE_TOKENS), scenario_name
        if sample_pages is not None:
            assert isinstance(sample_pages, list), scenario_name
            assert sample_pages, scenario_name
            for page_text in sample_pages:
                assert isinstance(page_text, str), scenario_name
                assert page_text.strip(), scenario_name
                assert any(char.isdigit() for char in page_text), scenario_name
                assert not any(token in page_text for token in _MOJIBAKE_TOKENS), scenario_name
    for scenario_name, expected in PDF_GOLDEN_MINIMAL_EXPECTATIONS.items():
        if expected.get("expected_error"):
            assert expected["expected_error"] == "cross_page_transaction_split", scenario_name
            continue
        first_transaction = expected["first_transaction"]
        last_transaction = expected["last_transaction"]
        assert first_transaction["date"], scenario_name
        assert first_transaction["type"] in {"inflow", "outflow"}, scenario_name
        assert isinstance(first_transaction["amount"], float), scenario_name
        assert isinstance(first_transaction["source_page"], int), scenario_name
        assert first_transaction["source_page"] >= 1, scenario_name
        assert isinstance(first_transaction["source_line"], int), scenario_name
        assert first_transaction["source_line"] >= 1, scenario_name
        assert last_transaction["date"], scenario_name
        assert last_transaction["type"] in {"inflow", "outflow"}, scenario_name
        assert isinstance(last_transaction["amount"], float), scenario_name
        assert isinstance(last_transaction["source_page"], int), scenario_name
        assert last_transaction["source_page"] >= 1, scenario_name
        assert isinstance(last_transaction["source_line"], int), scenario_name
        assert last_transaction["source_line"] >= 1, scenario_name
        if "description" in first_transaction:
            assert first_transaction["description"].strip(), scenario_name
        if "description" in last_transaction:
            assert last_transaction["description"].strip(), scenario_name


@pytest.mark.parametrize("scenario_name", sorted(PDF_GOLDEN_MINIMAL_SCENARIOS.keys()))
def test_pdf_parser_golden_minimal_dataset_stability(monkeypatch, scenario_name: str) -> None:
    scenario = PDF_GOLDEN_MINIMAL_SCENARIOS[scenario_name]
    expected = PDF_GOLDEN_MINIMAL_EXPECTATIONS[scenario_name]
    if expected.get("expected_error") == "cross_page_transaction_split":
        with pytest.raises(CrossPageTransactionSplitError):
            _run_pdf_parser_scenario(
                monkeypatch=monkeypatch,
                sample_text=scenario.get("sample_text"),
                sample_pages=scenario.get("sample_pages"),
                layout_override=_build_layout_override(layout_name=scenario["layout_name"]),
            )
        return
    sample = scenario.get("sample_text")
    # The original minimal fragments intentionally have no header. Exercise
    # both outcomes without changing their source lines or the golden records.
    if sample and re.search(r"(?m)^\d{2}/\d{2}(?: |$)", sample) and not re.search(r"\b\d{4}\b", sample):
        with pytest.raises(InvalidFileContentError, match="confirmar o ano"):
            _run_pdf_parser_scenario(monkeypatch=monkeypatch, sample_text=sample,
                                     layout_override=_build_layout_override(layout_name=scenario["layout_name"]))
        sample = re.sub(r"(?m)^(\d{2}/\d{2})\b", r"\1/2026", sample)
    result = _run_pdf_parser_scenario(
        monkeypatch=monkeypatch,
        sample_text=sample,
        sample_pages=scenario.get("sample_pages"),
        layout_override=_build_layout_override(layout_name=scenario["layout_name"]),
    )

    assert len(result.transactions) == expected["transactions_count"], scenario_name
    assert result.parse_metrics["selected_parser"] == expected["selected_parser"], scenario_name
    assert result.parse_metrics[
        f"canonical_source_parser_{expected['selected_parser']}_count"
    ] == expected["transactions_count"], (
        scenario_name
    )
    assert result.parse_metrics["canonical_source_parser_types"] == expected["selected_parser"], scenario_name
    assert result.parse_metrics["canonical_transactions_count"] == expected["transactions_count"], scenario_name
    assert result.parse_metrics["inline_candidates_count"] == expected["inline_candidates_count"], scenario_name
    assert result.parse_metrics["balance_consistency_checked"] == expected["balance_consistency_checked"], scenario_name
    assert result.parse_metrics["balance_consistency_failed"] == expected["balance_consistency_failed"], scenario_name
    assert result.parse_metrics["canonical_source_parser_types_count"] == 1, scenario_name
    assert result.parse_metrics["canonical_source_parser_types_list"] == expected["selected_parser"], scenario_name
    assert result.parse_metrics["canonical_warning_types_count"] >= 0, scenario_name
    assert result.parse_metrics["canonical_warning_count"] >= 0, scenario_name

    first_expected = expected["first_transaction"]
    first_transaction = result.transactions[0]
    first_canonical = result.canonical_transactions[0]
    assert first_transaction.date == first_expected["date"], scenario_name
    assert first_transaction.amount == first_expected["amount"], scenario_name
    assert first_transaction.type == first_expected["type"], scenario_name
    assert first_canonical.source_page == first_expected["source_page"], scenario_name
    assert first_canonical.source_line == first_expected["source_line"], scenario_name
    expected_description = first_expected.get("description")
    if expected_description is not None:
        assert normalize_upper_text(first_transaction.description) == normalize_upper_text(expected_description), scenario_name

    last_expected = expected["last_transaction"]
    last_transaction = result.transactions[-1]
    last_canonical = result.canonical_transactions[-1]
    assert last_transaction.date == last_expected["date"], scenario_name
    assert last_transaction.amount == last_expected["amount"], scenario_name
    assert last_transaction.type == last_expected["type"], scenario_name
    assert last_canonical.source_page == last_expected["source_page"], scenario_name
    assert last_canonical.source_line == last_expected["source_line"], scenario_name
    last_expected_description = last_expected.get("description")
    if last_expected_description is not None:
        assert normalize_upper_text(last_transaction.description) == normalize_upper_text(last_expected_description), scenario_name


def test_pdf_parser_golden_negative_unsupported_layout_message(monkeypatch) -> None:
    sample_text = "\n".join(
        [
            "Período: 04/2026",
            "10/04 1,00",
            "11/04 2,00",
        ]
    )
    with pytest.raises(InvalidFileContentError, match="unsupported table layout"):
        _run_pdf_parser_scenario(
            monkeypatch=monkeypatch,
            sample_text=sample_text,
            layout_override=None,
        )


def test_pdf_parser_golden_explicit_no_movements_is_a_successful_empty_statement(monkeypatch) -> None:
    sample_text = "\n".join(
        [
            "BANCO EXEMPLO S.A.",
            "EXTRATO CONTA CORRENTE - PERIODO 01/07/2026 A 31/07/2026",
            "CENTRAL DE ATENDIMENTO 0800 000 000",
            "SEM MOVIMENTACOES NO PERIODO",
            "SALDO FINAL DISPONIVEL",
        ]
    )
    result = _run_pdf_parser_scenario(monkeypatch=monkeypatch, sample_text=sample_text, layout_override=None)
    assert result.transactions == []
    assert result.parse_metrics["statement_no_activity"] == 1


def test_pdf_parser_golden_negative_no_pattern_message(monkeypatch) -> None:
    sample_text = "\n".join(
        [
            "RESUMO DO PERIODO",
            "SALDO DISPONIVEL",
            "SEM MOVIMENTACOES",
        ]
    )
    with pytest.raises(InvalidFileContentError, match="no recognizable transaction row pattern"):
        _run_pdf_parser_scenario(
            monkeypatch=monkeypatch,
            sample_text=sample_text,
            layout_override=None,
        )


def test_pdf_parser_golden_multi_page_traceability_keeps_source_coordinates(monkeypatch) -> None:
    page_one = "\n".join(
        [
            "BANCO INTER",
            "Período: 04/2026",
        ]
    )
    page_two = "\n".join(
        [
            "16/04 TED recebida 90,00",
            "17/04 Tarifa pacote 12,00",
        ]
    )
    result = _run_pdf_parser_scenario(
        monkeypatch=monkeypatch,
        sample_pages=[page_one, page_two],
        layout_override=None,
    )

    assert result.parse_metrics["page_count"] == 2
    assert result.parse_metrics["selected_parser"] == "inline"
    assert len(result.transactions) == 2
    assert result.transactions[0].amount == 90.0
    assert result.transactions[1].amount == -12.0
    assert result.canonical_transactions[0].source_page == 2
    assert result.canonical_transactions[0].source_line == 1
    assert result.canonical_transactions[1].source_page == 2
    assert result.canonical_transactions[1].source_line == 2


def _run_pdf_parser_scenario(
    *,
    monkeypatch,
    sample_text: str | None = None,
    sample_pages: list[str] | None = None,
    layout_override: pdf_parser_module.PdfLayoutInference | None,
):
    if sample_pages is not None:
        pages = sample_pages
    elif sample_text is not None:
        pages = [sample_text]
    else:
        raise ValueError("sample_text or sample_pages must be provided")
    monkeypatch.setattr(pdf_parser_module, "_extract_pdf_page_texts", lambda raw_bytes: pages)
    monkeypatch.setattr(pdf_parser_module, "_read_pdf_page_count", lambda raw_bytes: len(pages))
    if layout_override is not None:
        monkeypatch.setattr(pdf_parser_module, "infer_pdf_layout", lambda text: layout_override)
    return parse_pdf_transactions(b"%PDF synthetic")


def _build_layout_override(layout_name: str | None) -> pdf_parser_module.PdfLayoutInference | None:
    if not layout_name:
        return None
    return pdf_parser_module.PdfLayoutInference(
        layout_name=layout_name,
        confidence=0.9,
        used_fallback=False,
    )
