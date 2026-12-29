"""Check that changing candidate settings never changes the control condition."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import ensemble


class EnsembleTest(unittest.TestCase):
    def test_same_pitch_order_and_end_time(self):
        from research.framework.native import Event
        with TemporaryDirectory() as tmp:
            source = Path(tmp)/"commands.csv"
            source.write_text("Instrument;Pitch;Start;End;Velocity\n"
                              "Piano;60;0;1.01;70\nPiano;60;1;12.028;80\nPiano;55;1;2;45\n")
            _, _, clipped, notes = ensemble.prepare(source)
            duration, playback = ensemble.timeline(notes)
            self.assertEqual(clipped, 1)
            self.assertAlmostEqual(duration, 12.028)
            self.assertEqual(playback[:4], [Event.on(0, 60, 70), Event.off(48000, 60),
                                            Event.on(48000, 55, 45), Event.on(48000, 60, 80)])
            with self.assertRaises(ValueError):
                ensemble.timeline([(0, .2, 50, 60), (.1, .3, 50, 80)])

    @unittest.skipUnless(os.getenv("ATELIER_CLI") and os.getenv("ATELIER_LIBRARY"), "Requires native build")
    def test_cli_equivalent_study(self):
        from research.framework.render import Batch
        from research.verify import compare
        cli = Path(os.environ["ATELIER_CLI"]).resolve(strict=True)
        lib = Path(os.environ["ATELIER_LIBRARY"]).resolve(strict=True)
        # Original synthetic input. No external reference recordings in CI.
        parent = Path(__file__).resolve().parents[2]/"artifacts"
        parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=parent) as tmp, patch.dict(ensemble.SPLITS, dev=(9,)):
            root = Path(tmp)
            with patch.object(ensemble, "SECONDS", 1):
                (root/"9.csv").write_text("Instrument;Pitch;Start;End;Velocity\n"
                                          "Piano;60;0;.38;88\nPiano;60;.37;1.021;56\n"
                                          "Piano;67;.37;.733;60\n")
                t = np.arange(ensemble.RATE)/ensemble.RATE
                x = np.rint(4096*np.sin(2*np.pi*260*t)).astype(np.int16)
                wavfile.write(root/"9.wav", ensemble.RATE, np.column_stack((x, x//2)))
                ensemble.run(cli, "dev", root/"cli", 1, root=root)
                ensemble.run(lib, "dev", root/"memory", 1, memory=Batch(lib), root=root)
            self.assertEqual([p.name for p in (root/"memory").iterdir()], ["ensemble.json"])
            result = compare(root/"cli"/"ensemble.json", root/"memory"/"ensemble.json")
            self.assertEqual(result["outputs"], 1)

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
