"""Require nonempty, successful pytest evidence even when pytest exits zero on skips."""
import sys
import xml.etree.ElementTree as ET


def verify(report, required):
    cases = ET.parse(report).findall(".//testcase")
    seen = set()
    for case in cases:
        module = case.get("classname", "").split(".")[-1]
        if required and module not in required:
            continue
        if any(case.find(tag) is not None for tag in ("skipped", "failure", "error")):
            raise ValueError(f"Required test did not pass in {module}")
        seen.add(module)
    if not seen or set(required) - seen:
        raise ValueError(f"Missing required test evidence in {report}: {sorted(set(required) - seen)}")


if __name__ == "__main__":
    verify(sys.argv[1], sys.argv[2:])
