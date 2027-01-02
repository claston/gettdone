"""The offline reader accepts metrics only, never raw observations."""

import base64
import hashlib
import re
import unittest

from scripts.prospective.dashboard import render


def sample(**extra):
    return dict(
        {
            "at": "2027-01-04T13:00:00+00:00",
            "simulation": True,
            "closed": False,
            "frozen": True,
            "received": 104,
            "attempts": 110,
            "retries": 2,
            "pending": 0,
            "deferred": 0,
            "eligible": 100,
            "accepted": 92,
            "risky": 10,
            "expiring": 3,
            "expired": 7,
            "unknown_expiry": 4,
            "investigated": 12,
            "correct_before": 5,
            "correct_after": 7,
            "audited_before": 10,
            "audited_after": 9,
            "full": 3,
            "partial": 1,
            "silent": 2,
            "regressions": 1,
            "net": 2,
            "blind_full": 1,
            "blind_audited": 2,
            "knowledge": 1,
            "minutes": 81,
            "timed": 6,
            "contaminated": 1,
            "groups": {"A": 14, "B": 4, "C": 7},
            "populations": {"external": 90, "internal": 4, "unknown": 10},
            "causes": {"financial": 6, "pattern": 2},
            "risks": {"direction": 4, "balance": 3, "partial": 3},
        },
        **extra,
    )


class TestDashboard(unittest.TestCase):
    def test_only_numeric_allowlisted_data_and_fixed_code(self):
        attack = "</script><script>alert('private')</script>"
        html = render([sample(notes=attack, causes={attack: 1, "financial": 6})])
        self.assertNotIn("private", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("unsafe-inline", html)
        self.assertNotRegex(html, r"\b(?:src|href|action)=")
        for tag in ["script", "style"]:
            source, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
            digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", html)
        for bad in ({"at": attack}, {"eligible": True}, {"groups": {"B": attack}}, {"received": -1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                render([sample(**bad)])

    def test_rounding_coverage_and_previous_checkpoint(self):
        html = render([sample(), sample(at="2027-01-04T15:00:00Z", correct_after=8)])
        self.assertIn("92,00%", html)
        self.assertIn("7,00%", html)
        self.assertIn("8,00%", html)
        historical = render([sample(received=1401, eligible=1389, accepted=1253, correct_after=0)])
        for target, missing, required in [(95, 67, 1320), (97, 95, 1348), (99, 123, 1376)]:
            self.assertIn(f"<th>{target}%</th><td>{missing}</td><td>{required}</td>", historical)
        self.assertIn("Simulação", html)
        self.assertIn("04/01/2027", html)
        self.assertEqual(html.count('class="snapshot"'), 2)
        self.assertIn("Inconclusivos", html)
        self.assertNotIn("Simulação", render([sample(simulation=False)]))

    def test_no_denominator_is_not_zero_percent(self):
        html = render([sample(eligible=0, accepted=0, correct_before=0, correct_after=0,
                              audited_before=0, audited_after=0, groups={}, investigated=0,
                              blind_audited=0, blind_full=0)])
        self.assertIn("N/D", html)
        self.assertNotIn("0,00%", html)
        self.assertNotIn("NaN", html)
        self.assertIn("Sem checkpoints", render([]))
