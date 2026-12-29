"""Run from repo root. Read uninterrupted renders only. Output JSON on stdout."""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path("research/tools").resolve()))
import moonlight_review as r

old = Path("dist/0.6.0/Atelier")
demo = Path("artifacts/demo07")
pairs = {
    "B0": (old / "examples/moonlight-iii.piano", old / "Recordings/moonlight-iii.wav"),
    "B1": (
        demo / "original/moonlight-iii.piano",
        Path("artifacts/architecture/p31/win-signal/moonlight-iii.wav"),
    ),
}
for key, name in zip("PDVM", ["pulse", "arc", "clarity", "motion"], strict=True):
    pairs[key] = demo / f"fromsrc/{name}.piano", demo / f"b2/moon/{name}.wav"
reference = r.Take(
    Path(sys.argv[1] if len(sys.argv) > 1 else "out/luna/from-tag-05/examples/moonlight-iii.piano")
)
anchors = {
    (n.pos, n.pitch)
    for n in reference.notes
    if r.beat(178) <= n.pos < r.beat(188) and n.pitch >= 76 and reference.velocity(n) >= 96
}
if len(anchors) != 26 or len(reference.notes) != 6532:
    raise ValueError("Expected the original 0.5.0 performance")


def voices(t, wav, start, stop):
    # Mixed audio near the melody fundamental, NOT isolated stem level.
    notes = [n for n in t.notes if start <= n.pos < stop]
    line = [n for n in notes if n.source in r.MELODY]
    rest = [n for n in notes if n.source not in r.MELODY]
    levels = []
    for n in line:
        a = t.time(n)
        x = r.read(wav, a + 0.006, a + 0.048)
        f, w = r.spectrum(x)
        hz = 440 * 2 ** ((n.pitch - 69) / 12)
        levels.append(r.level(x) + r.db(w[abs(f - hz) < 52].sum()))
    return {
        "roles": dict(Counter(n.source for n in line)),
        "rest": len(rest),
        "line_velocity": np.mean(list(map(t.velocity, line))),
        "rest_velocity": np.mean(list(map(t.velocity, rest))),
        "mix_f0_db": np.mean(levels),
    }


def measure(t, wav):
    if t.written != reference.written or roles(t) != baseline:
        raise ValueError(f"Changed notation or role assignments in {t.path}")
    result = r.analyze(t, wav, anchors)
    result.update(
        r.movement(wav, t),
        score_sha256=r.digest(t.path),
        score=t.path.as_posix(),
        wav=wav.as_posix(),
        arc_db=r.arc(t, wav),
    )
    result["voices"] = {}
    result["sections"] = {}
    for m, n in sorted(set(r.CLIPS + r.ARC + r.VOICE + [(2, 9), (2, 65)])):
        for offset in [0, 256] if 2 <= m and n <= 65 else [0]:
            label = f"{m}-{n - 1}" + ("R" if offset else "")
            p, q = r.beat(m) + offset, r.beat(n) + offset
            start, end = t.clock(p), t.clock(q)
            if (m, n) in r.VOICE:
                result["voices"][label] = voices(t, wav, p, q)
            a = max(0, start - 0.1)
            x = r.read(wav, a, end)
            i = round((start - a) * r.RATE)
            result["sections"][label] = {
                "start": start,
                "seconds": end - start,
                "rms_dbfs": r.level(x[i:]),
                "k_db": r.level(r.sosfilt(r.K, x, axis=0)[i:]),
            }
    sf = []
    for bar in r.CATCHES:
        a, b, c, d = (t.clock(bar * 4 + x) for x in (-1.25, -1, 0, 0.25))
        sf.append([r.level(r.read(wav, s, e)) for s, e in [(a, b), (b, c), (c, d)]])
    result["sf_before_fourth_after_dbfs"] = np.mean(sf, axis=0).tolist()
    cad = [n for n in t.notes if n.source == "cadenza"]
    if len(cad) != 30:
        raise ValueError("Expected 27 + 3 cadenza notes")
    times = sorted(map(t.time, cad)) + [min(t.time(n) for n in t.notes if n.pos == r.beat(189))]
    result["cadenza_ioi_ms"] = (np.diff(times) * 1000).tolist()
    result["cadenza_rms_dbfs"] = [r.level(r.read(wav, times[i], times[j])) for i, j in [(0, 27), (27, 30)]]
    result["tail_dbfs"] = [
        r.level(r.read(wav, t.bar(202) + a, t.bar(202) + b)) for a, b in [(0, 0.5), (0.5, 1), (1, 2), (2, 3.99)]
    ]
    return result


def roles(t):
    return Counter((n.pos, n.pitch, n.source) for n in t.notes)


baseline = roles(r.Take(pairs["B0"][0]))
report = {
    "anchor_sha256": r.digest(reference.path),
    "anchors": sorted((str(p), k) for p, k in anchors),
    "takes": {k: measure(r.Take(score), wav) for k, (score, wav) in pairs.items()},
}
for key, take in report.pop("takes").items():
    print(
        json.dumps(
            r.rounded(dict(version=key, **report, metrics=take)),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    )
