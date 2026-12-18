"""Enforce worker scan gates with an exact, expiring exception and runtime evidence.

Raw scanner reports are never modified. Scanner execution errors must stop the
calling workflow before this policy runs. ECR input is a complete Basic scan.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

BLOCKING = {"HIGH", "CRITICAL"}
GLIBC_CVE = "CVE-2026-146838"
GLIBC_PACKAGES = {"libc6", "libc-gconv-modules-extra"}
SEVERITIES = BLOCKING | {"MEDIUM", "LOW", "INFORMATIONAL", "UNDEFINED", "UNKNOWN", "NONE"}
RULE_FIELDS = {"id", "package", "version", "severity", "runtime", "expires_at", "reason", "references"}
OPTIONAL_OPENSSL_CVES = {"CVE-2026-121482", "CVE-2026-84786", "CVE-2026-95691", "CVE-2026-88823",
                         "CVE-2026-107493", "CVE-2026-107496", "CVE-2026-95692", "CVE-2026-107494"}


def validate_policy(policy):
    if set(policy) != {"schema_version", "exceptions"} or policy["schema_version"] != 1:
        raise ValueError("Unsupported exception policy schema")
    if not isinstance(policy["exceptions"], list):
        raise ValueError("Exception rules must be a list")
    for rule in policy["exceptions"]:
        if set(rule) != RULE_FIELDS:
            raise ValueError("Exception rule has missing or unknown fields")
        if any(not isinstance(rule[key], str) or not rule[key].strip() for key in RULE_FIELDS - {"references"}):
            raise ValueError("Exception fields must be nonempty strings")
        if rule["severity"] not in BLOCKING or any(c in rule["version"] for c in "*<>="):
            raise ValueError("Exception requires an exact version and severity")
        if not rule["references"] or not all(isinstance(ref, str) and ref.startswith("https://") for ref in rule["references"]):
            raise ValueError("Exception requires supporting references")
        date.fromisoformat(rule["expires_at"])


def finding(cve, package, version, severity, *, eligible):
    if severity not in SEVERITIES:
        raise ValueError("Missing or unsupported finding severity")
    return {"id": cve, "package": package, "version": version, "severity": severity, "eligible": eligible}


def reviewed_glibc_inventory(result):
    packages = [p for p in result.get("Packages") or [] if p.get("Name") in GLIBC_PACKAGES]
    return (Counter(p["Name"] for p in packages) == Counter(GLIBC_PACKAGES)
            and all(p.get("SrcName") == "glibc" and p.get("Arch") == "amd64"
                    and p.get("Version") == p.get("SrcVersion") == "2.43"
                    and p.get("Release") == p.get("SrcRelease") == "10" for p in packages))


def trivy_findings(report):
    os_info = report.get("Metadata", {}).get("OS", {})
    results = report.get("Results")
    if report.get("SchemaVersion") != 2 or not isinstance(results, list) or not results:
        raise ValueError("Missing Trivy scan results")
    if os_info.get("Family") != "debian" or str(os_info.get("Name", "")).split(".")[0] != "13":
        raise ValueError("Expected the Debian 13 worker scan")
    findings = []
    for result in results:
        for item in result.get("Vulnerabilities") or []:
            eligible = result.get("Class") == "os-pkgs" and result.get("Type") == "debian"
            if item.get("VulnerabilityID") == GLIBC_CVE:
                eligible = (eligible and item.get("Status") == "affected"
                            and item.get("FixedVersion") in (None, "")
                            and (item.get("DataSource") or {}).get("ID") == "debian"
                            and reviewed_glibc_inventory(result))
            findings.append(finding(item.get("VulnerabilityID"), item.get("PkgName"), item.get("InstalledVersion"),
                                    item.get("Severity"), eligible=eligible))
    return findings


def ecr_findings(report, *, image_digest, verified_image_digest):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_digest or ""):
        raise ValueError("ECR gate requires the immutable target image digest")
    if report.get("imageId", {}).get("imageDigest") != image_digest:
        raise ValueError("ECR scan belongs to a different image")
    if report.get("imageScanStatus", {}).get("status") != "COMPLETE" or report.get("nextToken"):
        raise ValueError("ECR scan is incomplete or not fully paginated")
    scan = report.get("imageScanFindings")
    if not isinstance(scan, dict) or "enhancedFindings" in scan:
        raise ValueError("Expected a complete ECR Basic scan; Enhanced requires its own adapter")
    counts = scan.get("findingSeverityCounts")
    items = scan.get("findings")
    if not isinstance(counts, dict) or not isinstance(items, list):
        raise ValueError("Missing ECR findings or severity counts")
    if any(key not in SEVERITIES or type(value) is not int or value < 0 for key, value in counts.items()):
        raise ValueError("Invalid ECR severity counts")
    findings = []
    for item in items:
        attributes = {a["key"]: a["value"] for a in item.get("attributes", [])}
        eligible = verified_image_digest == image_digest
        if item.get("name") == GLIBC_CVE:
            eligible = (eligible and attributes.get("fixed_version") in (None, "")
                        and len(attributes) == len(item.get("attributes", [])))
        findings.append(finding(item.get("name"), attributes.get("package_name"), attributes.get("package_version"),
                                item.get("severity"), eligible=eligible))
    actual_counts = Counter(item["severity"] for item in findings)
    if any(counts.get(key, 0) != actual_counts[key] for key in SEVERITIES):
        raise ValueError("ECR counts do not match detailed findings; refusing a partial scan")
    return findings


def runtime_matches(rule, evidence, openssl_evidence, glibc_evidence, today):
    if rule["id"] == GLIBC_CVE or rule["package"] in GLIBC_PACKAGES:
        proof = glibc_evidence or {}
        return (rule["id"] == GLIBC_CVE and rule["package"] in GLIBC_PACKAGES
                and rule["severity"] == "HIGH" and date(2026, 12, 18) <= today < date(2027, 1, 2)
                and rule["version"] == proof.get("package") == "2.43-10"
                and rule["runtime"] == proof.get("runtime") == "2.43"
                and proof.get("locale") == "C" and proof.get("python_encoding") == "utf-8"
                and proof.get("converters") == ["CP1255", "CP1258"]
                and all(proof.get(key) == "passed" for key in ("inventory", "loaded_files", "localhost_resolution")))
    if rule["package"] == "libssl3t64":
        if rule["id"] not in OPTIONAL_OPENSSL_CVES | {"CVE-2026-124709"}:
            return False
        proof = openssl_evidence or {}
        if rule["id"] in OPTIONAL_OPENSSL_CVES:
            if (proof.get("optional_crypto_assessment") != "lambda-client-no-optional-crypto-v1"
                    or proof.get("optional_crypto") != "passed"
                    or not all(type(proof.get(key)) is int and proof[key] > 0
                               for key in ("optional_python_files", "optional_native_files"))):
                return False
        checks = ("inventory", "dependencies", "application", "native_callers", "tls_client", "datagram_rejected")
        return (proof.get("package") == rule["version"] and proof.get("runtime") == rule["runtime"]
                and proof.get("assessment") == "lambda-client-no-quic-server-v1"
                and all(proof.get(check) == "passed" for check in checks)
                and all(type(proof.get(key)) is int and proof[key] > 0
                        for key in ("source_files", "native_files", "distribution_count")))
    return (rule["package"] == "zlib1g" and evidence.get("package") == rule["version"]
            and evidence.get("runtime") == rule["runtime"]
            and evidence.get("regression") == "passed")


def evaluate(report, *, scanner, policy, evidence, today, image_digest="", verified_image_digest="",
             openssl_evidence=None, glibc_evidence=None):
    validate_policy(policy)
    if scanner == "trivy":
        findings = trivy_findings(report)
    elif scanner == "ecr":
        findings = ecr_findings(report, image_digest=image_digest, verified_image_digest=verified_image_digest)
    else:
        raise ValueError("Unsupported scanner")
    decision = {"scanner": scanner, "evaluated_on": today.isoformat(), "accepted": [], "blocking": []}
    for item in findings:
        if item["severity"] not in BLOCKING:
            continue
        match = next((rule for rule in policy["exceptions"]
                      if item["eligible"] and all(rule[key] == item[key] for key in ("id", "package", "version", "severity"))
                      and today < date.fromisoformat(rule["expires_at"])
                      and runtime_matches(rule, evidence, openssl_evidence, glibc_evidence, today)), None)
        item = {key: value for key, value in item.items() if key != "eligible"}
        if match:
            decision["accepted"].append({**item, **{key: match[key] for key in ("reason", "expires_at", "references")}})
        else:
            decision["blocking"].append(item)
    return decision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scanner", choices=("trivy", "ecr"), required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=Path(".github/worker-vulnerability-exceptions.json"))
    parser.add_argument("--runtime-evidence", type=Path)
    parser.add_argument("--openssl-evidence", type=Path)
    parser.add_argument("--glibc-evidence", type=Path)
    parser.add_argument("--image-digest", default="")
    parser.add_argument("--verified-image-digest", default="")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    evidence = {}
    if args.runtime_evidence and args.runtime_evidence.is_file():
        evidence = json.loads(args.runtime_evidence.read_text(encoding="utf-8"))
    openssl_evidence = None
    if args.openssl_evidence and args.openssl_evidence.is_file():
        openssl_evidence = json.loads(args.openssl_evidence.read_text(encoding="utf-8"))
    glibc_evidence = None
    if args.glibc_evidence and args.glibc_evidence.is_file():
        glibc_evidence = json.loads(args.glibc_evidence.read_text(encoding="utf-8"))
    decision = evaluate(json.loads(args.report.read_text(encoding="utf-8")), scanner=args.scanner,
                        policy=json.loads(args.policy.read_text(encoding="utf-8")), evidence=evidence,
                        today=datetime.now(timezone.utc).date(), image_digest=args.image_digest,
                        verified_image_digest=args.verified_image_digest, openssl_evidence=openssl_evidence,
                        glibc_evidence=glibc_evidence)
    output = json.dumps(decision, indent=2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(f"\n## {args.scanner.upper()} worker security decision\n\n"
                         f"Accepted exceptions: {len(decision['accepted'])}; blocking findings: {len(decision['blocking'])}.\n\n"
                         f"```json\n{output}\n```\n")
    return 1 if decision["blocking"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
