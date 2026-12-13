"""Shared acceptance contract. Persistence and review never imply consent."""
import hashlib
import json


def acceptance_fingerprint(candidates, financial_revision):
    payload = {"candidates": candidates, "financial_revision": financial_revision, "policy": 1}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def acceptance_blockers(candidate):
    reasons = []
    if candidate["state"] not in {"prepared", "candidate"}:
        reasons.append("already_accepted")
    if not candidate["reviewed"]:
        reasons.append("review_required")
    if not candidate["client_id"] or any(not row["account_id"] for row in candidate["movements"]):
        reasons.append("destination_required")
    if not candidate["movements"]:
        reasons.append("no_movements")
    if candidate.get("ambiguous"):
        reasons.append("extraction_ambiguity")
    if candidate.get("overlap"):
        reasons.append("ambiguous_overlap")
    return reasons
