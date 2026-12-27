"""Pulse reading of the pinned Durand transcription. Run from the repo root."""

import argparse
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
import moonlight as score  # noqa: E402

old_pulse, old_shape, old_pedal = score.pulse, score.shape, score.pedal
arc = score.between
peaks = {8, 18, 71, 110, 163}

# Additional quarter-note speed, interpolated across barlines. Carry the
# smaller arrivals and save breadth for the end of each long breath.
drive = [
    (1, 2),
    (3, 7),
    (6, 5),
    (7.6, 8),
    (8.8, -2),
    (10, 6),
    (12, 8),
    (13.5, 7),
    (14.25, 0),
    (15, 2),
    (18, 6),
    (19, 8),
    (21, 0),
    (23, 3),
    (25, 1),
    (28, 7),
    (29, 2),
    (31, 5),
    (32.8, -2),
    (33.5, 0),
    (35, 6),
    (37.25, -2),
    (40, 7),
    (42.8, 3),
    (44, 7),
    (48, 5),
    (49, 2),
    (49.9, 6),
    (51, 2),
    (52, 7),
    (53, 3),
    (55, 7),
    (57, -1),
    (60, 3),
    (64, 7),
    (65, 5),
    (66, -3),
    (69, 6),
    (71, 8),
    (72, 0),
    (74, 3),
    (76, -2),
    (79, 5),
    (80, -1),
    (83, 6),
    (86, 8),
    (88, -1),
    (90, 4),
    (93, 7),
    (95, 1),
    (98, 6),
    (100, 3),
    (101, 0),
    (102.8, -4),
    (103.2, 5),
    (106, 9),
    (109, 6),
    (110.8, 1),
    (113, 8),
    (115.4, 6),
    (116, 0),
    (117, -2),
    (121, 3),
    (124, 7),
    (125, 3),
    (127, 6),
    (129, -4),
    (130, 4),
    (133, 2),
    (135, 7),
    (138, 3),
    (141, 7),
    (144, 1),
    (145, 5),
    (146, 1),
    (147, 7),
    (151, 6),
    (152, 0),
    (156, 4),
    (159, 8),
    (160, 2),
    (162, 7),
    (164, 3),
    (165.3, 0),
    (166, 4),
    (167.4, -2),
    (168, 0),
    (171, 4),
    (172, 0),
    (176, 7),
    (178, 2),
    (181, 7),
    (183, 5),
    (184, -2),
    (185, 6),
    (186, 3),
    (187, 6),
    (188, 0),
    (191, 0),
    (193, 5),
    (196, 8),
    (198, 5),
    (199, 7),
    (200, 0),
]


def pulse(m, again):
    p = old_pulse(m, again)
    if 188 <= m <= 190:
        return p
    if m == 200:
        return 143, 131, 121, 105
    if m == 201:
        return 108, 112, 121, 126
    carry = m in score.ROCKETS and m not in peaks
    result = []
    for i, bpm in enumerate(p):
        x = m + i / 4
        step = arc(x, *drive)
        if again:
            step += arc(x, (2, 1), (9, -2), (21, 0), (32, 2), (43, -1), (56, 1), (65, -2))
        if carry:
            step += (1, -1, 2, 6)[i]
        elif m in peaks:
            step += (2, 1, 0, -4)[i]
        result.append(round(bpm + step))
    return result


