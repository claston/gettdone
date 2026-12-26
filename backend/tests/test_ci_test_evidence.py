import runpy
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci_test_evidence.py"


def verify(tmp_path, cases, *required):
    path = tmp_path / "result.xml"
    path.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>", encoding="utf-8")
    runpy.run_path(str(SCRIPT))["verify"](path, required)


@pytest.mark.parametrize("invalid", ["", '<testcase classname="tests.test_a"><skipped/></testcase>',
                                     '<testcase classname="tests.test_a"><failure/></testcase>',
                                     '<testcase classname="tests.test_a"><error/></testcase>'])
def test_rejects_empty_skipped_and_failed_suites(tmp_path, invalid):
    with pytest.raises(ValueError):
        verify(tmp_path, invalid)


def test_only_optional_modules_can_skip_in_general_suite(tmp_path):
    cases = '<testcase classname="backend.tests.test_a"/><testcase classname="tests.test_other"><skipped/></testcase>'
    verify(tmp_path, cases, "test_a")
    for required in [(), ("test_a", "test_b"), ("test_other",)]:
        with pytest.raises(ValueError):
            verify(tmp_path, cases, *required)
