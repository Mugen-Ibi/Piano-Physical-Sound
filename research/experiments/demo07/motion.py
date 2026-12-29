"""Moving the forearm between supports, Op. 27/2 III. Run as a module."""

import argparse
from collections import defaultdict
from dataclasses import dataclass, replace
from math import pi, sin
from pathlib import Path
from statistics import mean

from research.tools import moonlight as score

# Foreground energy at the printed dynamics and the intervening destinations.
# Fractions are fractions of the printed bar, including the extended cadenza.
WEIGHT = (
    (1, 52),
    (5, 58),
    (8.8, 72),
    (9, 89),
    (12, 84),
    (14, 94),
    (15, 53),
    (18, 62),
    (20.6, 76),
    (21, 55),
    (25, 62),
    (28.9, 83),
    (32, 74),
    (33, 93),
    (33.56, 54),
    (35, 63),
    (35.9, 76),
    (36, 56),
    (37, 79),
    (37.56, 52),
    (39, 64),
    (41, 87),
    (42.6, 89),
    (43, 54),
    (46, 65),
    (49, 55),
    (50, 84),
    (50.85, 84),
    (51, 55),
    (52, 90),
    (52.86, 89),
    (53, 55),
    (55, 64),
    (56, 78),
    (57, 52),
    (60, 66),
    (63, 58),
    (65, 89),
    (65.06, 51),
    (66, 91),
    (66.06, 51),
    (71.8, 74),
    (72, 55),
    (76, 59),
    (79.8, 78),
    (80.06, 57),
    (83, 67),
    (87.9, 85),
    (88.06, 51),
    (89, 56),
    (90, 68),
    (91, 49),
    (92, 58),
    (94.8, 78),
    (95, 53),
    (96, 66),
    (97, 50),
    (98, 61),
    (99, 46),
    (100, 56),
    (101, 44),
    (102, 34),
    (103.06, 49),
    (110.8, 76),
    (111, 92),
    (116, 89),
    (117, 52),
    (121, 64),
    (125, 86),
    (128, 78),
    (129, 94),
    (129.56, 52),
    (131, 59),
    (131.9, 76),
    (132, 55),
    (133, 81),
    (133.56, 51),
    (134, 60),
    (136, 89),
    (137.7, 94),
    (138, 53),
    (141, 68),
    (144, 52),
    (145, 87),
    (145.85, 85),
    (146, 56),
    (147, 93),
    (147.85, 89),
    (148, 52),
    (150, 65),
    (151, 80),
    (152, 52),
    (155, 66),
    (158, 61),
    (160, 87),
    (160.06, 54),
    (163.8, 80),
    (164, 95),
    (165.7, 83),
    (166, 98),
    (167.7, 88),
    (168, 53),
    (171, 67),
    (172, 56),
    (176, 68),
    (178, 86),
    (180, 90),
    (182, 92),
    (184, 99),
    (186, 85),
    (187, 88),
    (188, 99),
    (188.24, 75),
    (188.8, 50),
    (189, 45),
    (190, 37),
    (191, 51),
    (195, 62),
    (197, 89),
    (198, 96),
    (200, 91),
    (200.5, 99),
    (201, 104),
)


def span(m):
    return 16 if m == 188 else 4


def energy(m, q):
    return score.between(m + q / span(m), *WEIGHT)


@dataclass
class Stroke:
    notes: list
    position: float
    arrival: float = 0
    departure: float = 0
    summit: float = 0
    new_voice: bool = False


def movement(notes):
    """Estimate hand centres over a moving half-beat, ignoring grace flicks."""
    hands = defaultdict(lambda: defaultdict(list))
    for n in notes:
        if n.mark != "grace":
            hands[n.hand][n.beat].append(n)
    index = {}
    for hand in hands.values():
        line = [Stroke(group, mean(n.key for n in group)) for _, group in sorted(hand.items())]
        centres = []
        for i, stroke in enumerate(line):
            beat = stroke.notes[0].beat
            neighbours = line[max(0, i - 4) : i + 5]
            positions = [s.position for s in neighbours if abs(s.notes[0].beat - beat) <= 0.49]
            centres.append(0.36 * stroke.position + 0.64 * mean(positions))
        last_voice = None
        for i, stroke in enumerate(line):
            if i:
                distance = min(1, abs(centres[i] - centres[i - 1]) / 11)
                stroke.arrival = line[i - 1].departure = distance
            phrase = line[max(0, i - 7) : i + 8]
            pitch = stroke.position
            stroke.summit = max(-1, min(1, (pitch - mean(s.position for s in phrase)) / 7))
            voice = next((n.role for n in stroke.notes if n.role in ("cantus", "tenor", "counter")), None)
            stroke.new_voice = bool(voice and voice != last_voice)
            last_voice = voice
            for n in stroke.notes:
                index[n.hand, n.beat] = stroke
    return index