def shape(n, chord, again):
    old_shape(n, chord, again)
    m, q, r = n.m, n.q, n.role
    f, left = score.gesture(m), n.hand == "L"
    if r == "ornament":
        return
    v = t = g = 0  # velocity, ms, fraction of written duration
    if f <= 8 or 15 <= f <= 20 or 65 <= m <= 71 or 160 <= m <= 163:
        rush = m in score.ROCKETS
        if rush and q >= 3:
            if q == 3:
                v = 4 if r == "bass" else -4 if r == "inner" else 1
                t = 1 if left else 4 if m in peaks else 0
                g = 0.06 if m in peaks else -0.02
            else:
                v, t, g = (-2 if m in peaks else -5), (-3 if again else -6), -0.035
        elif r == "ascent":
            # Hear a single thrown gesture, including the thumb crossing.
            x = q + (4 if rush else 0)
            v = arc(x, (0, -3), (2, -1), (3.7, 2), (4.5, -2), (6.25, 3), (7, -2))
            t = arc(x, (0, 3), (2.5, -4), (4, -2), (5.7, -6), (7, 4))
            g = arc(x, (0, 0.01), (3, -0.06), (4.5, 0), (6.75, -0.10))
        elif left and r in ("bass", "pulse") and "fp" not in n.mark:
            if r == "bass":
                v, t, g = ((4, -3, 0.08), (-2, 0, -0.04), (2, -2, 0.04), (0, -4, -0.03))[int(q)]
                if rush and not q:
                    v -= 5
            else:
                v, t, g = (-1 if q < 2 else 2), (2 if q < 2 else -4), -0.025
    elif 9 <= f <= 13:
        x = q + 4 * ((f - 9) % 2)
        if r == "counter":
            v = arc(x, (0, 0), (2, 4), (4, 2), (5.4, 5), (7.5, 0))
            t = arc(x, (0, 0), (3, -4), (5.5, 1), (7.5, -4))
            g = -0.07 if ")" in n.mark else 0.025
        elif r == "pulse":
            v, g = -3, -0.05
    elif r == "figures" and 76 <= m <= 87:
        v = arc(q, (0, 1), (1.5, -2), (2.6, 2), (4, -1))
        t = arc(q, (0, 3), (1, 0), (2.75, -4), (4, 0))
    elif r == "tenor" and m in (84, 86, 87):
        v, t, g = ((4, -4, -0.04), (-3, 2, 0), (1, 0, 0), (-2, -3, -0.04))[int(2 * q) % 4]
    elif r == "bass" and (21 <= f <= 32 or 57 <= f <= 62 or 172 <= m <= 177):
        v, t, g = ((2, -2, 0.04), (-2, 2, -0.03), (1, -2, 0.02), (-1, -3, -0.04))[int(q)]
        if m >= 191:
            v -= 2
    elif f in (43, 44, 45, 46, 49, 50, 51, 52):
        rising = f % 2
        if r == "inner":
            v, g = (-5 if f >= 49 else -2), -0.055
        elif r == "bass":
            v, t, g = (3, -4, 0.045) if not q else (-3, 0, -0.055)
            if rising and q >= 3:
                v, t, g = (2, -4, 0.025)
        elif r == "cantus":
            v = arc(q, (0, 1), (1.5, 2), (3, 5 if f in (51, 52) else 3), (4, 0))
            t = arc(q, (0, 2), (1, 4), (3, -4), (4, 0)) if rising else -2
            g = 0.04 if q < 3 else -0.02
    elif r == "tremolo":
        x = q + (4 if m in (90, 96, 98, 100) else 0)
        v = arc(x, (0, 0), (1.2, -2), (3.6, 2), (5, -1), (8, -3))
        g = v * 0.023
    elif 178 <= m <= 185:
        if r == "foundation" and n.key == min(chord):
            v, t = (2, 4, 1, 4)[(m - 178) // 2], -3
        elif r == "ascent":
            x = q + 4 * (m % 2)
            v = arc(x, (0, 0), (2, -3), (4, -1), (6, 2), (7.8, 0))
            t = arc(x, (0, 2), (3.5, -4), (5, 0), (7, -5), (8, 3))
    elif 197 <= m <= 199 and r in ("counter", "ascent"):
        x = 4 * (m - 197) + q
        v = arc(x, (0, -2), (3, 2), (5, -2), (8, -1), (11.75, 4 if left else 2))
        t = arc(x, (0, 0), (3, -4), (4, 2), (7, -5), (10, -4), (12, 5))
    elif m >= 200:
        v = 2 if r == "bass" else -3 if r == "inner" else 0
        t, g = (5, 0.04) if m == 201 else (-2, -0.06)
    n.vel, n.delay, n.gate = round(n.vel + v), round(n.delay + t, 1), n.gate + g
    assert 0 < n.vel <= 127 and n.gate > 0


def pedal(m, again):
    p = old_pedal(m, again)
    if m in score.ROCKETS:
        return p[:3] + [
            (110, 59 if again else 63),
            (116, 83 if m in peaks else 71),
            (121, 30),
            (126 if m in peaks else 124, 0),
        ]
    if score.gesture(m) in (49, 50, 51, 52):
        return [(x, max(0, y - (10 if x < 60 else 6))) for x, y in p]
    if m == 200:
        return [(0, 0), (5, 63), (11, 56), (23, 0), (64, 0), (69, 102), (78, 88), (91, 0)]
    if m == 201:
        return [(0, 0), (6, 106), (21, 102), (33, 85), (42, 58), (55, 0)]
    return p


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kern", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with patch.multiple(score, pulse=pulse, shape=shape, pedal=pedal):
        performance = score.serialize(*score.build(args.kern))
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(performance)
