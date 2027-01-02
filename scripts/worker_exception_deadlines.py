"""Report UTC deadlines without deciding whether a worker image is safe."""
import argparse
import json
import runpy
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / ".github/worker-vulnerability-exceptions.json"


def upcoming(policy, today, days):
    validate = runpy.run_path(str(ROOT / "scripts/check_worker_vulnerabilities.py"))["validate_policy"]
    validate(policy)
    return [rule for rule in policy["exceptions"]
            if 0 <= (date.fromisoformat(rule["expires_at"]) - today).days <= days]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7, help="Advance warning in UTC calendar days")
    parser.add_argument("--policy", type=Path, default=POLICY)
    parser.add_argument("--alert", action="store_true", help="Exit 1 on deadlines in the independent monitor")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be positive")
    today = datetime.now(timezone.utc).date()
    rules = upcoming(json.loads(args.policy.read_text(encoding="utf-8")), today, args.days)
    print(f"Worker exception deadlines on {today} UTC or within {args.days} days: {len(rules)}")
    for rule in rules:
        expiry = date.fromisoformat(rule["expires_at"])
        state = "expired" if expiry == today else "expires"
        # Do not let policy fields inject GitHub Actions workflow commands.
        item = json.dumps([rule[key] for key in ("id", "package", "version")]).replace("%", "%25")
        print(f"::warning::{item} {state} {expiry} 00:00 UTC. Check the raw worker scan and vendor fix.")
    return int(args.alert and bool(rules))


if __name__ == "__main__":
    raise SystemExit(main())
