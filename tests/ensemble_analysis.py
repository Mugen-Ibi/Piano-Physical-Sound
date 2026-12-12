"""Check that changing candidate settings never changes the control condition."""
import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ensemble


class EnsembleTest(unittest.TestCase):
    def test_control_and_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "same.exe"
            exe.write_bytes(b"only used for the report hash")
            report = root / "out.json"
            (root / "1.csv").write_text("Instrument;Pitch;Start;End;Velocity\nPiano;60;0;1;75\n")
            t = np.arange(ensemble.RATE * ensemble.SECONDS) / ensemble.RATE
            tone = np.rint(8000 * np.sin(2*np.pi*261.6*t)).astype(np.int16)
            audio = np.column_stack((tone, tone // 2))
            wavfile.write(root / "1.wav", ensemble.RATE, audio)
            options = []

            def local_cli(cmd, *, cwd, **kwargs):
                if cmd[1] == "events":
                    return ensemble.subprocess.CompletedProcess(cmd, 0, "[0,1,60,75]\n[1,0,60,0]\n")
                self.assertEqual(cmd[1], "render")
                options.append(cmd[4:])
                wavfile.write(cwd / cmd[3], ensemble.RATE, audio)

            args = ["ensemble", str(exe), str(exe), "--ref", str(root), "--out", str(report),
                    "--plate", "0", "--room", "200", "--dynamics", "60"]
            with (patch.object(sys, "argv", args), patch.dict(ensemble.SPLITS, dev=(1,)),
                  patch.object(ensemble.subprocess, "run", side_effect=local_cli),
                  contextlib.redirect_stdout(io.StringIO())):
                ensemble.main()
            self.assertEqual(options, [[], ["--room", "200", "--plate", "0", "--dynamics", "60"]])
            result = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(result["candidate_plate_percent"], 0)
            self.assertEqual(result["candidate_room_percent"], 200)
            self.assertEqual(result["candidate_dynamics_percent"], 60)
            self.assertEqual(result["summary"]["spectral_db"]["candidate"], 0)

    def test_invalid_settings_precede_file_access(self):
        for option, value in (("plate", -1), ("plate", 101), ("dynamics", 59), ("dynamics", 141),
                              ("room", 201)):
            args = ["ensemble", "missing", "missing", "--out", "new.json", "--" + option, str(value)]
            with (self.subTest(option=option, value=value), patch.object(sys, "argv", args),
                  contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit)):
                ensemble.main()


if __name__ == "__main__":
    unittest.main()
