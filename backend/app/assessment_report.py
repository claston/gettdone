"""Aggregate sanitized assessment lines from stdin. Never echo rejected input."""
import argparse
import json
import sys
from collections import Counter, defaultdict

from app.application.assessment_shadow import MULTIPLE, PREFIX, SINGLE, VERSIONS, valid_event


def summarize(lines, *, eligible=None):
    groups = defaultdict(Counter)
    rejected = initial = evaluated = 0
    for line in lines:
        if not line.startswith(PREFIX):
            continue
        try:
            event = json.loads(line[len(PREFIX):])
        except (ValueError, RecursionError):
            rejected += 1
            continue
        if not valid_event(event):
            rejected += 1
            continue
        counts = groups[event["product"] + "/" + event["phase"]]
        counts["observed"] += 1
        counts["outcome/" + event["outcome"]] += 1
        initial += event["phase"] == "initial"
        if "v3" not in event:
            continue
        evaluated += event["phase"] == "initial"
        pair = "/".join((event["outcome"], event["v3"], event["review"]))
        counts["transition/" + pair] += 1
        for field in SINGLE:
            counts[field + "/" + event[field]] += 1
        for field in MULTIPLE:
            for value in event[field]:
                counts[field + "/" + value] += 1
                if field in ("reasons", "v3_reasons"):
                    counts["transition/" + pair + "/" + field + "/" + value] += 1

    return {**VERSIONS, "rejected": rejected, "initial_observed": initial, "initial_evaluated": evaluated,
            "initial_eligible": eligible, "initial_gap": None if eligible is None else eligible - initial,
            "groups": dict(groups)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eligible", type=int, help="Independent count of completed initial pipelines in this window")
    args = parser.parse_args()
    if args.eligible is not None and args.eligible < 0:
        parser.error("Expected a nonnegative count")
    print(json.dumps(summarize(sys.stdin, eligible=args.eligible), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
