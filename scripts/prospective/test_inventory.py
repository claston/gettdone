"""Dados inventados. Nenhuma conexão é necessária para estes testes."""

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from . import inventory as inv


def sample(**fields):
    return dict({
        "doc": "a" * 64, "event": "id-ficticio", "at": datetime(2027, 1, 4, tzinfo=UTC),
        "family": "leitor-ficticio", "expires": None, "eligible": True, "status": "failed",
        "reason": "financial_validation_failed", "ocr": True, "engine": "aws_textract",
        "native": False, "tries": 2, "balance": True, "partial": False, "direction": True,
        "review": False, "edited": False, "download": False,
    }, **fields)


class InventoryTest(unittest.TestCase):
    def test_no_identifiers_or_unjustified_evidence(self):
        key = b"x" * 32
        first = inv.convert([sample()], key)[0]
        self.assertEqual(first["flags"], ["balance", "direction"])
        self.assertEqual(first["result"], "financial")
        self.assertEqual(first["route"], "textract")
        self.assertEqual(first["retries"], 1)
        self.assertIsNone(first["cluster"])
        self.assertIsNone(first["expires"])
        self.assertIsNone(first["worker"])
        self.assertEqual(first["population"], "unknown")
        self.assertEqual(first["evidence"], ["diagnostics"])
        self.assertNotIn("ficticio", json.dumps(first))
        self.assertNotIn("a"*64, json.dumps(first))
        retry = inv.convert([sample(event="outro")], key)[0]
        self.assertEqual(first["content"], retry["content"])
        self.assertNotEqual(first["attempt"], retry["attempt"])
        self.assertNotEqual(first["content"], inv.convert([sample()], b"y"*32)[0]["content"])

    def test_reject_duplicate_join_and_missing_identity(self):
        for batch in [[sample(), sample()], [sample(doc=None)], [sample(at=datetime(2027, 1, 4))]]:
            with self.assertRaises(ValueError):
                inv.convert(batch, b"f" * 32)

    def test_distinct_ocr_provenance_and_open_events(self):
        key = b"x" * 32
        row = inv.convert([sample(engine="other", status="processing")], key)[0]
        self.assertEqual((row["route"], row["result"]), ("unknown", "pending"))
        row = inv.convert([sample(engine="tesseract", status="sucesso", partial=True)], key)[0]
        self.assertEqual((row["route"], row["result"]), ("local", "accepted"))
        self.assertIn("partial", row["flags"])
        row = inv.convert([sample(engine="aws_textract", ocr=False, native=True)], key)[0]
        self.assertEqual(row["route"], "native")

    def test_fail_closed(self):
        with patch.object(inv, "fetch") as execute:
            self.assertEqual(inv.main([]), 0)
            self.assertNotEqual(inv.main(["--authorized"]), 0)
            execute.assert_not_called()
        with tempfile.TemporaryDirectory() as td:
            lab = Path(td)
            (lab / ".git").mkdir()
            with self.assertRaises(ValueError):
                inv.check_private(lab)
        now = datetime.now(UTC)
        for a, b in [(now, now), (now, now + timedelta(days=1)), (now - timedelta(days=2), now)]:
            with self.assertRaises(ValueError):
                inv.window(a.isoformat(), b.isoformat(), now)

    def test_no_overwrite(self):
        key = b"a" * 32
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "lote.json"
            with patch.object(inv, "check_private"):
                inv.save(path, [{"x": 1}], key)
                with self.assertRaises(FileExistsError):
                    inv.save(path, [], key)
            self.assertEqual(json.loads(path.read_text()), {"key_id": sha256(key).hexdigest(), "rows": [{"x": 1}]})

    def test_connection_failure_never_creates_batch(self):
        now = datetime.now(UTC)
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "lote.json"
            with (patch.object(inv, "check_private"), patch.object(inv, "fetch", side_effect=ConnectionError),
                  patch.dict(inv.os.environ, PROSPECTIVE_KEY="ab" * 32)):
                self.assertEqual(inv.main(["--authorized", "--start", (now-timedelta(hours=1)).isoformat(),
                                           "--end", now.isoformat(), "--output", str(target)]), 1)
            self.assertFalse(target.exists())
