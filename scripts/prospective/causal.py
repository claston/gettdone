"""Closed recovery vocabulary and offline, synthetic differential controls."""

import re
import tomllib
from dataclasses import dataclass, fields, replace
from functools import cache
from itertools import zip_longest
from pathlib import Path

ROUTES = "unknown native local textract intermediate synthetic experimental"
STAGES = "perception route reconstruction ownership direction scope posting balance review identity delivery"
CHECKS = "coverage occurrences positions warnings conservation fitid controls"
FILES = "ofx csv xlsx report"
LEARNING = "diagnosis minimal fictional contrast negative positive ambiguous regression limits independent"
DECISIONS = {
    "full": (False, True),
    "partial": (False, False),
    "containment": (False, False),
    "regression": (True, False),
}
CHOICES = {
    "decision": "pending inconclusive unchanged " + " ".join(DECISIONS),
    "symptom": "unknown refusal divergence inversion loss duplication misassignment partial unavailable risk control",
    "route": ROUTES,
    "replay": ROUTES,
    "first": "unknown " + STAGES,
    "field": "unknown amount sign date history reference page order balance scope currency fitid coverage warning",
    "confidence": "unknown missing conflicting supported",
    "oracle": "unknown independent ambiguous",
    "level": "unknown E0 E1 E2 E3 E4 E5",
    "generalization": "unknown local family cross_family",
    "custody": "unknown absent isolated expired failed disposed",
    "next": "unknown representation geometry relation coverage control audit replication discard",
}
MULTIPLE = {
    "blockers": STAGES,
    "hypotheses": STAGES,
    "checks": CHECKS,
    "files": FILES,
    "steps": LEARNING,
    "evidence": "source native ocr geometry relations canonical diagnostics edit download exports synthetic",
}
VERSIONS = ("base", "worker", "candidate")
TIMES = ("minutes", "recovery_minutes")
FLAGS = ("verified_before", "verified_after", "silent_error")
ROUTE_EVIDENCE = {"synthetic": "synthetic", "native": "native", "textract": "ocr",
                  "intermediate": "ocr", "local": "ocr"}


@cache
def catalog():
    with (Path(__file__).resolve().parents[2] / "docs/mechanisms.toml").open("rb") as stream:
        return {row["id"]: row["pf"] for row in tomllib.load(stream)["mecanismo"]}


def blank_card():
    """One draft per frozen document. Identity and assignment stay outside."""
    return {
        **{key: values.split()[0] for key, values in CHOICES.items()},
        **{key: [] for key in (*MULTIPLE, "mechanisms", "properties")},
        **dict.fromkeys((*VERSIONS, *TIMES, *FLAGS)),
        "criteria": CHECKS.split() + FILES.split(),
        "knowledge": False,
    }


def _require(condition, field):
    if not condition:
        raise ValueError(f"Cartão inválido ou incompleto em {field}")


def _codes(values, allowed, key):
    _require(type(values) is list and all(type(v) is str and v in allowed for v in values)
             and len(values) == len(set(values)), key)


def validate_card(card):
    """Validate operator attestations. Does not infer recovery or publish evidence."""
    template = blank_card()
    _require(type(card) is dict and card.keys() == template.keys(), "schema")
    _require(card["criteria"] == template["criteria"], "criteria")
    for key, allowed in CHOICES.items():
        _require(card[key] in allowed.split(), key)
    for key, allowed in MULTIPLE.items():
        _codes(card[key], allowed.split(), key)
    index = catalog()
    _codes(card["mechanisms"], index, "mechanisms")
    _codes(card["properties"], {pf for m in card["mechanisms"] for pf in index[m]}, "properties")
    for key in VERSIONS:
        v = card[key]
        _require(v is None or (isinstance(v, str) and re.fullmatch(r"[a-f0-9]{7,40}|fixture-v[12]", v)), key)
    for key in TIMES:
        v = card[key]
        _require(v is None or (type(v) is int and 0 <= v <= 525600), key)
    if card["recovery_minutes"] is not None:
        _require(card["minutes"] is not None and card["minutes"] >= card["recovery_minutes"], "minutes")
    for key in FLAGS:
        _require(card[key] is None or type(card[key]) is bool, key)
    _require(type(card["knowledge"]) is bool, "knowledge")
    before, after = card["verified_before"], card["verified_after"]
    decision = card["decision"]
    if decision in ("pending", "inconclusive"):
        _require(after is None and (decision != "pending" or before is None), "decision")
    elif decision == "unchanged":
        _require(before is not None and before is after, "unchanged")
    else:
        _require((before, after) == DECISIONS[decision], "decision")
    if card["silent_error"] is not None:
        _require(before is not None and not (card["silent_error"] and before), "silent_error")
        _require(not card["silent_error"] or card["symptom"] not in ("refusal", "unavailable", "control"), "symptom")
    if before is not None:
        _require(card["oracle"] == "independent" and card["evidence"] and card["base"], "oracle")
        _require(ROUTE_EVIDENCE.get(card["route"]) in card["evidence"], "route")
        if card["route"] != "synthetic":
            _require(all(len(card[k] or "") == 40 for k in ("base", "worker")), "worker")
            _require("source" in card["evidence"] and card["custody"] in ("isolated", "disposed"), "source")
            if after is not None:
                _require(len(card["candidate"] or "") == 40, "candidate")
            if True in (before, after) or card["silent_error"]:
                _require("exports" in card["evidence"], "exports")
    if after is not None:
        _require(card["route"] == card["replay"] and card["candidate"], "replay")
    if True in (before, after) or card["level"] == "E5":
        _require(set(CHECKS.split()) == set(card["checks"]) and set(FILES.split()) <= set(card["files"]), "checks")
    if card["knowledge"] or card["level"] in ("E4", "E5"):
        _require(card["first"] != "unknown" and card["mechanisms"] and card["properties"], "mechanisms")
        _require(card["oracle"] == "independent" and card["symptom"] != "unknown", "diagnosis")
        _require(set(LEARNING.split()) == set(card["steps"]) and "synthetic" in card["evidence"], "steps")
        _require(before is False and card["field"] != "unknown", "contrast")
    if card["route"] == "synthetic":
        _require(card["level"] not in ("E4", "E5"), "level")
    elif decision in ("full", "partial"):
        _require(card["level"] == "E5", "level")
    if card["level"] == "E5":
        _require({"source", "exports"} <= set(card["evidence"]) and decision in ("full", "partial"), "source")
        _require(card["custody"] in ("isolated", "disposed"), "custody")
    if card["knowledge"]:
        _require(card["route"] == "synthetic" or card["level"] in ("E4", "E5"), "knowledge")