def timing(m, q, group, motion, again):
    # A transfer costs time. A held melody gives the arm a place to rest.
    travel = max((motion[n.hand, n.beat].arrival for n in group), default=0)
    stay = max((min(1, n.dur / 2) for n in group if n.role in ("cantus", "tenor")), default=0)
    run = sum(n.dur <= 1 / 3 and n.role != "ornament" for n in group)
    bpm = 153 + min(5, run) * 1.8 - 9 * travel - 8 * stay + (4 if again else 0)
    bpm += 4 * sin(pi * q / 4) + 0.13 * (energy(m, q) - 60)
    if any("sf" in n.mark or "ff" in n.mark for n in group):
        bpm -= 8
    if m in (14, 116, 165, 167):
        bpm -= (0, 12, 36, 65)[q]
    if m == 102:
        bpm -= 8 * q
    if m == 188:
        return (84, 94, 99, 79, 183, 214, 232, 240, 245, 241, 226, 221, 188, 139, 101, 70)[q]
    if m in (189, 190):
        return 84 - 4 * q - 7 * (m - 189)
    if m >= 199:
        bpm -= score.between((m - 199) * 4 + q, (0, 0), (4, 21), (6, 43), (9, 57))
    return round(bpm)


LEVEL = {
    "inner": -15,
    "figures": -12,
    "tremolo": -17,
    "pulse": -17,
    "foundation": -4,
    "ascent": -5,
    "bass": -4,
    "counter": -3,
    "roll": -9,
    "cadenza": -2,
    "cantus": 2,
    "tenor": 4,
}


def strike(n, stroke, again, clock):
    bass = n.role in ("bass", "foundation")
    song = n.role in ("cantus", "tenor")
    quick = n.dur <= 1 / 3
    support = n.q % 1 == 0
    keys = sorted(a.key for a in stroke.notes)
    spread = (n.key - keys[0]) / 12
    landing = stroke.arrival
    debt = stroke.departure
    value = energy(n.m, n.q)
    if "sf" in n.mark or "z" in n.mark:
        value = 90 + 0.15 * (value - 50)
    elif "ff" in n.mark:
        value = 97 + 0.12 * (value - 60)
    elif "fp" in n.mark or (n.m == 103 and not n.q):
        value = 87
    value += LEVEL[n.role] + (4 if support else -1) + 4 * landing
    value += stroke.summit * (6 if song else -3 if bass else 2)
    if song:
        value += 4 * stroke.new_voice + 2 * min(n.dur, 2)
    if again:
        value += 5 if bass or n.role == "counter" else -3
    if n.role == "ascent":
        value += max(-6, min(9, (n.key - 58) * 0.36))
    if n.role == "roll":
        value += 5 * stroke.summit
    n.vel = max(22, min(112, round(value)))
    # Keep a moving bass near the grid even when a long note takes time.
    n.delay = (
        -4 + landing * 3
        if bass
        else 1 + 7 * landing + 4 * spread + (8 * min(1, n.dur) if song else 0) - (4 * debt if quick else 0)
    )
    if song and stroke.new_voice:
        n.delay += 3
    if not n.beat:
        n.delay = 0
    n.delay = round(n.delay, 1)
    duration = clock.at(n.beat + n.dur) - clock.at(n.beat)
    if score.detached(n):
        hold = 0.42 + 0.09 * song + 0.04 * support - 0.085 * debt
    elif quick:
        hold = 0.99 + 0.06 * song - 0.07 * (n.role == "figures") - 0.18 * debt
    elif n.dur >= 1:
        hold = 0.99 - 0.06 * debt - 0.045 * (n.role == "inner")
    else:
        hold = 0.64 + 0.24 * song + 0.15 * (n.role == "counter") - 0.15 * debt
    if ")" in n.mark and "(" not in n.mark:
        hold -= 0.07
    n.gate = (clock.inverse(clock.at(n.beat) + duration * hold) - n.beat) / n.dur


