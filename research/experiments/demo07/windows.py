"""DEMO07. Matched 100 ms windows of the continuously rendered original pieces."""

import csv
import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import soundfile as sf

from research.framework.provenance import ROOT as root

if len(sys.argv) != 2 or not __debug__:
    raise SystemExit("Run unoptimized from repository root with a new output directory")
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=False)
demo = root / "artifacts/demo07"
arch = root / "artifacts/architecture/p31"
exe = arch / "win/Release/atelier.exe"
cases = {"B1": (demo / "original", arch / "win-signal"), "B2": (demo / "editions/examples", demo / "b2/works")}
# Anchor A to reference B. Optional companion pitch (same WAV window as A).
probes = {
    "echo": """1:1.5:B4 1:2:B4 E2
1:2:B4 1:2.5:G3 E2
13:1:E3 13:1.5:B5
13:1.5:B5 13:2:E3 E3
13:2:E3 13:2.5:B3
21:1.5:B4 21:2:B4 E2
21:2:B4 21:2.5:G#3 E2""",
    "platform": """1:1:Eb3 1:4:Bb3
1:2.5:F5 1:4:Bb3 Eb3
1:4:Eb5 1:5:G3 Eb3
11:3:Eb6 11:4:C3 F5
13:1:G2 13:4:G3
13:2.5:F5 13:4:G3 G2
13:4:Eb5 14:1:Ab2 G2""",
    "prism": """1:1:Db5 1:1.5:Ab2 Ab4
1:2.5:F5 1:3:F3 Db5
5:1:Db4 5:1.5:Ab2 Ab4
5:2.5:F4 5:3:Db3 Ab4
9:1:Db3 9:1.5:Db5
9:1.5:Db5 9:2:Ab4 Db3
9:2.5:F3 9:3:Ab3 Ab3
15:1:Db5 16:1:Db2 Ab4
16:1:Db5 end Ab4""",
    "spindle": """1:1:A4 1:1.25:C5 A3
1:1.25:C5 1:1.5:B4 A3
3:1.25:C4 3:1.5:B3 A4
11:1:C5 11:1.25:B4 A2
11:2.25:A3 11:2.5:G3 F4
17:1.25:C5 17:1.5:B4 A2
19:1.25:C4 19:1.5:B3 A4""",
    "steps": """1:2:E7 1:2.5:F4
4:1:A6 4:1.5:E7 A2
4:1.5:E7 4:2:C8 A2
4:2:C8 4:2.5:G3 A2
4:2.5:Bb7 4:3:A7 C8
8:2.5:E7 8:3:D7
8:3:D7 end""",
    "tide": """1:1:D2 1:1:A4
1:1:A4 1:1.5:A2 D2
1:2.5:F3 1:3:E3 F4
14:2:G5 14:3:F5 G1
15:1:F5 16:1:A1 G1
17:1:D2 17:1:A4
17:1:A4 17:1.5:A2 D2
17:2.5:F3 17:3:E3 F4
17:3:E3 17:3.5:A2 E4
24:1:D4 end D2""",
    "tram": """1:2:Eb5 1:2.6667:F5
1:2.6667:F5 1:3:C3
13:1:Eb5 13:2.6667:F5 F2
15:1:F5 15:2.6667:C5 F2
17:1:Bb2 17:2:D3
17:2:D3 17:3:F3
17:3:F3 17:4:Ab3
24:1:Eb5 24:2.6667:C5 F2
24:3:F2 24:3:F5
24:3:F5 end F2""",
}


def key(p):
    return (int(p[-1]) + 1) * 12 + "C D EF G A B".index(p[0]) + p.count("#") - p.count("b")


