"""Recover only the named synthetic EXP-024/026/028/033 snapshots, offline."""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def collect(original, structure, text, evidence):
    manifest = Path(__file__).resolve().parents[1] / "docs" / "rel-03-5-5-matriz.csv"
    with manifest.open(encoding="utf8") as stream:
        matrix = list(csv.DictReader(stream, delimiter=";"))
    with manifest.with_name("rel-03-4-matriz.csv").open(encoding="utf8") as stream:
        keys = {row["Caso"] for row in csv.DictReader(stream, delimiter=";")}

    artifacts = {}
    refused = {"22", "27", "33", "35"}
    withheld = refused | {"16g", "17", "29"}

    def add(label, raw, expected):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", label):
            raise ValueError("Unexpected synthetic identifier")
        if hashlib.sha256(raw).hexdigest() != expected or label in artifacts:
            raise ValueError(f"Digest mismatch or duplicate: {label}")
        artifacts[label] = raw

    for group, folder, omitted in (
        ("024", original, set()),
        ("026", structure / "after", refused),
        ("028base", text / "before", refused),
        ("028", text / "policy", withheld),
    ):
        results = read(folder / "results.json")
        additional = set() if group == "024" else {"eligible", "mixed"}
        for key in sorted((keys - omitted) | additional):
            add(f"{group}_{key}", (folder / "out" / f"{key}.ofx").read_bytes(), results[key]["sha256"])

    for group, replica, expanded, side in (
        ("033base", "base355", "before355", "antes"),
        ("033", "candidate355", "after355", "depois"),
    ):
        states = read(evidence / f"{replica}.json")["states"]
        blocks = read(evidence / f"{expanded}.json")
        if {key for key, state in states.items() if "text" not in state} != withheld:
            raise ValueError("Unexpected refusal set")
        for key, state in states.items():
            if "text" not in state:
                if "converted.ofx" in state:
                    raise ValueError(f"Unexpected refusal: {key}")
                continue
            # Only the JSON snapshot used LF. Require the original byte digest.
            raw = state["text"].replace("\n", "\r\n").encode("cp1252")
            name = key if key in keys else "X-" + key
            add(f"{group}_{name}", raw, state["converted.ofx"])
        for row in matrix:
            key = row["cenario"]
            raw = blocks[key]["ofx"].encode("cp1252")
            if row["caso"].startswith("P"):
                if raw != artifacts[f"{group}_{key}"] or hashlib.sha256(raw).hexdigest() != row[f"sha256_ofx_{side}"]:
                    raise ValueError(f"Principal snapshot mismatch: {key}")
            else:
                add(f"{group}_{row['caso']}", raw, row[f"sha256_ofx_{side}"])
    if len(keys) != 50 or len(artifacts) != 435:
        raise ValueError("Incomplete historical snapshots")
    return artifacts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("original", "structure", "text", "evidence", "output"):
        parser.add_argument("--" + option, required=True, type=Path)
    args = parser.parse_args()
    samples = collect(args.original, args.structure, args.text, args.evidence)
    args.output.mkdir(parents=True, exist_ok=False)
    for name, raw in samples.items():
        (args.output / f"{name}.ofx").write_bytes(raw)
