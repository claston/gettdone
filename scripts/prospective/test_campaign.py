"""Operação local, apenas metadados fictícios."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from . import campaign as c
from .demo import START, rows
from .causal import example_card
from .cohort import digest


class CampaignTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.now = START
        self.run_op("start", seed="074E")
        self.batch = rows()

    def run_op(self, action, **kwargs):
        return c.execute(self.path, action, now=self.now, **kwargs)

    def freeze(self):
        self.run_op("update", batch=self.batch)
        return self.run_op("freeze")

    def test_denominators_and_resume(self):
        self.run_op("update", batch=self.batch[::-1])
        s = self.freeze()
        self.assertEqual((s["eligible"], s["accepted"]), (119, 102))
        self.assertEqual(sum(s["causes"].values()), 17)
        self.assertEqual(s["attempts"], len(self.batch))
        self.assertTrue(all(s["groups"].values()))
        self.assertEqual(self.run_op("resume"), s)
        with self.assertRaises(ValueError):
            self.run_op("freeze")
        self.run_op("update", batch=[dict(self.batch[0], attempt="f"*32)])
        self.assertEqual(self.run_op("status")["deferred"], 1)
        self.assertEqual(self.run_op("status")["eligible"], 119)

    def test_no_leak_or_mutation(self):
        self.freeze()
        cards = self.run_op("cards")
        self.assertNotIn('"B"', json.dumps(cards))
        self.assertNotIn(self.batch[0]["content"], json.dumps(cards))
        case = next(iter(cards))
        with self.assertRaises(ValueError):
            self.run_op("judge", case=case, card={}, independent=True)
        with self.assertRaises(ValueError):
            self.run_op("update", batch=[dict(self.batch[0], name="proibido")])
        self.assertEqual(self.run_op("status")["investigated"], 0)

    def test_restarts_and_failure(self):
        self.freeze()
        with self.assertRaises(ValueError):
            self.run_op("start")
        for memory, free in [(1, 500), (500, 1)]:
            with patch.object(c, "resources", return_value=(memory, free)), self.assertRaises(ValueError):
                self.run_op("checkpoint")
        with patch.object(c, "save", side_effect=ConnectionError), self.assertRaises(ConnectionError):
            self.run_op("close")
        self.assertFalse(self.run_op("resume")["closed"])
        self.run_op("close")
        with patch.object(c, "save", side_effect=OSError), self.assertRaises(OSError):
            self.run_op("dispose", confirmed=True)
        self.assertFalse(self.run_op("custody")["disposed"])
        self.assertTrue(self.run_op("dispose", confirmed=True)["disposed"])
        self.assertTrue(self.run_op("custody")["disposed"])

    def test_deadline(self):
        self.freeze()
        self.now += timedelta(days=3)
        with self.assertRaises(ValueError):
            self.run_op("resume")
        self.assertTrue(self.run_op("custody")["overdue"])
        self.assertTrue(self.run_op("dispose", confirmed=True)["disposed"])

    def test_bridge_retroactively_excludes_whole_blind_cluster(self):
        self.freeze()
        self.run_op("lock", candidate="fixture-v2")
        cases = self.run_op("pending", independent=True)
        case = next(k for k, v in cases.items() if v["group"] == "B")
        self.assertNotIn(case, self.run_op("cards"))
        key = self.run_op("locate", case=case, independent=True)["attempt"]
        blind = next(r for r in self.batch if r["attempt"] == key)
        card = example_card() | {"silent_error": False}
        with self.assertRaises(ValueError):
            self.run_op("judge", case=case, card=card)
        self.run_op("judge", case=case, card=card, independent=True)
        with self.assertRaises(ValueError):
            self.run_op("judge", case=case, card=card, independent=True)
        self.run_op("checkpoint")
        late = dict(blind, content=digest("late"), attempt=digest("late-send"))
        self.run_op("update", batch=[late])
        result = self.run_op("update", batch=[dict(late, cluster=digest("another"))])
        self.assertEqual(result["blind_full"], 0)
        self.assertEqual(self.run_op("report")[0]["blind_full"], 1)
        self.assertEqual(self.run_op("inventory")["received"], result["received"] + 1)

    def test_pending_and_atomic_invalid_batch(self):
        first = dict(self.batch[0], result="pending", cluster=None)
        self.assertEqual(self.run_op("update", batch=[first])["pending"], 1)
        with self.assertRaises(ValueError):
            self.run_op("update", batch=[self.batch[1], dict(first, content=digest("conflict"))])
        self.assertEqual(self.run_op("resume")["attempts"], 1)
        self.run_op("update", batch=[dict(first, result="financial", at=START.isoformat())])
        self.assertEqual(self.run_op("freeze")["groups"], {"A": 1, "B": 0, "C": 0})

    def test_revocation_and_late_internal_test(self):
        row = self.batch[17]
        self.run_op("update", batch=[row])
        self.run_op("freeze")
        self.run_op("lock", candidate="fixture-v2")
        case = next(iter(self.run_op("cards")))
        self.run_op("update", batch=[dict(row, expires=None)])
        self.run_op("update", batch=[row])
        with self.assertRaises(ValueError):
            self.run_op("locate", independent=True, case=case)
        self.assertEqual(self.run_op("status")["unknown_expiry"], 1)
        result = self.run_op("update", batch=[dict(row, population="internal")])
        self.assertEqual(result["eligible"], 1)
        self.assertEqual(result["contaminated"], 1)
        self.assertFalse(self.run_op("pending"))
        self.assertEqual(self.run_op("inventory")["eligible"], 0)

    def test_pre_freeze_revocation_survives_reimport(self):
        row = self.batch[17]
        for expiry in (None, row["expires"], None, row["expires"]):
            self.run_op("update", batch=[dict(row, expires=expiry)])
        self.assertEqual(self.run_op("freeze")["unknown_expiry"], 1)
        case = next(iter(self.run_op("pending")))
        with self.assertRaises(ValueError):
            self.run_op("locate", independent=True, case=case)

    def test_process_crash_and_exclusive_writer(self):
        before = self.freeze()
        db = self.path / "campaign.sqlite3"
        writer = sqlite3.connect(db)
        try:
            writer.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):
                self.run_op("checkpoint")
        finally:
            writer.close()
        # Exit after writing an uncommitted transaction. Next process recovers it.
        code = """import sqlite3,sys,os
db=sqlite3.connect(sys.argv[1])
db.execute("UPDATE pilot SET data='interrupted'")
os._exit(73)
"""
        self.assertEqual(subprocess.run([sys.executable, "-c", code, str(db)]).returncode, 73)
        self.assertEqual(self.run_op("resume"), before)

    def test_real_envelope_different_keys_or_synthetic_rejected(self):
        lab = self.path / "private"
        lab.mkdir()
        with patch("scripts.prospective.inventory.check_private"), patch.dict(os.environ, PROSPECTIVE_KEY="ab"*32):
            c.execute(lab, "start", simulation=False, now=START, deadline=START+timedelta(hours=1))
            key = c.sha256(bytes.fromhex("ab"*32)).hexdigest()
            row = dict(self.batch[0], route="unknown")
            for batch in ({"key_id": "cd"*32, "rows": [row]}, {"key_id": key, "rows": self.batch}):
                with self.assertRaises(ValueError):
                    c.execute(lab, "update", simulation=False, now=START, batch=batch)
            result = c.execute(lab, "update", simulation=False, now=START, batch={"key_id": key, "rows": [row]})
            self.assertEqual(result["received"], 1)
