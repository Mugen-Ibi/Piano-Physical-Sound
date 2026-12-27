"""The R38j offline diagnostic must preserve timeouts and separate signal failures."""

import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from research.experiments.coupled import timeout as trial


class TimeoutTest(unittest.TestCase):
    def invoke(self, outcome):
        folder = Path("known")
        with patch.object(trial.subprocess, "run", side_effect=[outcome]) as run:
            data = trial.call(folder)
        run.assert_called_once_with(
            [folder / trial.EXE, "analyze", folder / trial.SCORE],
            cwd=folder,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=150,
            check=True,
        )
        return data

    def test_censored(self):
        r = self.invoke(subprocess.TimeoutExpired([], 150, output=b"unfinished"))
        self.assertEqual((r["status"], r["stdout"]["bytes"]), ("timeout", 10))
        self.assertIsNone(r["code"])
        self.assertNotIn("checks", r)

    def test_failure(self):
        self.assertEqual(self.invoke(subprocess.CalledProcessError(1, [], stderr="log"))["status"], "failed")

    def test_completed(self):
        for limited in (0, 1):
            output = json.dumps(
                {
                    "score": {"notes": 7, "sections": [1]},
                    "audio": {"rms_dbfs": -15, "peak_dbfs": -3, "frames": 1344, "above_knee_frames": limited},
                }
            )
            r = self.invoke(subprocess.CompletedProcess([], 0, stdout=output, stderr=""))
            self.assertEqual((r["status"], r["checks"]), ("finished", not limited))


if __name__ == "__main__":
    unittest.main()
