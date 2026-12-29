"""A long crescendo in three attempts. Run from the checkout or a subdirectory."""

import sys
from collections import Counter
from pathlib import Path

root = next(
    p
    for p in (*Path(__file__).resolve().parents, Path.cwd(), *Path.cwd().parents)
    if (p / "research/tools/moonlight.py").is_file()
)
sys.path.insert(0, str(root / "research/tools"))
import moonlight as score

# Printed bar, pulse change in percent, weight in velocity units.
# Shape the whole phrase across the local accent and articulation patterns.
FIRST = [
    (1, -5, -7),
    (4, 1, -5),
    (7.8, 4, 1),
    (9, 2, 0),
    (12.8, 4, 1),
    (14, -7, -1),
    (15, -3, -6),
    (19.5, 4, 1),
    (21, -4, -5),
    (24, -1, -2),
    (28, 3, 0),
    (31, 1, -2),
    (33, -5, 2),
    (33.5, 1, -7),
    (35, 3, -3),
    (37, -3, 1),
    (37.5, 0, -8),
    (41, 3, 1),
    (43, 1, -3),
    (45, 4, -6),
    (48, 1, -2),
    (50.8, 1, -1),
    (51, -4, -6),
    (52.7, 4, 2),
    (56, 2, -2),
    (57, -4, -6),
    (60, 0, -4),
    (64.5, 5, 1),
    (65, 4, 1),
]
SECOND = [
    (2, 4, 0),
    (4.6, 5, 1),
    (8, 1, -2),
    (11, 4, -1),
    (14, 3, 2),
    (15, 2, -3),
    (19, 6, 0),
    (21, -7, -7),
    (24, -3, -4),
    (26, 0, -3),
    (30, 5, 1),
    (33, -2, 1),
    (34, 2, -5),
    (37, 0, 2),
    (38, 4, -4),
    (41, 5, 1),
    (43, 4, -5),
    (47, 2, -3),
    (50, 0, -1),
    (52, 2, 1),
    (55, 5, 2),
    (57, -2, -3),
    (60, 1, 0),
    (63, 4, 2),
    (64.8, -2, 3),
]
REST = [
    (66, -6, 0),
    (68, 1, -5),
    (70.5, 5, 2),
    (71.8, -4, 3),
    (72, -6, -6),
    (75, 0, -4),
    (76, -3, -3),
    (79, 3, 0),
    (80, -5, 1),
    (81, -1, -5),
    (84, 3, 1),
    (87, 5, 4),
    (88, -3, 1),
    (91, 1, -4),
    (94, 2, 2),
    (95, -2, -6),
    (98, 1, -1),
    (100, -3, -4),
    (102, -10, -7),
    (103, -1, -4),
    (106, 4, -1),
    (110, 3, 2),
    (114, 5, 2),
    (116, -8, 1),
    (117, -6, -3),
    (120, -4, 0),
    (123, 1, -1),
    (127, 4, 1),
    (129, -7, 4),
    (129.5, 2, -7),
    (132, 0, -4),
    (133, -4, 1),
    (134, 2, -4),
    (136, 3, 1),
    (138, 0, -3),
    (141, 4, -2),
    (144, -1, -3),
    (147, 4, 2),
    (150, 5, 2),
    (152, -5, -5),
    (155, 0, -2),
    (159, 5, 1),
    (161, 3, 1),
    (163, 2, 3),
    (165, 0, 1),
    (166, 3, 2),
    (167.8, -10, 1),
    (168, -6, -6),
    (171, 0, -3),
    (172, -5, -4),
    (175, 0, 0),
    (177, 4, 1),
    (178, 3, -3),
    (180, -2, -1),
    (182, 4, 0),
    (183.8, -4, 1),
    (184.6, 2, 5),
    (185.5, 5, 5),
    (186, 4, -2),
    (187.8, -7, 3),
    (188, -4, 1),
    (189, -2, 1),
    (190, -10, -4),
    (191, -5, -6),
    (193, 0, -4),
    (196, 4, 0),
    (198.7, 5, 3),
    (200, -4, 2),
    (201, -12, 2),
]


def curve(points, column, x):
    return score.between(x, *((p[0], p[column]) for p in points))


