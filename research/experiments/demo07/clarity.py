"""Op. 27/2 III, V. Carry the line through changes of register and hand."""

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = next(p for p in (Path.cwd(), *Path(__file__).resolve().parents) if (p / "research/tools/moonlight.py").is_file())
sys.path.insert(0, str(ROOT / "research/tools"))
import moonlight as score

# Deviations in quarters/minute. A long breath over several local accelerations.
# In the repeat let the bass pull the chords ahead, then broaden into C# major.
BREATH = [
    (1, -4),
    (4, 2),
    (7, 5),
    (9, -2),
    (12, 4),
    (14, -4),
    (17, 4),
    (20, 0),
    (21, -6),
    (24, -2),
    (28, 4),
    (32, 0),
    (33, -4),
    (39, 4),
    (43, 1),
    (48, 5),
    (49, -1),
    (52, 3),
    (55, 5),
    (57, -5),
    (61, -1),
    (65, 4),
    (66, -6),
    (70, 3),
    (72, -3),
    (75, 1),
    (76, -7),
    (79, -2),
    (80, -5),
    (83, 2),
    (87, 4),
    (89, 0),
    (94, 3),
    (98, -2),
    (102, -6),
    (103, 1),
    (109, 5),
    (111, 0),
    (115, 3),
    (117, -4),
    (123, 3),
    (128, 1),
    (129, -6),
    (134, 4),
    (138, -2),
    (143, 4),
    (147, 1),
    (150, 4),
    (152, -3),
    (159, 4),
    (160, 0),
    (163, 5),
    (164, 0),
    (167, 0),
    (168, -6),
    (171, 0),
    (172, -4),
    (176, 4),
    (178, -4),
    (181, 3),
    (184, -3),
    (186, 4),
    (188, 0),
    (189, 0),
    (190, -3),
    (191, -5),
    (195, 1),
    (199, 5),
    (200, -4),
    (201, -2),
]
ANSWER = [(2, 2), (8, 0), (14, 2), (21, -1), (27, 5), (34, 0), (43, -3), (50, 4), (57, -1), (62, 3), (65, -5)]


def foot(m, again):
    """Clear the damper pedal under moving inner parts. Keep the long rolls."""
    f = score.gesture(m)
    if m in score.ROCKETS:
        # First wedge resonates, second is an answer articulated by fingers.
        peak = 102 if m in (8, 18, 71, 110, 163) else 91
        return [
            (3, 0),
            (3.125, peak),
            (3.25, peak),
            (3.5, 38 if again else 53),
            (3.625, 62 if again else 70),
            (3.875, 0),
        ]
    if 76 <= m <= 83 or 168 <= m <= 171:
        # The left hand holds the melody. Remove the treble halo before beat 4.
        depth = 62 if m in (76, 80, 168) else 54
        return [(0, 0), (0.1875, 43), (0.8125, 0), (1.0625, 0), (1.25, depth), (1.9375, depth - 9), (2.375, 0)]
    if f in (47, 48, 53, 54, 55, 56) or 92 <= m <= 99:
        return []
    if 43 <= f <= 52:
        # Short catch at the change of harmony, no wash over the repeated chord.
        start = 0.5 if f in (44, 46, 50, 52) else 0
        depth = 66 if f >= 49 else 56
        return [
            (start, 0),
            (start + 0.1875, depth),
            (start + 0.875, 0),
            (2, 0),
            (2.1875, depth - 7),
            (2.875, 0),
        ]
    trim = (
        10
        if 21 <= f <= 32 or 72 <= m <= 75 or 172 <= m <= 177
        else 7
        if 57 <= f <= 64 or 178 <= m <= 185 or 197 <= m <= 199
        else 0
    )
    return [(x / 32, max(0, y - trim)) for x, y in score.pedal(m, again)]


