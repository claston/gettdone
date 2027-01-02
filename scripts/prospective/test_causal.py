"""Fictitious controls for causal cards and the occurrence comparator."""

import unittest
from dataclasses import replace

from scripts.prospective.causal import (
    Occurrence,
    blank_card,
    compare,
    demonstration,
    example_card,
    validate_card,
)


class Cards(unittest.TestCase):
    def test_examples(self):
        validate_card(blank_card())
        for decision in ("full", "partial", "regression", "unchanged"):
            card = example_card(decision)
            validate_card(card)
            self.assertEqual(card["decision"], decision)
        self.assertFalse(example_card()["verified_before"])
        self.assertTrue(example_card()["verified_after"])

    def test_fail_closed(self):
        for mutation in (
            {"note": "private"}, {"minutes": True}, {"silent_error": 1},
            {"candidate": "abc"}, {"symptom": "raw-text"}, {"mechanisms": ["M9999"]},
            {"blockers": ["ocr", "ocr"]}, {"properties": ["PF900"]},
            {"oracle": "unknown"}, {"checks": ["controls"]}, {"verified_before": True},
            {"verified_after": None}, {"route": "textract", "replay": "local"},
            {"level": "E5"}, {"knowledge": 1}, {"files": ["ofx"]},
            {"steps": ["minimal"]}, {"generalization": "proven"}, {"criteria": []},
            {"symptom": "refusal"},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_card(example_card() | mutation)

    def test_no_unearned_credit(self):
        for mutation in (
            {"knowledge": True}, {"verified_before": False}, {"silent_error": True},
            {"decision": "full"}, {"level": "E4"},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_card(blank_card() | mutation)

    def test_production_parity_requires_same_path_and_evidence(self):
        card = example_card() | dict(
            base="a"*40, candidate="b"*40, worker="c"*40, level="E5",
            route="intermediate", replay="intermediate", custody="disposed",
            evidence=["source", "ocr", "synthetic", "exports"],
        )
        validate_card(card)
        for mutation in (
            {"worker": None}, {"replay": "textract"}, {"replay": "local"},
            {"evidence": ["source", "synthetic", "exports"]}, {"custody": "failed"},
            {"evidence": ["ocr", "synthetic", "exports"]}, {"level": "E4"},
            {"decision": "partial", "verified_after": False, "checks": [], "files": []},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_card(card | mutation)

    def test_audit_without_recovery_also_needs_source_and_files(self):
        card = example_card("unchanged") | dict(
            route="native", replay="native", base="a"*40, candidate="b"*40, worker="c"*40,
            custody="disposed", evidence=["native", "source", "exports"],
        )
        validate_card(card)
        for mutation in ({"custody": "absent"}, {"evidence": ["native"]}, {"base": "a"*7},
                         {"evidence": ["native", "source"]}):
            with self.assertRaises(ValueError):
                validate_card(card | mutation)


class Comparison(unittest.TestCase):
    row = Occurrence("BRL", "A", "2030-01-02", -750, "Compra", "X", 1, 2, "F1", 300)
    files = {"csv": b"sample"}

    def diff(self, observed, files=None):
        return compare((self.row, self.row), observed, "complete", "complete", self.files,
                       self.files if files is None else files)

    def test_field_and_multiplicity(self):
        for field, value in dict(currency="USD", account="B", date="2030-02-01", cents=750,
                                 history="Venda", reference="Y", page=2, position=1,
                                 fitid="F2", balance=None).items():
            with self.subTest(field=field):
                other = replace(self.row, **{field: value})
                self.assertEqual(self.diff((self.row, other))["occurrences"], {2: [field]})
        self.assertEqual(self.diff((self.row,))["occurrences"], {2: ["missing"]})
        self.assertEqual(self.diff((self.row,) * 3)["occurrences"], {3: ["extra"]})
        self.assertFalse(self.diff((self.row, self.row), {})["match"])
        self.assertFalse(self.diff((self.row, self.row), {"csv": b"changed"})["match"])
        self.assertTrue(self.diff((self.row, self.row))["match"])
        self.assertFalse(compare((), (), "complete", "partial", {}, {})["match"])
        with self.assertRaises(ValueError):
            replace(self.row, cents=-750.0)

    def test_controls(self):
        demo = demonstration()
        self.assertFalse(demo["trigger"]["match"])
        self.assertTrue(demo["totals_equal"])
        self.assertTrue(demo["fixed"]["match"])
        self.assertTrue(demo["control"]["match"])
        self.assertTrue(demo["ambiguous_held"])
