"""Offline CLI regression tests. Run from the project root with the path to atelier.exe."""

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave


SCORE = """piano 1
title I. 水滴 "Echo"
meter 3/4
key D minor
section 1:1 A
section 2:1 B
tempo 0 120
tempo 2 80
voice LH 0.8
n 1:1 D3,F3,A3 1.5 60 LH
pedal 0.1 91
n 1:2 A4 2 70 RH 13 0.8
pedal 2.95 0
soft 3 73
n 2:1 D5 1 62 RH
end 5
"""
RATE = 48000
BUILD = Path(__file__).resolve().parents[1] / "build"


class CliTest(unittest.TestCase):
    def setUp(self):
        # Even deliberate out-of-bounds requests point inside the disposable fixture.
        temp = tempfile.TemporaryDirectory(prefix="atelier-", dir=BUILD)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "project"
        self.work.mkdir()
        self.song = "譜面 01.piano"
        (self.work / self.song).write_text(SCORE, encoding="utf-8")
        (self.root / "outside.piano").write_text(SCORE, encoding="utf-8")

    def cli(self, *args, reject=False):
        result = subprocess.run(
            [self.exe, *args],
            cwd=self.work,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=90,
            check=False,
        )
        # Accept a validation failure only, never a process crash or a usage error.
        self.assertEqual(result.returncode, int(reject), (args, result.stderr))
        if reject:
            self.assertIn(b"atelier:", result.stderr)
            self.assertFalse(result.stdout, args)
        return result.stdout.decode("utf-8")

    def events(self, name):
        return [json.loads(line) for line in self.cli("events", name).splitlines()]

    def levels(self, filename, frames):
        """Measure the exported 24-bit PCM independently of the engine's meter."""
        path = self.work / filename
        self.assertEqual(path.stat().st_size, 44 + frames * 6)
        with wave.open(str(path), "rb") as wav:
            self.assertEqual(wav.getparams()[:5], (2, 3, RATE, frames, "NONE"))
            pcm = wav.readframes(frames)
            self.assertEqual(len(pcm), frames * 6)
        peaks = [0, 0]
        power = 0
        for i in range(0, len(pcm), 3):
            sample = int.from_bytes(pcm[i:i + 3], "little", signed=True)
            channel = (i // 3) % 2
            peaks[channel] = max(peaks[channel], abs(sample))
            power += sample * sample
        self.assertGreater(min(peaks), 1000, "silent channel or only dither")
        self.assertLess(max(peaks), 8388607, "clipped output")
        return (20 * math.log10(max(peaks) / 8388607),
                10 * math.log10(power / (frames * 2 * 8388607**2)))

    def test_per_note_velocity(self):
        before = self.events(self.song)
        ids = [i for i, e in enumerate(before) if e[1] == 1]
        notes = [json.loads(s) for s in self.cli("notes", self.song).splitlines()]
        self.assertEqual(notes, [[n, before[i][0], *before[i][2:]] for n, i in enumerate(ids, 1)])
        self.cli("velocity", self.song, "edit.piano", "2=127", "5=1")
        expected = self.events(self.song)
        expected[ids[1]][3] = 127  # middle of a chord with a non-unity voice gain
        expected[ids[4]][3] = 1
        self.assertEqual(self.events("edit.piano"), expected)
        self.assertEqual(self.events(self.song), before)
        self.cli("velocity", "edit.piano", "edit.mid", "2=89")
        self.cli("velocity", "edit.mid", "repeat.mid", "4=108")
        expected[ids[1]][3] = 89
        expected[ids[3]][3] = 108
        self.assertEqual([e[1:] for e in self.events("repeat.mid")], [e[1:] for e in expected])
        for arg in ["2=0", "6=45", "0=22", "2=-1", "2=128", "2=1.5", "2=", "=12", "2=2=2",
                    "2", "2=42", "11474836480=3"]:
            self.cli("velocity", self.song, "bad.piano", "2=5", arg, reject=True)
            self.assertFalse((self.work / "bad.piano").exists())
        self.cli("velocity", self.song, "edit.piano", "1=60", reject=True)
        self.cli("velocity", "edit.mid", "bad.piano", "1=60", reject=True)
        self.cli("velocity", self.song, "../bad.mid", "1=60", reject=True)
        self.cli("velocity", self.song, "bad.wav", "1=60", reject=True)

    def test_chord_voicing_audio(self):
        # Every note starts and ends together. Verify the emphasized pitch
        # changes in the rendered sound as well as in the data.
        (self.work / "trio.piano").write_text(
            "tempo 0 60\nn 0 C4,E4,G4 .82 42,42,91\nn 1 C4,E4,G4 .82 42,91,42\n"
            "n 2 C4,E4,G4 .82 91,42,42\n", encoding="utf-8"
        )
        self.cli("render", "trio.piano", "trio.wav")
        with wave.open(str(self.work / "trio.wav")) as f:
            for second, leader in enumerate([67, 64, 60]):
                f.setpos(second * RATE + RATE // 20)
                raw = f.readframes(RATE // 5)
                signal = [int.from_bytes(raw[i:i+3], "little", signed=True) +
                          int.from_bytes(raw[i+3:i+6], "little", signed=True)
                          for i in range(0, len(raw), 6)]
                window = [v * (1 - math.cos(math.tau * i / len(signal))) for i, v in enumerate(signal)]
                levels = {}
                for midi in [60, 64, 67]:
                    w = math.tau * 440 * 2**((midi - 69) / 12) / RATE
                    re = sum(x * math.cos(w*i) for i, x in enumerate(window))
                    im = sum(x * math.sin(w*i) for i, x in enumerate(window))
                    levels[midi] = 10 * math.log10(re*re + im*im)
                lead = levels.pop(leader)
                self.assertGreater(lead - max(levels.values()), 6., (leader, lead, levels))

    def test_touch_width(self):
        (self.work / "units.piano").write_text(
            "tempo 0 60\nn 0 C4 .8 48\nn 1 C4 .8 88\n", encoding="utf-8"
        )
        levels = []
        for width in ("60", "100", "140"):
            dest = f"width{width}.wav"
            self.cli("render", "units.piano", dest, "--dynamics", width)
            summary = json.loads(self.cli("analyze", "units.piano", "--dynamics", width))
            self.assertEqual(summary["score"]["velocity"], [48, 88])
            with wave.open(str(self.work / dest)) as f:
                audio = f.readframes(f.getnframes())
                for start in (0, RATE):
                    part = audio[6*(start + 960):6*(start + 9600)]
                    energy = sum(int.from_bytes(part[i:i+3], "little", signed=True)**2
                                 for i in range(0, len(part), 3))
                    levels.append(10*math.log10(energy))
        self.assertTrue(levels[0] > levels[2] > levels[4])
        self.assertTrue(levels[1] < levels[3] < levels[5])
        self.cli("render", "units.piano", "default.wav")
        self.assertEqual((self.work / "default.wav").read_bytes(), (self.work / "width100.wav").read_bytes())
        self.cli("render", "units.piano", "plate.wav", "--plate", "100", "--room", "100", "--dynamics", "100")
        self.cli("render", "units.piano", "local.wav", "--dynamics", "100", "--plate", "0")
        self.assertEqual((self.work / "default.wav").read_bytes(), (self.work / "plate.wav").read_bytes())
        self.assertNotEqual((self.work / "default.wav").read_bytes(), (self.work / "local.wav").read_bytes())
        for amount in ("0", "200"):
            self.cli("render", "units.piano", f"room{amount}.wav", "--room", amount)
            self.assertNotEqual((self.work / "default.wav").read_bytes(),
                                (self.work / f"room{amount}.wav").read_bytes())
        self.assertNotEqual((self.work / "room0.wav").read_bytes(), (self.work / "room200.wav").read_bytes())
        for options in [("-1",), ("201",), ("0.5",), ("50", "--room", "150")]:
            self.cli("render", "units.piano", "bad.wav", "--room", *options, reject=True)
            self.assertFalse((self.work / "bad.wav").exists())
        for options in [("-1",), ("101",), ("2.5",), ("0", "--plate", "1")]:
            self.cli("render", "units.piano", "bad.wav", "--plate", *options, reject=True)
            self.assertFalse((self.work / "bad.wav").exists())
        for width in ("59", "141", "nan", "80.5"):
            self.cli("render", "units.piano", "bad.wav", "--dynamics", width, reject=True)
            self.assertFalse((self.work / "bad.wav").exists())

    def test_score_revision_and_midi(self):
        score = json.loads(self.cli("check", self.song))
        self.assertEqual(score["title"], 'I. 水滴 "Echo"')
        self.assertEqual((score["meter"], score["key"], score["notes"]), ("3/4", "D minor", 5))
        self.assertEqual(score["warningCount"], 0)
        self.assertEqual(score["seconds"], 3.25)
        events = self.events(self.song)
        self.assertEqual(events[0], [0, 1, 50, 48])
        self.assertIn([0.513, 1, 69, 70], events)
        self.assertIn([1.463, 0, 69, 0], events)  # Tempo boundary inside this note.
        self.assertEqual(events[-1], [3.25, 2, 67, 0])

        edited = "revision.piano"
        (self.work / edited).write_text(
            SCORE + "speed 0.8\nvary 2:1 * RH 0 -10 0.9\n", encoding="utf-8"
        )
        changed = self.events(edited)
        self.assertIn([0.638, 1, 69, 70], changed)
        self.assertIn([2.1875, 1, 74, 52], changed)
        self.assertIn([3.03125, 0, 74, 0], changed)
        self.assertEqual(changed[-1][0], 4.0625)

        midi = "演奏.mid"
        self.cli("midi", edited, midi)
        binary = (self.work / midi).read_bytes()
        self.assertEqual(binary[:14], b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x1e\x00")
        self.assertEqual(binary[14:18], b"MTrk")
        self.assertEqual(int.from_bytes(binary[18:22], "big"), len(binary) - 22)
        self.assertEqual(binary[-3:], b"\xff\x2f\x00")
        roundtrip = self.events(midi)
        self.assertEqual(len(changed), len(roundtrip))
        for source, exported in zip(changed, roundtrip):
            self.assertEqual(source[1:], exported[1:])
            self.assertAlmostEqual(source[0], exported[0], delta=0.0001)
        self.assertEqual(json.loads(self.cli("check", midi))["title"], score["title"])
        (self.work / "short.mid").write_bytes(binary[:-2])
        self.cli("check", "short.mid", reject=True)

    def test_audio_matches_report(self):
        report = json.loads(self.cli("analyze", self.song))
        self.assertEqual(report["score"], json.loads(self.cli("check", self.song)))
        audio = report["audio"]
        frames = 348000  # 3.25 s written + 4 s soundboard tail.
        self.assertEqual((audio["sample_rate"], audio["frames"]), (RATE, frames))
        self.assertEqual(len(audio["second_rms_dbfs"]), 8)
        self.assertEqual(len(audio["section_rms_dbfs"]), 2)
        self.assertEqual(report["score"]["sections"][1]["seconds"], 1.75)
        self.assertEqual(report["score"]["sections"][1]["voices"][0]["meanVelocity"], 62)
        self.assertTrue(all(math.isfinite(v) for v in audio["second_rms_dbfs"]))
        self.cli("render", self.song, "mix.wav")
        peak, rms = self.levels("mix.wav", frames)
        self.assertAlmostEqual(peak, audio["peak_dbfs"], delta=0.01)
        self.assertAlmostEqual(rms, audio["rms_dbfs"], delta=0.01)
        with wave.open(str(self.work / "mix.wav"), "rb") as wav:
            for seconds, measured in zip([1.75, 1.5], audio["section_rms_dbfs"]):
                buf = wav.readframes(int(RATE * seconds))
                actual = sum(int.from_bytes(buf[i:i+3], "little", signed=True)**2
                             for i in range(0, len(buf), 3))
                db = 10 * math.log10(actual / (RATE * seconds * 2 * 8388607**2))
                self.assertAlmostEqual(measured, db, delta=0.01)
        self.cli("tone", "69", "35", ".25", "quiet.wav")
        self.cli("tone", "69", "105", ".25", "loud.wav")
        self.assertGreater(self.levels("loud.wav", RATE // 4)[1],
                           self.levels("quiet.wav", RATE // 4)[1])

    def test_reject_invalid_input_and_edits(self):
        for bad in ("vary 1:1 * RH 80 0", "vary 2:1 * RH 0 -62",
                    "vary 1:1 1:1 LH 0 0", "vary 0 * wrongVoice 0 1",
                    "vary 0 * LH 0 1 0.9 -10", "speed NaN", "tempo 3 Inf",
                    "n 0 D3 1 44", "pedal 0 128", "include outside.piano"):
            with self.subTest(bad=bad):
                (self.work / "bad.piano").write_text(SCORE + bad + "\n", encoding="utf-8")
                self.cli("check", "bad.piano", reject=True)
                self.cli("render", "bad.piano", "bad.wav", reject=True)
                self.assertFalse((self.work / "bad.wav").exists())
        for key, velocity, duration in (("20", "85", "1"), ("109", "85", "1"), ("60", "0", "1"),
                                        ("60", "85.5", "1"), ("60", "85", "nan")):
            self.cli("tone", key, velocity, duration, "bad.wav", reject=True)
            self.assertFalse((self.work / "bad.wav").exists())

    def test_workspace_boundary_and_overwrite(self):
        self.cli("check", "../outside.piano", reject=True)
        self.cli("check", str(self.root / "outside.piano"), reject=True)
        self.cli("midi", self.song, "../escape.mid", reject=True)
        self.cli("render", self.song, str(self.root / "escape.wav"), reject=True)
        self.cli("tone", "60", "88", ".25", "../escape.wav", reject=True)
        self.assertFalse((self.root / "escape.mid").exists())
        self.assertFalse((self.root / "escape.wav").exists())
        self.cli("midi", self.song, "wrong.wav", reject=True)
        self.cli("render", self.song, "wrong.mid", reject=True)
        self.cli("render", self.song, "stream:data.wav", reject=True)
        for args in (("render", self.song, "keep.wav"), ("midi", self.song, "keep.mid"),
                     ("tone", "60", "88", ".25", "keep.wav")):
            destination = self.work / args[-1]
            destination.write_bytes(b"protected")
            self.cli(*args, reject=True)
            self.assertEqual(destination.read_bytes(), b"protected")
        self.assertEqual((self.work / self.song).read_text(encoding="utf-8"), SCORE)

    def test_link_boundary(self):
        target = self.root / "external"
        target.mkdir()
        (target / "input.piano").write_text(SCORE, encoding="utf-8")
        link = self.work / "linked"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            if os.name != "nt" or exc.winerror != 1314:
                raise
            # Windows without developer mode can still exercise the directory
            # reparse-point boundary through a local NTFS junction.
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
            print("Directory symlink privilege absent. Tested NTFS junction instead.")
        self.assertTrue((link / "input.piano").is_file())
        self.cli("check", "linked/input.piano", reject=True)
        self.cli("midi", self.song, "linked/escape.mid", reject=True)
        self.cli("render", self.song, "linked/escape.wav", reject=True)
        self.assertEqual(list(target.iterdir()), [target / "input.piano"])
        if link.is_symlink():
            (self.work / "linked.piano").symlink_to(target / "input.piano")
            self.cli("check", "linked.piano", reject=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python tests/integration.py build/Release/atelier.exe")
    CliTest.exe = Path(sys.argv.pop()).resolve(strict=True)
    BUILD.mkdir(exist_ok=True)
    unittest.main(verbosity=2)