def inflect(n, again, leads):
    m, q, r = n.m, n.q, n.role
    f = score.gesture(m)
    if m in (188, 189, 190):
        return
    v = 0
    if r == "inner":
        v = -4 if 43 <= f <= 56 or n.key > 68 else -2
        if n.dur <= 0.5:
            n.gate *= 0.89
    elif r == "ascent" and m < 164:
        # Sing the upper edge of each group; voice the lower edge on the return.
        v = ((-1, 2, 0, -2) if again else (2, -3, -2, 0))[int(q * 4) % 4]
        if q % 1:
            n.gate *= 0.91
    elif r == "pulse":
        n.gate *= 0.94
        v = -2
    elif r in ("counter", "foundation"):
        v = 3 if f <= 13 or m >= 197 else 1
    elif r == "tremolo":
        v = -2 if n.key < 40 else -1
        n.gate *= 0.92
    elif r == "figures":
        # An answering phrase grows into the space after a melodic attack.
        age = min((q - t for t in leads if t <= q), default=2)
        v = score.between(age, (0, -4), (0.5, -3), (1.25, 2), (2, 0))
        if n.hand == "R":
            v -= 2
            n.gate *= 0.91
        if again and q > 1:
            v += 2
    elif r == "bass":
        if 43 <= f <= 62:
            v = 4 if again or m >= 138 else 2
        elif f <= 8 or 15 <= f <= 20:
            v = 3 if again else 1
    elif r in ("cantus", "tenor"):
        if 76 <= m <= 87 or 168 <= m <= 171:
            # Let the lower voice speak first and the treble slip behind it.
            v = 4 if n.dur >= 0.75 else 2
            if abs(n.delay) < 30:
                n.delay -= 13 if q == 1 else 9
        elif 21 <= f <= 28 or 72 <= m <= 75 or 172 <= m <= 177:
            v = 3 if n.dur >= 0.75 else 1
        elif 43 <= f <= 56:
            v = 4 if r == "tenor" else -2 if again else 1
        elif 95 <= m <= 100:
            v = 2 if q == 2 else 0
        if not score.detached(n) and n.dur >= 0.5 and abs(n.delay) < 40:
            if "(" in n.mark and ")" not in n.mark:
                n.gate = max(n.gate, 1.035)
            elif ")" in n.mark:
                n.gate *= 0.94
    if r == "ascent" and 178 <= m <= 185:
        v = -3 if n.key >= 76 else 2 if q % 1 == 0 else -1
    if r == "ascent" and m >= 197:
        v = -2 if q % 1 else 0
    n.vel += round(v)
    assert 0 < n.vel <= 127


def signature(data):
    rows = (line.split() for line in data.splitlines() if line.startswith("n "))
    return Counter((pos, pitch, length, role) for _, pos, pitch, length, _, role, _, _ in rows)


def check_hands(notes, clock):
    """The app checks spans for RH/LH labels. Here the labels are musical roles."""
    held, last = [], {}
    for n in sorted(notes, key=lambda a: clock.at(a.beat) + a.delay):
        on = clock.at(n.beat) + n.delay
        off = clock.at(n.beat + n.dur * round(n.gate, 6)) + n.delay
        assert off - on > 40 and on - last.get(n.key, -1000) > 20, n
        last[n.key] = off
        held = [(a, t) for a, t in held if t > on]
        held.append((n, off))
        keys = [a.key for a, _ in held if a.hand == n.hand]
        assert len(keys) <= 5 and max(keys) - min(keys) <= (12 if n.hand == "L" else 14), n


def perform(source):
    rows, old = score.build(source)
    tempi, notes = [], []
    for index, (lines, bar) in enumerate(rows):
        m, again, start = score.ORDER[index], 65 <= index < 128, len(tempi)
        soft = [s for s in lines if s.startswith("sweep soft")]
        lines[:] = [s for s in lines if not s.startswith(("tempo ", "sweep "))]
        for i in range(16 if m == 188 else 4):
            dv = 0 if m == 188 else score.between(m + i / 4, *(ANSWER if again else BREATH))
            bpm = old.tempi[start + i] + round(dv)
            if not tempi or bpm != tempi[-1]:
                lines.append(f"tempo {score.position(start + i)} {bpm}")
            tempi.append(bpm)
        lines.extend(score.sweeps("pedal", foot(m, again), start))
        lines.extend(soft)
        leads = {n.q for n in bar if n.role in ("tenor", "cantus")}
        for n in bar:
            inflect(n, again, leads)
        notes.extend(bar)
    clock = score.Clock(tempi)
    score.fingers(notes, clock)
    check_hands(notes, clock)
    data = score.serialize(rows, clock)
    reference = (ROOT / "examples/moonlight-iii.piano").read_text(encoding="utf-8")
    assert len(notes) == 6532 and len(tempi) == 1068 and signature(data) == signature(reference)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kern", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = perform(args.kern)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(result)
