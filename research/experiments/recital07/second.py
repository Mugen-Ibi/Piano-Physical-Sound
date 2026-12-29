"""Second recital candidate. Keep all 6,532 attack times from the first.

The previous reading of the 1915 Durand score is generated first. This script
works only on voicing, releases and damper motion. No audio is an input.
"""
import argparse
from pathlib import Path

from research.experiments.recital07 import play
from research.tools import moonlight as score

curve = score.between


def singer(n, again):
    """Give the top voice room at its entrance and its last sixteenth.

    At 117 the first quarter belongs entirely to the bass. At 172, allow
    the previous tenor to reach the right-hand octave before stepping back.
    """
    m, q, r = n.m, n.q, n.role
    if m == 20:
        if q >= 3 and r == "ascent":
            n.vel -= (2, 3, 4, 7 if not again else 4)[round(4 * (q - 3))]
            if q == 3.75:
                n.gate = .78
        return
    if m == 171:
        if r == "tenor" and q == 3.75:
            n.gate, n.vel = .92, 55
        return
    start = m in (21, 72, 117, 172)
    bare = m == 117 and q < 1
    if r == "bass":
        if bare or (m == 72 and q == 0):
            return
        # The moving bass note on the new harmony has a reason to sing.
        # Don't renew that stress under the held upper note on beat three.
        cut = (6 if start else 2, 3, 10, 5)[int(q)]
        n.vel -= cut if m < 72 else round(.65 * cut)
        n.gate *= .78 if q == 2 else .9
    elif r == "figures":
        if bare:
            return
        shade = curve(q, (0, 6), (.85, 3), (1.45, 1), (2.1, 5), (2.65, 1), (3.84, 6))
        n.vel -= round(shade * (1 if m < 72 else .55))
        n.gate *= .96 if q < 1.8 else .88
    elif r == "cantus":
        if start and not q:
            if m == 21:
                n.vel += 5 if again else 8
                n.gate = .59 if again else .55
        elif q == 1:
            if start:
                n.vel += 2 if m == 21 else 1
                n.gate = 1
            else:
                n.vel += 3
        elif q == 2.5:
            n.vel -= 2
        elif q == 3:
            if start:
                n.vel += 4
            n.gate = .97
        elif q == 3.75:
            n.vel += 5 if start else 4
            n.gate = .91
    elif r == "ornament":
        # Contain the turn inside the colour of the opening dotted figure.
        n.vel -= 3 if n.key == 70 else 1


# Successive eighths in each hand: accents move into the changing parts.
# 49 and 144 have marked short chords. 51 and 146 have a much longer line
# through their subito piano. Preserve the lower late crescendi on the return.
# Values are changes from the first reading, after keyboard compensation.
TOP = {
    49: (2, -6, -2, 1, -4, 1, 4, -7), 50: (-3, 3, 5, 6, -5, -1, 1, -5),
    51: (-6, 0, 6, 7, -2, 3, 4, -5), 52: (-4, 1, 5, 3, -5, 3, -2, -7),
    144: (-3, -3, 0, 2, -2, 2, 2, -4), 145: (-4, 3, 4, 2, -5, -3, -6, 3),
    146: (-7, -2, 3, -3, -4, 1, 5, -3), 147: (-5, 1, 2, 2, -4, -1, 0, 4),
}
LOW = {
    49: (0, -6, 0, 2, 0, 0, -9, -12), 50: (3, -11, -2, 3, -4, 1, 0, -3),
    51: (-4, -2, 6, 8, 1, 2, -10, -14), 52: (1, -12, -6, 0, -3, 4, -4, -5),
    144: (2, -3, 0, 2, -1, 1, -8, -12), 145: (0, -9, -6, 1, -7, 1, 2, 2),
    146: (-2, -4, 1, -2, -1, -1, -5, -11), 147: (3, -8, -5, 0, -5, 4, 0, -4),
}
LENGTH = {
    49: (.63, .48, .45, .47, .52, .53, .59, .49),
    50: (.65, .81, .79, .75, .69, .67, .76, .54),
    51: (.52, .72, .71, .74, .78, .75, .83, .66),
    52: (.69, .86, .82, .77, .79, .76, .84, .59),
}


def repeated(n, again):
    m, q = n.m, n.q
    f = score.gesture(m)
    i = round(q * 2)
    length = LENGTH[f][i]
    if m >= 144 and q < 2:
        length -= .04
    if n.role == "cantus":
        n.vel += TOP[m][i]
        n.gate = length - .04 * again
    elif n.role == "bass":
        n.vel += LOW[m][i] + (3 if again and q >= 2.5 else 0)
        n.gate = (.68 if i == 0 else length - .15 + .06 * again)
    elif n.role == "inner":
        if i >= 6 and f in (50, 52):
            # In 50/52 only the upper inner part holds G. In 145/147
            # both right-hand lines rise against the descending left.
            fixed = m in (50, 52) and n.key == 79
            n.gate = .48 if fixed else (.83 if i == 6 else .65)
            n.vel -= 13 if fixed else 4
        elif i == 0:
            n.gate = .5 if f != 51 else .41
            n.vel -= 2
        else:
            n.gate = length - (.12 if n.hand == "L" else .18)
            n.vel += (0, -4, 1, 3, -3, -1, 1, -4)[i] if f in (49, 51) else (0, -3, -1, 0, -5, 0, 0, 0)[i]