def decorations(bar, clock):
    graces = defaultdict(list)
    trill = []
    for n in bar:
        if n.mark == "grace":
            graces[n.beat].append(n)
        if n.mark == "trill":
            trill.append(n)
    for beat, group in graces.items():
        main = [n for n in bar if n.beat == beat and n.hand == "R" and n.mark != "grace"]
        turn = len(group) == 3
        interval = round((clock.at(beat + 1) - clock.at(beat)) * (0.134 if turn else 0.156))
        for j, n in enumerate(group):
            n.delay = interval * j - (12 if turn else interval * 2)
            n.vel = max(24, max(a.vel for a in main) - 20 + 4 * j)
            n.gate = 0.88
        if turn:
            main[-1].delay = 3 * interval - 12
        elif len(group) == 1:
            min(main, key=lambda a: a.key).delay = -interval
    if trill:
        start = clock.at(trill[0].beat)
        end = clock.at(trill[-1].beat + trill[-1].dur)
        count = len(trill)
        widths = [1 - 0.25 * sin(pi * j / (count - 1)) + 0.045 * (-1) ** j for j in range(count)]
        elapsed = 0
        for j, n in enumerate(trill):
            width = widths[j] * (end - start) / sum(widths)
            n.delay = round(start + elapsed - clock.at(n.beat), 1)
            n.vel = round(energy(n.m, n.q) + 7 * sin(pi * j / count) - 5 * (j % 2) - 7 * j / count)
            n.gate = (clock.inverse(clock.at(n.beat) + 0.94 * width) - n.beat) / n.dur
            elapsed += width


def pedals(bar, start, m, again):
    free = 0
    for q in range(span(m)):
        group = [n for n in bar if n.q == q and n.role != "ornament"]
        if not group or q < free:
            continue
        longest = max(n.dur for n in group)
        depth = round(34 + min(30, 14 * longest) + 3 * len(group))
        if any("sf" in n.mark or "ff" in n.mark for n in group):
            depth = 96
        if any(n.role == "ascent" for n in bar) and depth < 90:
            continue
        length = min(span(m) - q, longest if longest >= 2 else 1)
        # Long bass notes underneath fast passagework stay in the fingers.
        if any(q < a.q < q + length and a.dur <= 1 / 3 for a in bar):
            length = 1
        if m in (189, 190):
            depth = 84
        if m == 201:
            length = 2
        free = q + length
        yield from score.sweeps(
            "pedal",
            [(0, 0), (0.18, depth), (0.58 * length, depth), (0.86 * length, round(depth * 0.65)), (length, 0)],
            start + q,
        )
    soft = max(0, round((65 - energy(m, 0)) * 1.65 + 6 * again))
    if soft:
        yield from score.sweeps("soft", [(0, 0), (0.5, soft), (3, soft), (3.8, 0)], start)


def build(source):
    original = score.read_score(source)
    bars, all_notes, tempi = [], [], []
    start = 0
    for index, m in enumerate(score.ORDER):
        again = 65 <= index < 128
        bar = score.ornaments(m, [replace(n) for n in original[m]], again)
        for n in bar:
            n.beat = start + n.q
            if n.role != "ornament":
                chord = [a.key for a in bar if a.q == n.q and a.hand == n.hand and a.role != "ornament"]
                # Only the published voice annotation survives this temporary copy.
                label = replace(n)
                score.shape(label, chord, again)
                n.role = label.role
            n.delay, n.vel, n.gate = 0, 0, 1
        bars.append((start, m, again, bar))
        all_notes.extend(bar)
        start += span(m)
    moves = movement(all_notes)
    rows = []
    for start, m, again, bar in bars:
        header = [f"\n# m.{m}" + ("  反復" if again else "")]
        if m in score.SECTIONS:
            name = ("反復　" if again else "") + score.SECTIONS[m]
            header.append(f"section {score.position(start)} {name}  m.{m}")
        for q in range(span(m)):
            group = [n for n in bar if int(n.q) == q and n.mark != "grace"]
            bpm = timing(m, q, group, moves, again)
            if not tempi or bpm != tempi[-1]:
                header.append(f"tempo {score.position(start + q)} {bpm}")
            tempi.append(bpm)
        header.extend(pedals(bar, start, m, again))
        rows.append((header, bar))
    clock = score.Clock(tempi)
    for start, m, again, bar in bars:
        for n in bar:
            if n.role != "ornament":
                strike(n, moves[n.hand, n.beat], again, clock)
        decorations(bar, clock)
    score.fingers(all_notes, clock)
    assert len(tempi) == 1068 and len(all_notes) == 6532
    return score.serialize(rows, clock)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kern", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = build(args.kern)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(result)
