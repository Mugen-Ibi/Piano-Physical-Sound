"""End-to-end score/render/roundtrip test using only the local CLI and Python stdlib."""
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave


def stereo_energy(stream):
    """Check the encoded PCM too. A duplicated mono channel passes the header test."""
    ll = rr = lr = 0
    # One stereo pair every 97 frames keeps even a full sonata inexpensive.
    # Align the chunk size with the stride so short final chunks are sampled.
    while pcm := stream.readframes(97 * 1024):
        for i in range(0, len(pcm), 97 * 6):
            left = int.from_bytes(pcm[i:i + 3], "little", signed=True)
            right = int.from_bytes(pcm[i + 3:i + 6], "little", signed=True)
            ll += left * left
            rr += right * right
            lr += left * right
    total = ll + rr
    if total == 0:
        return 0., 0., 0.
    return min(ll, rr) / total, .5 + lr / total, .5 - lr / total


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
                quiet_channel, mid, side = stereo_energy(data)
                # Loose bounds for this repertoire, independent of absolute gain.
                check(quiet_channel > .05, "missing or very weak output channel")
                check(mid > .1, "stereo render cancels in mono")
                check(side > .01, "stereo render collapsed to mono")
            before, after = events(path), events(midi)
            check(len(before) == len(after), "event count")
            check(all(x[1:] == y[1:] for x, y in zip(before, after)), "MIDI event mismatch")
            for pedal in score["pedals"]:
                points = [(t, b) for t, kind, a, b in before if kind == 2 and a == pedal["cc"]]
                check(len(points) == pedal["events"], "pedal message count")
                check(len(set(b for t, b in points)) == pedal["positions"], "pedal position count")
                check(not points or points[-1][1] == 0, "pedal left down")
                spans = [(end - start, value)
                         for (start, value), (end, _) in zip(points, points[1:])]
                down = sum(length for length, value in spans if value >= 64)
                partial = sum(length for length, value in spans if 0 < value < 127 and pedal["cc"] != 66)
                check(abs(pedal["engagedSeconds"] - down) < .0001, "pedal down time")
                check(abs(pedal["intermediateSeconds"] - partial) < .0001, "partial pedal time")
            if name == "moonlight-iii":
                check(score["notes"] == 6532 and score["warningCount"] == 0, "incomplete finale")
                # Exposition repeat, development, return, coda, cadenza, Adagio, Tempo I.
                beats = {s["beat"] for s in score["sections"]}
                check({256, 512, 660, 888, 1000, 1016, 1024} <= beats, "finale form")
                check(score["pedals"][0]["positions"] >= 80 and score["pedals"][2]["positions"] >= 40,
                      "lost continuous pedal motion")
                voices = {v["name"]: v for v in score["voices"]}
                for voice in ("cantus", "tenor"):
                    check(voices[voice]["meanVelocity"] > voices["figures"]["meanVelocity"] + 15,
                          "melody obscured by accompaniment")
            if name == "steps":
                check(score["warningCount"] == 0 and score["notes"] == 66, "treble study")
                check([v for _, kind, key, v in before if kind == 1 and key == 108] == [106],
                      "missing C8 climax")
            if name in {"platform", "spindle", "tide", "tram", "prism", "steps"}:
                check(score["pedals"][0]["positions"] >= 10, "missing continuous sustain")
                low, high = score["velocity"]
                check(high - low >= 45, "missing dynamic contrast")
                held, captured = set(), []
                for _, kind, a, b in before:
                    if kind == 1:
                        held.add(a)
                    elif kind == 0:
                        held.discard(a)
                    elif a == 66 and b >= 64:
                        captured.append(sorted(held))
                expected = {"platform": [[51], [39]], "tide": [[33], [33]],
                            "tram": [[41]], "spindle": [], "prism": [[49]], "steps": []}
                check(captured == expected[name], f"sostenuto targets {captured}")
                if name == "prism":
                    first = [e[2:] for e in before if e[1] == 1 and abs(e[0] - .024) < 1e-7]
                    check(first == [[65, 27], [68, 23], [73, 53]], "first chord voicing")
            error_ms = 1000 * max(abs(x[0] - y[0]) for x, y in zip(before, after))
            check(math.isfinite(error_ms) and error_ms < .5, "MIDI timing")
            print(json.dumps({"name": name, "notes": score["notes"], "events": len(after),
                              "seconds": score["seconds"], "max_event_error_ms": round(error_ms, 5),
                              "peak_dbfs": audio["peak_dbfs"], "rms_dbfs": audio["rms_dbfs"]}))


if __name__ == "__main__":
    main()
