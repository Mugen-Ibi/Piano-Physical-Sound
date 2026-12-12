"""End-to-end score/render/roundtrip test using only the local CLI and Python stdlib."""
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave


def main():
    root = Path(__file__).resolve().parents[1]
    exe = Path(sys.argv[1]).resolve(strict=True)

    def run(*args):
        return subprocess.run([exe, *args], cwd=root, text=True, encoding="utf-8",
                              capture_output=True, timeout=150, check=True).stdout

    def events(path):
        return list(map(json.loads, run("events", path).splitlines()))

    def check(ok, message):
        if not ok:
            raise RuntimeError(f"{name}: {message}")

    work = root / "build"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work) as folder:
        paths = sorted((root / "examples").glob("*.piano"))
        if not paths:
            raise RuntimeError("examples missing")
        for path in paths:
            name = path.stem
            result = json.loads(run("analyze", path))
            score, audio = result["score"], result["audio"]
            check(score["notes"] > 0 and score["sections"], "empty piece")
            check(-60 < audio["rms_dbfs"] < -6 and audio["peak_dbfs"] < 0, "signal levels")
            check(audio["above_knee_frames"] == 0, "peak control invoked")
            midi = Path(folder) / (name + ".mid")
            wav = Path(folder) / (name + ".wav")
            run("render", path, wav)
            run("midi", path, midi)
            with wave.open(str(wav)) as data:
                check((data.getnchannels(), data.getframerate(), data.getsampwidth(),
                       data.getnframes()) == (2, 48000, 3, audio["frames"]), "WAV format or length")
            before, after = events(path), events(midi)
            check(len(before) == len(after), "event count")
            check(all(x[1:] == y[1:] for x, y in zip(before, after)), "MIDI event mismatch")
            error_ms = 1000 * max(abs(x[0] - y[0]) for x, y in zip(before, after))
            check(math.isfinite(error_ms) and error_ms < .5, "MIDI timing")
            print(json.dumps({"name": name, "notes": score["notes"], "events": len(after),
                              "seconds": score["seconds"], "max_event_error_ms": round(error_ms, 5),
                              "peak_dbfs": audio["peak_dbfs"], "rms_dbfs": audio["rms_dbfs"]}))


if __name__ == "__main__":
    main()
