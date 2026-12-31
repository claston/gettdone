"""The investigation index must work from a source export, without Git or application imports."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("knowledge", ROOT / "scripts/knowledge.py")
knowledge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(knowledge)


def test_published_anchors_and_transfer_boundaries():
    cards = knowledge.load()
    knowledge.validate(cards)
    by_id = {card["id"]: card for card in cards}
    assert {f"M{i:02}" for i in range(1, 45)} <= by_id.keys()
    for mechanism, witness in {
        "M41": "test_status_belongs_to_the_complete_history",
        "M42": "test_inactive_summary_must_never_fall_back_to_postings",
        "M43": "test_unrelated_year_cannot_supply_a_short_day",
        "M44": "test_physical_identity_survives_accounting_reversal",
    }.items():
        assert any(test.endswith("::" + witness) for test in by_id[mechanism]["testes"])
    for key in ("M04", "M05"):
        assert by_id[key]["nivel"] == "E4"
        assert by_id[key]["destino"] == "EXP-065A1"
    assert by_id["M26"]["estado"] == "hipótese"


@pytest.mark.parametrize(("query", "expected"), [
    ("saldo substitui quantia", "M26"),
    ("M04", "M04"),
    ("check_reference_witnesses", "M04"),
    ("PF28 XLSX", "M08"),
    ("etapa:roteamento", "M25"),
    ("documentos:pagamentos", "M17"),
    ("travessao", "M29"),
    ("virgula decimal CSV", "M31"),
])
def test_find_from_different_starting_points(query, expected):
    assert knowledge.search(knowledge.load(), query.split())[0]["id"] == expected


def test_review_and_gaps():
    cards = knowledge.load()
    assert not knowledge.search(cards, ["inexistente"])
    assert not knowledge.search(cards, ["documentos:PDF", "inexistente"])
    assert not knowledge.search(cards, ["documentos:PDF", "M99"])
    assert [c["id"] for c in knowledge.search(cards, ["M05"])] == ["M05"]
    gaps = {c["id"] for c in knowledge.search(cards, [], gaps=True)}
    assert gaps >= {"M26", "M30"}
    assert "M22" not in gaps
    assert knowledge.search(cards, ["M22"])[0]["protecao"] == "direta"
    changed = {"backend/app/application/parsers/pdf/sicoob_sections.py"}
    affected = knowledge.search(cards, [], changed=changed)
    assert {c["id"] for c in affected} >= {"M04", "M05", "M06"}
    assert not knowledge.search(cards, [], changed=set())


def test_cli_json_in_a_redirected_windows_stream():
    output = subprocess.check_output(
        [sys.executable, str(ROOT / "scripts/knowledge.py"), "M04", "--json"],
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    assert json.loads(output)[0]["etapa"] == "associação"


def test_gap_without_a_test_is_explicit():
    missing = {**knowledge.load()[0], "protecao": "ausente"}
    with pytest.raises(ValueError, match="M01"):
        knowledge.validate([missing])
    knowledge.validate([{**missing, "testes": ["nenhum"]}])


@pytest.mark.parametrize(("field", "bad"), [
    ("pf", ["PF99"]), ("cf", ["CF-99"]), ("adr", "062-99"),
    ("nivel", "E6"), ("contraprova", " "), ("estado", "norma"),
    ("codigo", ["../outside.py::unknown"]), ("testes", ["backend/tests/test_h3_finance.py::test_absent"]),
    ("testes", []), ("destino", ""), ("pf", ["PF01", "PF01"]),
])
def test_broken_or_misleading_card(field, bad):
    card = knowledge.load()[0]
    with pytest.raises(ValueError, match="M01"):
        knowledge.validate([{**card, field: bad}])


def test_duplicate_or_unproven_promotion():
    card = knowledge.load()[0]
    for change in ({}, {"id": "M99"}, {"id": "M99", "titulo": "Outro"}):
        with pytest.raises(ValueError):
            knowledge.validate([card, {**card, **change}])
    with pytest.raises(ValueError, match="equivalência causal"):
        knowledge.validate([{**card, "estado": "hipótese", "nivel": "E4"}])