def notes(path):
    # Chronological occurrences of each pitch independently, checked by velocity.
    ev = list(map(json.loads, subprocess.check_output([exe, "events", path]).splitlines()))
    on, off, score = defaultdict(list), defaultdict(list), defaultdict(list)
    for t, k, p, v in ev:
        if k == 1:
            on[p].append((t, v))
        if k == 0:
            off[p].append(t)
    for line in path.read_text("utf-8-sig").splitlines():
        if not line.startswith("n "):
            continue
        _, pos, ps, _, vs, *_ = line.split()
        for p, v in zip(ps.split(","), vs.split(","), strict=True):
            score[key(p)].append((tuple(map(float, pos.split(":"))), pos + ":" + p, int(v)))
    assert score.keys() == on.keys() == off.keys()
    res = {}
    for k, group in score.items():
        for (_, label, v), (t, w), u in zip(sorted(group), on[k], off[k], strict=True):
            hairpin = path.stem == "spindle" and label.startswith("23:") and -6 <= w - v <= 2
            assert (v == w or hairpin) and t < u and label not in res, (path, label, v, w)
            res[label] = (t, u)
    return res, max(t for t, k, p, v in ev if k == 0)


sr = 48000
nfft = 16384
freq = np.fft.rfftfreq(nfft, 1 / sr)


def db(power):
    return 10 * np.log10(max(power, 1e-24))


def measure(audio, start, p, q):
    i = round(start * sr)
    x = audio[i : i + 4800]
    assert i >= 0 and len(x) == 4800
    w = np.hanning(len(x))
    power = np.mean(abs(np.fft.rfft(x * w[:, None], nfft, axis=0)) ** 2, axis=1) * 2 / (nfft * (w @ w))

    def band(note, h=1):
        f = h * 440 * 2 ** ((key(note) - 69) / 12)
        return power[abs(freq - f) <= max(12, f * ({1: 0.035, 2: 0.05, 3: 0.09}[h]))].sum()

    return [
        db(np.mean(x * x)),
        db(band(p)),
        db(band(p, 2) + band(p, 3)) - db(band(p)),
        db(power[(freq >= 30) & (freq < 180)].sum()),
        db(band(q)) if q else None,
    ]


rows = []
hashes = []
for work, seq in probes.items():
    for version, (scores, wavs) in cases.items():
        score, wav = scores / (work + ".piano"), wavs / (work + ".wav")
        index, end = notes(score)
        before = wav.stat()
        audio, rate = sf.read(wav)
        assert rate == sr and audio.shape[1] == 2 and before.st_size == 44 + 6 * len(audio)
        for f in [score, wav]:
            hashes.append(hashlib.sha256(f.read_bytes()).hexdigest() + "  " + f.relative_to(root).as_posix())
        assert before.st_mtime_ns == wav.stat().st_mtime_ns
        for pair in seq.splitlines():
            a, b, *other = pair.split()
            p = a.split(":")[-1]
            q = other[0] if other else ""
            t, u = index[a]
            s = end if b == "end" else index[b][0]
            assert s > t
            attack = measure(audio, t + 0.015, p, q)
            late = measure(audio, s + 0.3 if b == "end" else s - 0.115, p, q) if s - t >= 0.23 else None
            row = [work, version, a, b, q, round(t, 6), round((u - t) * 1000, 2), round((s - t) * 1000, 2)]
            row.extend(round(x, 3) if x is not None else "" for x in attack)
            row.extend(round(late[i], 3) if late and late[i] is not None else "" for i in (0, 1, 3, 4))
            fixed = measure(audio, t + 0.200, p, q) if s - t >= 0.3 else None
            row.extend(round(fixed[i], 3) if fixed else "" for i in (0, 1))
            rows.append(row)
for row in rows:
    pair = [r for r in rows if r[0] == row[0] and r[2:4] == row[2:4]]
    assert len(pair) == 2
    if any(r[-1] == "" for r in pair):
        row[-2:] = ["", ""]
with (out / "windows.csv").open("x", newline="", encoding="utf8") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        [
            "work",
            "version",
            "A",
            "B",
            "companion",
            "sec_A",
            "key_ms_A",
            "AB_ms",
            "rms_dBFS",
            "fundamental_dBFS",
            "H23_over_H1_dB",
            "low_dBFS",
            "companion_dBFS",
            "late_rms",
            "late_fundamental",
            "late_low",
            "late_companion",
            "rms_200ms",
            "fundamental_200ms",
        ]
    )
    writer.writerows(rows)
(out / "inputs.sha256").write_text("\n".join(hashes) + "\n", "utf8", newline="\n")
print(len(rows))
