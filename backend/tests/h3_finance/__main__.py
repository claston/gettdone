"""Run from backend with python -m tests.h3_finance."""

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path
from time import perf_counter

from .cases import CASES, Scenario, build
from .mechanisms import MECHANISMS
from .oracle import CATALOG
from .preflight import check_environment


def select(mode, pf=None, path=None, name=None, mechanism=None):
    formats = {"csv", "xlsx", "pdf", "grid", "ocr"}
    if path:
        stem = Path(path).stem.lower()
        if stem in {"csv", "xlsx", "column_mapping", "operation_status", "sheet"}:
            formats = {"csv", "xlsx"}
        elif "pdf" in Path(path).parts or "pdf" in stem or "ocr" in stem:
            formats = {"grid", "ocr", "pdf"}
        # Shared and unknown paths deliberately keep all families.
    return tuple(
        case
        for case in CASES
        if case.fmt in formats
        and (not mechanism or case.name in MECHANISMS[mechanism].cases)
        and (not name or case.name == name)
        and (not pf or pf in build(case).properties)
        and (mode == "list" or case.diagnostic == (mode == "diagnose") or (mode == "explore" and name))
    )


def encode(record):
    return json.dumps(record, ensure_ascii=False, default=lambda x: x.isoformat() if isinstance(x, date) else sorted(x))


def restore(line):
    record = json.loads(line)
    data = record["case"]
    data["day"] = date.fromisoformat(data["day"])
    data["more"] = tuple(data["more"])
    case = Scenario(**data)
    if json.loads(encode(asdict(build(case)))) != record["expected"]:
        raise ValueError("replay contract changed, use the original checkout")
    return case


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("list", "preflight", "quick", "diagnose", "explore", "replay"))
    parser.add_argument("--pf", choices=CATALOG)
    parser.add_argument("--mechanism", choices=MECHANISMS, help="narrow the selection to indexed synthetic cases")
    parser.add_argument("--path", help="changed source path, conservative fallback to all families")
    parser.add_argument("--case", choices=[c.name for c in CASES])
    parser.add_argument("--record", type=Path, help="create a new JSONL evidence file")
    parser.add_argument("--input", type=Path, help="replay a synthetic JSONL evidence file")
    parser.add_argument("--examples", type=int, default=30)
    parser.add_argument("--seed", type=int, default=46172)
    args = parser.parse_args(argv)
    if args.examples < 1:
        parser.error("positive example budget required")
    if args.mode == "replay":
        if not args.input or args.pf or args.path or args.case or args.mechanism:
            parser.error("replay requires --input and no selection filters")
        selected = tuple(restore(line) for line in args.input.read_text(encoding="utf8").splitlines())
    else:
        selected = select(args.mode, args.pf, args.path, args.case, args.mechanism)
    if not selected:
        parser.error("empty selection, check the tier and filters with list")
    if args.mode == "list":
        for key, route in MECHANISMS.items():
            if (not args.mechanism or key == args.mechanism) and any(c.name in route.cases for c in selected):
                print(key, route.property, route.risk)
                if route.test:
                    print("pytest", route.test)
        for case in selected:
            print("diagnose" if case.diagnostic else "quick", case.name, *sorted(build(case).properties))
        for code, description in CATALOG.items():
            if any(code in build(c).properties for c in selected):
                print(code, description)
        return 0

    start = perf_counter()
    try:
        check_environment(args.mode == "explore")
    except (ImportError, RuntimeError) as exc:
        parser.error(str(exc))
    if args.mode == "preflight":
        return 0

    from .reader import check

    count = failures = 0

    def visit(case):
        nonlocal count, failures
        verdict = check(case)
        count += 1
        failures += int(not verdict.ok)
        print(case.name, verdict.result, "failed", sorted(verdict.failed), "unknown", sorted(verdict.unknown))
        doc = build(case)
        record = dict(case=asdict(case), seed=args.seed, expected=asdict(doc), verdict=asdict(verdict))
        line = encode(record)
        if stream:
            print(line, file=stream, flush=True)
        elif not verdict.ok:
            print(line)

    stream = args.record.open("x", encoding="utf8") if args.record else None
    try:
        if args.mode == "explore":
            from .generative import campaign

            campaign(selected, args.examples, args.seed, visit)
        else:
            for case in selected:
                visit(case)
    finally:
        if stream:
            stream.close()
    print(f"{count} cases, {failures} non-passing, {perf_counter() - start:.3f}s")
    return int(not count or failures > 0)


if __name__ == "__main__":
    sys.exit(main())