def example_card(decision="full"):
    """Invented attestations to test campaign accounting, never product results."""
    before, after = (True, True) if decision == "unchanged" else DECISIONS[decision]
    card = blank_card() | {
        "decision": decision, "verified_before": before, "verified_after": after,
        "silent_error": decision == "full", "route": "synthetic", "replay": "synthetic",
        "base": "fixture-v1", "worker": "fixture-v1", "candidate": "fixture-v2",
        "oracle": "independent", "symptom": "control" if before else "inversion",
        "evidence": ["synthetic"], "field": "sign", "confidence": "supported",
        "checks": CHECKS.split(), "files": FILES.split(), "minutes": 30,
        "recovery_minutes": 10, "custody": "absent", "next": "replication",
    }
    if decision == "full":
        card.update(first="direction", hypotheses=["perception", "ownership"],
                    blockers=["balance"], mechanisms=["M24"], properties=["PF20"],
                    steps=LEARNING.split(), knowledge=True, generalization="local")
    validate_card(card)
    return card


@dataclass(frozen=True)
class Occurrence:
    currency: str
    account: str
    date: str
    cents: int
    history: str
    reference: str | None
    page: int
    position: int
    fitid: str | None
    balance: int | None

    def __post_init__(self):
        if (type(self.cents) is not int or (self.balance is not None and type(self.balance) is not int)
                or type(self.page) is not int or type(self.position) is not int):
            raise ValueError("Centavos, página e posição exigem inteiros")


def compare(expected, observed, coverage, actual_coverage, files, actual_files):
    """Exact sequence and byte controls. Return field codes, never field values."""
    for outputs in files, actual_files:
        _require(type(outputs) is dict and set(outputs) <= set(FILES.split())
                 and all(type(v) is bytes and v for v in outputs.values()), "files")
    _require(coverage in ("complete", "partial", "unknown") and actual_coverage in
             ("complete", "partial", "unknown"), "coverage")
    expected, observed = tuple(expected), tuple(observed)
    _require(all(isinstance(row, Occurrence) for rows in (expected, observed) for row in rows), "occurrences")
    changed = {}
    for i, (left, right) in enumerate(zip_longest(expected, observed), 1):
        if left is None or right is None:
            changed[i] = ["extra" if left is None else "missing"]
        elif left != right:
            changed[i] = [f.name for f in fields(Occurrence)
                          if getattr(left, f.name) != getattr(right, f.name)]
    artifacts = sorted(key for key in set(files).union(actual_files)
                       if key not in files or key not in actual_files or files[key] != actual_files[key])
    return {"occurrences": changed, "files": artifacts, "coverage_changed": coverage != actual_coverage,
            "match": not changed and not artifacts and coverage == actual_coverage}


def demonstration():
    """Toy direction model. Opposite errors cancel while the order and sum survive."""
    gold = (
        Occurrence("BRL", "A", "2030-01-02", -750, "Compra", "X", 1, 1, "F1", 300),
        Occurrence("BRL", "A", "2030-01-02", 750, "Retorno", "Y", 1, 2, "F2", 1050),
    )

    def trial(signs, *, repair):
        # A synthetic recognition layer can reverse the signs. Independent, aligned
        # cell witnesses are required for the toy repair. No amount is inferred.
        rows = []
        for row, (token, witness) in zip(gold, signs, strict=True):
            if repair and witness is None:
                return None
            rows.append(replace(row, cents=750 * (witness if repair else token)))
        return rows

    def diff(rows):
        csv = "".join(f"{row.cents}\n" for row in rows).encode()
        return compare(gold, rows, "complete", "complete", {"csv": b"-750\n750\n"}, {"csv": csv})

    trigger = ((1, -1), (-1, 1))
    failed = trial(trigger, repair=False)
    return {
        "trigger": diff(failed), "fixed": diff(trial(trigger, repair=True)),
        "control": diff(trial(((-1, -1), (1, 1)), repair=True)),
        "ambiguous_held": trial(((1, None), (-1, 1)), repair=True) is None,
        "totals_equal": sum(row.cents for row in gold) == sum(row.cents for row in failed),
    }