def tenor(n):
    q, m = n.q, n.m
    if n.role == "tenor":
        if m == 79:
            if q in (1.75, 3.75):
                n.gate = .87
                n.vel += 2 if q < 2 else 5
            if q == 3:
                n.vel -= 2
                n.gate = .97
        elif m == 80:
            # The first G still springs off the key. Keep the following
            # descending line in the same register of touch.
            n.vel, n.gate = {0: (89, .56), 1: (75, 1.01), 3: (67, .95), 3.75: (55, .84)}[q]
        elif m == 81 and not q:
            n.vel = 67
    elif n.role == "figures":
        x = (m - 79) * 4 + q
        if x == 4:
            n.vel, n.gate = 63, .86
        else:
            # The high D is common to both harmonies, even as the left
            # hand turns F# into G. Follow this note across the barline.
            v = curve(x, (-2, 0), (2, 2), (3.85, 8), (4.5, 10), (5.5, 7),
                      (7, 4), (8.8, 5), (11, 0))
            n.vel += round(v if n.key == 74 else .57 * v)
            if n.key == 74:
                n.gate += .08


def return_bass(n):
    q, m = n.q, n.m
    if m == 103:
        if n.role == "bass":
            if q == 0:
                n.vel, n.gate = 92, .5
            else:
                n.vel -= (0, 6, 4, 2)[int(q)]
        elif n.role == "pulse":
            n.vel -= (9, 3, 2, 0)[int(q)]
        elif n.role == "ascent":
            n.vel += round(curve(q, (.25, 19), (.5, 13), (1, 7), (2, 4), (3.75, 0)))
    elif m == 160 and q < 1:
        # Hear the same gesture after the fortepiano that launches the coda.
        if n.role == "pulse":
            n.vel -= 8
        elif n.role == "ascent":
            n.vel += (0, 8, 6, 3)[int(q * 4)]


def damper(m, again):
    if m in (21, 117, 172):
        depth = 86 if again else 80
        return [(.96, 0), (1.17, depth), (1.87, depth - 3), (2.32, 58), (2.85, 0),
                (3.04, 0), (3.22, 52), (3.46, 47), (3.74, 0)]
    if m in TOP:
        if m in (49, 144):
            return [(.52, 0), (.81, 52), (1.75, 59), (2.41, 68 if not again else 61), (2.98, 0)]
        if m in (51, 146):
            return [(.65, 0), (1, 57), (1.79, 63), (2.36, 76), (2.95, 0)]
        # One shallow change through the repeated harmony. Come clear as
        # the voices separate; their two finger-held steps finish the line.
        return [(.02, 0), (.25, 54), (.42, 46), (.68, 82 if m in (50, 145) else 85),
                (1.32, 72), (1.91, 58), (2.34, 65), (2.93, 0)]
    if m == 79:
        return [(.38, 0), (.64, 48), (1.41, 44), (1.72, 0),
                (2.32, 0), (2.71, 57), (3.56, 61), (3.94, 0)]
    if m == 80:
        return [(.18, 0), (.44, 63), (.74, 54), (1.24, 69), (2.12, 66),
                (2.78, 42), (3.2, 53), (3.79, 0)]
    return None


def perform(source, *, concert=False):
    rows, clock = play.perform(source)
    notes = []
    for i, (header, bar) in enumerate(rows):
        m, again = score.ORDER[i], 65 <= i < 128
        # Let the second exposition run on the more detached articulation
        # of the first reading. Do not interrupt the common tempo map or
        # regenerate the pickup independently at either repeat boundary.
        if concert and again:
            notes.extend(bar)
            continue
        points = damper(m, again)
        if points is not None:
            header[:] = [s for s in header if not s.startswith("sweep pedal ")]
            header.extend(score.sweeps("pedal", points, 4 * i))  # all before the cadenza
        for n in bar:
            if 20 <= m <= 24 or 72 <= m <= 75 or 117 <= m <= 120 or 171 <= m <= 175:
                singer(n, again)
            elif m in TOP:
                repeated(n, again)
            elif 78 <= m <= 81:
                tenor(n)
            elif m in (103, 160):
                return_bass(n)
            n.vel = max(20, n.vel)
            notes.append(n)
    play.fingers(notes, clock)
    return rows, clock


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kern", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--concert", action="store_true",
                        help="keep the first reading's attack and release on the second pass")
    args = parser.parse_args()
    data = score.serialize(*perform(args.kern, concert=args.concert))
    with args.output.open("x", encoding="utf8", newline="\n") as dest:
        dest.write(data)
