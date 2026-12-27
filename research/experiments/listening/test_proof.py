import tempfile
import unittest
from pathlib import Path

import numpy as np

from . import booth, proof, stimuli


class ProofTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        tone = np.repeat(np.sin(np.arange(stimuli.N))[:, None], 2, axis=1)
        rows = [
            ({"kind": kind, "key": "A"}, "Which?", "AB", [tone, tone[::-1]])
            for kind in ("screen", "primary", "control")
        ]
        manifest, checks = stimuli.pack(self.root, "u1", rows)
        q = self.root / "qualify.json"
        booth.write(q, {"u1": checks})
        seal = self.root / "sealed.json"
        booth.write(seal, {"checks": proof.p.digest(q), "sessions": {"u1": manifest}, "scripts": {}})
        self.expected = proof.p.digest(seal)

    def record(self, replies):
        for i, c in enumerate(replies, 1):
            booth.present(self.root, "u1", i)
            booth.present(self.root, "u1", i, (c, 3, "test"))
        proof.freeze(self.root, {"u1": len(replies) == 3}, self.expected)
        return proof.score(self.root)[0]["u1"]

    def test_negative(self):
        self.assertFalse(self.record("B")["valid"])

    def test_control_fail(self):
        self.assertFalse(self.record("AAB")["valid"])

    def test_seal(self):
        result = self.record("ABA")
        self.assertTrue(result["valid"])
        self.assertFalse(result["observations"][1]["correct"])
        with (self.root / "public/u1/receipts/002-a.json").open("ab") as f:
            f.write(b" ")
        with self.assertRaises(ValueError):
            proof.score(self.root)
