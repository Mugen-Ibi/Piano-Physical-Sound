import random
import tempfile
import unittest
from pathlib import Path

import numpy as np

from . import booth, stimuli


class BoothTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        rows = list(stimuli.screens(random.Random(5)))
        self.assertEqual(len(rows), 6)
        self.checks = [d[0]["key"] for d in rows]
        self.assertEqual(self.checks.count("S"), 1)
        s = rows[self.checks.index("S")][-1]
        self.assertTrue(np.array_equal(s[0], s[1]))
        _, q, choice, parts = rows[0]
        self.trials, checks = stimuli.pack(self.root, "m1", rows + [({"kind": "primary"}, q, choice, parts)])
        booth.write(self.root / "qualify.json", {"m1": checks})

    def call(self, i, answer=None):
        return booth.present(self.root, "m1", i, (answer, 2, "heard") if answer else None)

    def test_order_and_freeze(self):
        with self.assertRaises(FileNotFoundError):
            self.call(2)
        for i, k in enumerate(self.checks, 1):
            self.assertEqual(set(self.call(i)), {"n", "question", "wav"})
            with self.assertRaises(FileExistsError):
                self.call(i)
            self.assertTrue(self.call(i, k)["continue"])
            with self.assertRaises(FileExistsError):
                self.call(i, k)
        self.call(7)
        self.assertFalse(self.call(7, "A")["continue"])

    def test_no_scoring_feedback(self):
        for i, k in enumerate(self.checks, 1):
            self.call(i)
            r = self.call(i, k if i > 1 else ("A" if k != "A" else "B"))
            self.assertEqual(r, {"saved": i, "continue": i < 6})
        with self.assertRaises(ValueError):
            self.call(7)

    def test_invalid(self):
        self.call(1)
        self.assertFalse(self.call(1, "INVALID")["continue"])
        with self.assertRaises(ValueError):
            self.call(2)
