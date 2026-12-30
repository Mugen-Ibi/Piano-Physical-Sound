"""End-to-end score/render/roundtrip test using only the local CLI and Python stdlib."""
from collections import defaultdict
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

from moonlight_audit import pitch, read_piano, tempo_map


def check_release(path, events, midi, check):
    # This study writes successive strikes of each key in order. Chord
    # members share a lift, but different keys may come up in any order.
    written, played = defaultdict(list), defaultdict(list)
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        fields = line.split()
        if fields and fields[0] == "n":
            lift = int(fields[-1].removeprefix("lift=")) if fields[-1].startswith("lift=") else 0
            check(0 <= lift <= 127, "invalid lift")
            for note in fields[2].split(","):
                written[pitch(note)].append(lift)
    offs = [(key, value) for _, kind, key, value in events if kind == 0]
    for key, value in offs:
        played[key].append(value)
    check(played == written and len({v for _, v in offs}) > 1, "written release velocities")

    # A zero-velocity Note On also decodes as an off. Check the actual 8n
    # messages in Atelier's single track with explicit channel statuses.
    track = iter(midi.read_bytes()[22:])

    def vlq(first):
        value = first & 127
        while first & 128:
            first = next(track)
            value = value * 128 + (first & 127)
        return value

    exported = []
    for delta in track:
        vlq(delta)
        status = next(track)
        if status == 0xff:
            next(track)  # meta type
            for _ in range(vlq(next(track))):
                next(track)
        else:
            check(status >> 4 in (8, 9, 11), "unexpected MIDI status")
            key, value = next(track), next(track)
            if status >> 4 == 8:
                exported.append((key, value))
    check(exported == offs, "MIDI Note Off velocities")


def check_finale(path, events, check):
    # Freeze only the pitch, nominal beat and duration of the audited edition.
    # Sorting allows any order of sounding the voices in a chord.
    notes = sorted((n.pos, n.pitch, n.length) for n in read_piano(path))
    written = "".join(f"{q} {k} {d}\n" for q, k, d in notes)
    check(hashlib.sha256(written.encode("ascii")).hexdigest() ==
          "37ba63ef5d0e2ab7280615d5ee718797a84ea3764e0b4862c9812965ccfcae69",
          "written finale changed (check against the independent MusicXML before updating)")

    at = tempo_map(path)
    keys = {}
    strokes = []
    for t, kind, key, value in events:
        if kind == 1:
            check(key not in keys, "restrike before key release")
            keys[key] = t
        elif kind == 0:
            strokes.append((keys.pop(key), key, t))
    check(len(strokes) == len(notes) and not keys, "incomplete key releases")
    # The left little finger holds G#3 across the barline while the right
    # thumb takes A4. Check the actual releases on both passes and the return.
    for bar in (9, 11, 73, 75, 174, 176):
        q = (bar - 1) * 4
        start = q + (.5 if bar in (9, 73, 174) else 0)
        release = at(start + .98 * (q + 8 - start)) - .006
        check(any(key == 56 and abs(t - (at(start) - .006)) < 1e-6 and abs(end - release) < 1e-6
                  for t, key, end in strokes), f"lost G#3 tie in bar {bar}")
    # Roll bars for mm.30/32, their repeat, and mm.126/128. The upper
    # neighbour of the trill must not cut off the held lower octave.
    for bar, key in [(30, 70), (32, 67), (94, 70), (96, 67), (189, 63), (191, 60)]:
        q = (bar-1)*4
        check(any(k == key and abs(t-at(q)) < .03 and end > at(q+.7)
                  for t, k, end in strokes), f"truncated lower note under trill in bar {bar}")
    trill = [k for t, k, _ in sorted(strokes) if at(1000)-.03 <= t < at(1004) and k >= 81]
    check(trill == [81, 83]*17+[81], "cadenza trill order or length")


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


@contextmanager
def recordings(work):
    # Retain exactly the files tested by CTest during a clean distribution build.
    # Never overwrite a prior run, even if it was interrupted.
    if os.getenv("ATELIER_KEEP_RECORDINGS") == "1":
        folder = work / "Recordings"
        folder.mkdir()
        yield folder
    else:
        with TemporaryDirectory(dir=work) as folder:
            yield Path(folder)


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
    with recordings(work) as folder:
        paths = sorted((root / "examples").glob("*.piano"))
        expected = {"moonlight-iii", "echo", "platform", "prism", "spindle", "steps", "tide", "touch", "tram",
                    "inside", "release"}
        if {p.stem for p in paths} != expected:
            raise RuntimeError(f"unexpected examples inventory: {paths}")
        for path in paths:
            name = path.stem
            result = json.loads(run("analyze", path))
            score, audio = result["score"], result["audio"]
            check(score["notes"] > 0 and score["sections"], "empty piece")
            check(-60 < audio["rms_dbfs"] < -6 and audio["peak_dbfs"] < 0, "signal levels")
            check(audio["above_knee_frames"] == 0, "peak control invoked")
            midi = folder / (name + ".mid")
            wav = folder / (name + ".wav")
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
            if name == "release":
                check(score["warningCount"] == 0, "release study")
                check_release(path, before, midi, check)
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
                check_finale(path, before, check)
                # Exposition repeat, development, return, coda, cadenza, Adagio, Tempo I.
                beats = {s["beat"] for s in score["sections"]}
                check({256, 512, 660, 888, 1000, 1016, 1024} <= beats, "finale form")
                check(score["pedals"][0]["positions"] >= 80 and score["pedals"][2]["positions"] >= 40,
                      "lost continuous pedal motion")
                voices = {v["name"]: v for v in score["voices"]}
                for voice in ("cantus", "tenor"):
                    check(voices[voice]["meanVelocity"] > voices["figures"]["meanVelocity"] + 15,
                          "melody obscured by accompaniment")
            if name == "inside":
                check(score["warningCount"] == 0 and score["notes"] == 22 and score["seconds"] == 24,
                      "mechanism study")
                active, touches, captured = {}, [], []
                controls = {64: 0, 66: 0, 67: 0}
                for t, kind, key, value in before:
                    if kind == 2:
                        controls[key] = value
                        if key == 66 and value >= 64:
                            captured.append(sorted(active))
                    elif kind == 1:
                        active[key] = t
                        if key == 60:
                            touches.append((value, controls[64], controls[67]))
                    else:
                        start = active.pop(key)
                        if key == 60 and t < 6:
                            check(abs(t - start - .32) < 1.e-6, "different C4 gates")
                check(touches == [(90, 0, 0), (90, 64, 0), (90, 127, 0), (90, 0, 0), (90, 0, 127)],
                      "C4 pedal controls")
                check(captured == [[48, 52, 55]] and not active, "hold the lower triad only")
                check([k for t, kind, k, v in before if kind == 1 and 16 <= t < 20] == [24, 36, 96],
                      "one, two and three strings")
            if name == "steps":
                check(score["warningCount"] == 0 and score["notes"] == 66, "treble study")
                check([v for _, kind, key, v in before if kind == 1 and key == 108] == [106],
                      "missing C8 climax")
            if name == "echo":
                check(score["warningCount"] == 0 and score["notes"] == 236, "echo study")
                check([v for _, kind, key, v in before if kind == 1 and key == 71][:2] ==
                      [71, 31], "missing soft restrike")
                check(score["pedals"][2]["positions"] >= 70, "una corda shading")
            if name in {"platform", "spindle", "tide", "tram", "prism", "steps", "echo"}:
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
                            "tram": [[41]], "spindle": [], "prism": [[49]], "steps": [],
                            "echo": [[40], [40]]}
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