def touch(n, repeat, weight):
    m, q, r = n.m, n.q, n.role
    f = score.gesture(m)
    lead = r in ("cantus", "tenor")
    gain, hold, shift = weight, 1.0, 0.0
    if f <= 8 or 15 <= f <= 20 or 65 <= m <= 71 or 160 <= m <= 163:
        if m in score.ROCKETS and q >= 3:
            # First pass: the second chord breaks away. Later it presses onward.
            answer = repeat or m >= 66
            gain += (-4 if not answer else 2) if q > 3 else (1 if lead else -1)
            hold = (0.83 if not answer else 1.1) if q > 3 else 1.04
            shift = (4 if lead else -2) if q == 3 else (-3 if not answer else 1)
        elif r == "ascent":
            hold = 0.90 if repeat else 1.035
            gain += (q - 1.5) * 1.3
            shift = (1.5 - q) * 1.4
        elif r == "pulse":
            hold = 0.86 if m < 66 else 0.96
        elif m == 103 and not q:
            gain = 6
        elif r == "bass" and repeat:
            gain += 3
            hold = 1.08
    elif 9 <= f <= 14 or 33 <= f <= 42 or m == 135:
        if r == "counter":
            gain += 3 if repeat or m > 100 else 1
            hold = 1.06
        if r == "inner":
            hold = 0.89
            gain -= 2
        if m in (33, 37, 129, 133) and not q:
            shift = 6 if lead else -3 if r == "bass" else 0
    elif 43 <= f <= 56:
        if r == "inner":
            gain -= 5 if 49 <= f <= 52 else 2
            hold = 0.79 if repeat else 0.87
        if lead:
            gain += 4 if 49 <= f <= 52 else 2
            hold = 1.09 if r == "tenor" else 1.045
            shift = -3 if r == "tenor" or repeat else 2
    elif 88 <= m <= 102:
        if r == "tremolo":
            hold = 0.91
            gain -= 2
        elif r == "inner" and 95 <= m <= 100:
            gain += 3
            hold = 1.05
        elif lead and m >= 101:
            shift = 7
    elif 164 <= m <= 167:
        hold = 1.03 if m % 2 else 0.98
        shift = 3 * q if m % 2 else -q
    elif 178 <= m <= 187 or 197 <= m <= 199:
        if r in ("counter", "foundation"):
            gain += 3
            shift = -3
        elif r == "ascent":
            hold = 1.045 if 184 <= m <= 185 else 0.96
            if n.key >= 76:
                gain -= 3 if m < 184 else 2
    elif m == 188:
        if r == "cadenza":
            gain = score.between(q, (4, -4), (9, 3), (12, -1), (15, -6))
            hold = 0.93 if q < 11 else 1.06
    elif m in (189, 190):
        shift = (5 if m == 189 else -4) if r == "inner" else 0
        hold = 0.94 if m == 189 else 0.88
    elif m >= 200:
        hold = 1.23 if m == 201 else 0.87
        shift = -5 if m == 201 and n.hand == "R" else 0
        gain += 2 if r == "bass" else -2 if n.key > 76 else 0
    elif lead:
        # Let the tenor anticipate the treble, then reverse at the octave return.
        gain += 4 if r == "tenor" else 2
        hold = 1.04 if not score.detached(n) else 0.96
        if abs(n.delay) < 25:
            shift = -4 if r == "tenor" else 5 if repeat or m in (117, 172, 191) else 2
    elif r == "figures":
        hold = 0.92 if repeat or m >= 117 else 0.97
        gain -= 1 if m < 76 or m >= 117 else 0
    elif repeat and r == "bass":
        gain += 3
    n.vel = max(20, min(113, round(n.vel + gain)))
    n.gate *= hold
    n.delay = round(n.delay + shift, 1) if n.beat else 0


def damper(m, repeat):
    if m == 201:
        return [(0, 0), (6, 111), (36, 105), (62, 93), (83, 72), (96, 46), (107, 0)]
    if m == 190:
        return [(2, 0), (14, 89), (52, 81), (84, 67), (106, 43), (115, 0)]
    factor = (
        0.91
        if repeat
        else 0.92
        if 43 <= score.gesture(m) <= 56
        else 0.87
        if 88 <= m <= 102
        else 1.06
        if 168 <= m <= 175
        else 0.93
        if 178 <= m <= 183
        else 1.04
        if 184 <= m <= 185
        else 1.0
    )
    return [(x, round(y * factor)) for x, y in score.pedal(m, repeat)]


def play(source):
    rows, _ = score.build(source)
    tempi, notes = [], []
    for i, (header, bar) in enumerate(rows):
        m, repeat = score.ORDER[i], 65 <= i < 128
        plan = SECOND if repeat else FIRST if m <= 65 else REST
        start = len(tempi)
        header[:] = [s for s in header if not s.startswith(("tempo ", "sweep "))]
        for q, bpm in enumerate(score.pulse(m, repeat)):
            rate = curve(plan, 1, m + q / (16 if m == 188 else 4))
            value = round(bpm * (1 + rate / 100))
            if not tempi or value != tempi[-1]:
                header.append(f"tempo {score.position(len(tempi))} {value}")
            tempi.append(value)
        header.extend(score.sweeps("pedal", [(x / 32, y) for x, y in damper(m, repeat)], start))
        if m in score.SOFT:
            points = (score.SOFT_REPEAT if repeat else score.SOFT)[m]
            scale = 1.23 if repeat or m in (100, 168, 188) else 0.78 if m == 117 else 1.0
            header.extend(score.sweeps("soft", [(x, round(y * scale)) for x, y in points], start))
        for n in bar:
            touch(n, repeat, curve(plan, 2, m + n.q / (16 if m == 188 else 4)))
        notes.extend(bar)
    clock = score.Clock(tempi)
    score.free_trill(notes, clock)
    score.fingers(notes, clock)
    return score.serialize(rows, clock)


def identity(data):
    return Counter(
        (*s[1:4], s[5]) for line in data.splitlines() if line.startswith("n ") for s in [line.split()]
    )


if __name__ == "__main__":
    result = play(Path(sys.argv[1]))
    original = (root / "examples/moonlight-iii.piano").read_text(encoding="utf8")
    assert identity(result) == identity(original) and sum(identity(result).values()) == 6532
    with Path(sys.argv[2]).open("x", encoding="utf8", newline="\n") as out:
        out.write(result)
