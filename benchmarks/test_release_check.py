"""Exercise the evidence checker without release builds or recordings."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import release_check as checks
from release_check import eq


class Check(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def test_both_ctest_formats(self):
        for platform, count, comma in (("win", 24, ""), ("linux", 20, ", 0 tests failed")):

            def passed(n, comma=comma):
                return f"100% tests passed{comma} out of {n}\n"

            (self.root / (platform + ".log")).write_text(passed(count))
            (self.root / (platform + "-sdk2.log")).write_text(passed(3) + passed(1))
        self.assertEqual(len(checks.suite(self.root)), 4)
        path = self.root / "win.log"
        path.write_text(path.read_text() + "95% tests passed, 1 tests failed out of 24\n")
        with self.assertRaises(ValueError):
            checks.suite(self.root)

    def test_retains_score_discrepancy(self):
        old, new = self.root / "a", self.root / "b"
        old.mkdir()
        new.mkdir()
        name = "demo.piano"
        (old / name).write_bytes(b"one\ntwo\n")
        (new / name).write_bytes(b"one\r\ntwo\r\n")

        def data(x):
            return {"examples": [{"score": name, "input": eq.digest(x / name), "wav": "wave", "midi": "midi"}]}

        def compare():
            with patch.object(checks.eq, "read", return_value=data(new)), patch.object(checks, "capture"):
                return checks.compare_extra(self.root, old, "unused", new, data(old))

        self.assertEqual(compare()["changed_inputs"][name]["crlf"], [0, 2])
        (new / name).write_bytes(b"one\ntwo \n")
        with self.assertRaises(ValueError):
            compare()

    def test_reject_edited_demo_data(self):
        current = {"score": "k.piano", "wav": "bad", "input": "x"}
        expected = dict(current, wav="good")
        with (
            patch.object(checks.eq, "read", return_value={"examples": [current]}),
            self.assertRaisesRegex(ValueError, "demo output"),
        ):
            checks.compare_extra(self.root, self.root, "extra", self.root, {"examples": [expected]})


if __name__ == "__main__":
    unittest.main()
