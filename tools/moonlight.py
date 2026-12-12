"""Rebuild the Op. 27/2 finale from Sapp's specific **kern file (see docs/moonlight.md).

Python 3.10+, no packages or network needed. The performance itself is standalone.
"""
import argparse
import hashlib
import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

SHA256 = '8dfc2577244572ba686d565e1dc54d8b1bc502b4f9b463d0953812b0d2cc5be4'
# Both endings begin the next ascent. The first measure is outside the repeat.
ORDER = [*range(1, 66), *range(2, 65), *range(66, 202)]
SECTIONS = {
    1: '提示部　嬰ハ短調', 15: '属調へ', 21: '第2主題　嬰ト短調', 33: '強奏と応答',
    43: '和音の反復', 57: '結尾主題', 65: '反復　嬰ハ短調',
    66: '展開部　長三和音の転換', 72: '嬰ヘ短調から左手へ', 88: '属音の上で',
    103: '再現部　嬰ハ短調', 117: '第2主題の帰還', 129: 'ニ長調の衝撃',
    138: '和音の反復', 152: '結尾主題', 160: 'コーダ　減七の連鎖',
    168: '左手の歌からオクターヴへ', 178: '分散和音と半音階',
    188: 'トリルとカデンツァ', 189: 'Adagio', 191: 'Tempo I', 197: '最後の上昇',
}


@dataclass
class Note:
    m: int              # Printed measure, not playback measure
    q: float            # Quarter notes from its downbeat
    key: int
    dur: float
    hand: str
    mark: str = ''
    role: str = ''
    vel: int = 0
    delay: float = 0
    gate: float = 1
    beat: float = 0


def roll(m):
    """Finger-held notes, not repeated block chords. See Cappi pp. 13–14."""
    root = 31 if m == 164 else 30
    yield Note(m, 0, root, 1.5, 'L')
    for i in range(5):
        b = m + (i == 4)
        start = .25 if b == 167 else .5 + (i % 4)
        top = (61 if m == 164 else 57) + (i // 2)*12 if i % 2 == 0 else root + 12*(i//2+1)
        size = 4 if b == 167 else 5
        for j in range(size):
            q = start + j * (.25 if b == 167 else .125)
            end = (2.5, 3.5, 4.25 if m == 166 else 4.5, 5, 4)[i]
            key = top if j == size-1 else top - 12 + 3*j
            yield Note(b, q, key, end-q, 'L' if i % 2 else 'R', 'roll')
    for i in range(4):
        yield Note(m+1, 1, root+24+3*i, 3, 'L', 'sf')


def read_score(path):
    """Only the spine operations, durations and articulations used in 14-3."""
    raw = path.read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError('Use the pinned sonata14-3.krn referenced in docs/moonlight.md')
    bars = defaultdict(list)
    times, last = [0, 0], {}
    m = heads = 0
    for row in raw.decode('utf-8').splitlines():
        if row.startswith('='):
            if m:
                assert set(times) == {13.5 if m == 188 else 4}, m
            if row.startswith('=='):
                break
            m = int(re.search(r'\d+', row)[0])
            times = [Fraction()] * len(times)
        elif row.startswith('*^'):
            times.insert(0, times[0])
        elif row.startswith('*v'):
            merged = times.pop(0)
            assert merged == times[0]
        elif row and row[0] not in '!*':
            *parts, dyn = row.split('\t')
            assert len(parts) == len(times)
            q = min(times)
            for i, part in enumerate(parts):
                if part == '.':
                    continue
                assert times[i] == q
                duration = Fraction(6 if '.' in part else 4, int(re.search(r'\d+', part)[0]))
                if 'q' in part:
                    duration = Fraction()
                times[i] += duration
                if 'r' in part:
                    continue
                for token in part.split():
                    heads += 1
                    if 164 <= m <= 167:
                        continue
                    name = re.search('[a-gA-G]+', token)[0]
                    octave = 3 + len(name) if name.islower() else 4 - len(name)
                    key = 12*(octave+1) + (0, 2, 4, 5, 7, 9, 11)['cdefgab'.index(name[0].lower())]
                    key += token.count('#') - token.count('-')
                    hand = 'R' if i == len(parts)-1 else 'L'
                    # Variant readings and omissions checked against the print.
                    if m == 82 and q == 3 and hand == 'R':
                        key = 66
                    if m == 100 and q >= 2 and hand == 'L':
                        key += 1
                    if m == 160 and q == 2.25 and hand == 'R':
                        key = 57
                    if m == 183 and key == 81:
                        key = 82
                    if m in (96, 98) and key == 66 and duration == 0:
                        continue   # Lead into the held F#4, don't play it twice.
                    elif ('_' in token or ']' in token) and not (m == 98 and key == 66):
                        tied = last[key]
                        assert abs(tied.q + tied.dur - 4*(m-tied.m) - q) < 1e-7
                        tied.dur += float(duration)
                        continue
                    if (89 <= m <= 91 and i == 0) or (m in (101, 102) and key >= 56):
                        hand = 'R'  # Harmony above the left-hand octave
                    if m == 186:
                        hand = 'L'
                    mark = ''.join(c for c in token if c in "'`^z();")
                    if dyn in ('sf', 'fp', 'ff'):
                        mark += dyn
                    note = Note(m, float(q), key, float(duration), hand, mark)
                    bars[m].append(note)
                    last[key] = note
    assert m == 201 and heads == 5010
    bars[53].append(Note(53, 1, 80, .5, 'R', '('))
    for m in (164, 166):
        for note in roll(m):
            bars[note.m].append(note)
    # The small notes in bar 188 are unmetered. Give them room on the roll
    # without moving the Adagio off a bar line. Supply the missing D#5.
    cascade = [n for n in bars[188] if n.q >= 4]
    cascade.insert(3, Note(188, 0, 75, 0, 'R'))
    assert len(cascade) == 30
    bars[188] = [n for n in bars[188] if n.q < 4] + cascade
    for i, n in enumerate(cascade):
        n.q = 4 + i/3 if i < 27 else 13 + i-27
        n.dur = 1/3 if i < 27 else 1
        if i >= 18:
            n.hand = 'L'
    return bars


# Trill starts on the written principal. Termination notes take their time
# from the trill, not from the following accented octave.
TRILLS = {30: (82, 83), 32: (79, 80), 36: (82, 83),
          126: (75, 76), 128: (72, 73), 132: (75, 76), 188: (81, 83)}


def ornaments(m, notes):
    graces = defaultdict(list)
    for n in notes:
        if not n.dur:
            graces[n.q].append(n)
    if m in TRILLS:
        key, upper = TRILLS[m]
        principal = next(n for n in notes if n.key == key and n.dur and n.hand == 'R')
        notes.remove(principal)
        count = {1: 5, 2: 11, 4: 35}[principal.dur]
        after = [n.key for n in graces.pop(principal.q+principal.dur, [])]
        assert len(after) == (0 if m == 188 else 2)
        pitches = ([key, upper]*count)[:count-len(after)] + after
        for j, pitch in enumerate(pitches):
            n = Note(m, principal.q + j*principal.dur/count, pitch, principal.dur/count,
                     'R', 'trill', 'ornament')
            n.delay = (0, 5, 1, 0, -4)[j] if count == 5 else (3 if j % 2 else 0)
            n.vel = (7 if j == 0 else -3 if j % 2 else 1) - (4 if j >= count-2 else 0)
            notes.append(n)
    for q, group in graces.items():
        main = [n for n in notes if n.q == q and n.dur and n.hand == 'R']
        if len(group) == 3:  # Turn after the dotted figure, m.22 and parallels
            main[-1].delay = 148
            offsets = (-8, 44, 96)
        elif m in (96, 98):
            next(n for n in main if n.key == 66).delay = -42
            offsets = (-98,)
        else:
            offsets = (-94, -41)
        for j, (g, delay) in enumerate(zip(group, offsets, strict=True)):
            notes.append(replace(g, dur=.14, role='ornament', mark='grace',
                                 delay=delay, vel=-13 + 4*j))
    return [n for n in notes if n.dur]


# Each pair sets the local pulse and foreground dynamic. Interpolate within
# phrases only, so a subito piano need never bleed back into the previous bar.
PLAN = {
    1: [(151, 51), (162, 62), (157, 49), (165, 62), (159, 54), (167, 67),
        (163, 64), (165, 70)],
    9: [(159, 83), (164, 90), (162, 78), (166, 89), (161, 87), (145, 88)],
    15: [(148, 48), (162, 65), (154, 54), (165, 68), (158, 57), (166, 83)],
    21: [(150, 66), (153, 62), (156, 66), (154, 70)],
    25: [(157, 67), (161, 72), (164, 77), (162, 83)],
    29: [(152, 84), (147, 84), (154, 88), (149, 90)],
    33: [(149, 95), (162, 56), (165, 67), (149, 69)],
    37: [(148, 68), (160, 56), (163, 63), (169, 83)],
    41: [(153, 91), (157, 88)],
    43: [(158, 57), (164, 62), (166, 57), (167, 66), (164, 64), (160, 72)],
    49: [(161, 54), (166, 84), (163, 55), (168, 87), (159, 58), (163, 63),
         (166, 66), (158, 81)],
    57: [(152, 60), (158, 64), (152, 66), (158, 66), (154, 65), (157, 68)],
    63: [(161, 56), (167, 76)],
    65: [(155, 54)],
    66: [(148, 57), (163, 69), (155, 55), (166, 71), (166, 70), (160, 73)],
    72: [(148, 65), (155, 62), (157, 66), (153, 69)],
    76: [(150, 66), (154, 69), (157, 73), (162, 79)],
    80: [(149, 70), (155, 69), (158, 73), (161, 78)],
    84: [(163, 83), (165, 78), (163, 86), (166, 89)],
    88: [(146, 68), (154, 64), (158, 72), (155, 59)],
    92: [(156, 62), (164, 81), (162, 83)],
    95: [(151, 58), (155, 76), (154, 60), (158, 74), (157, 59), (154, 74)],
    101: [(129, 51), (111, 38)],
    103: [(149, 50), (163, 64), (157, 51), (167, 65), (162, 57), (169, 72),
          (165, 70), (168, 77)],
    111: [(161, 87), (166, 93), (165, 84), (168, 94), (162, 90), (142, 91)],
    117: [(145, 63), (152, 63), (154, 68), (151, 71)],
    121: [(156, 70), (161, 75), (165, 81), (163, 86)],
    125: [(151, 88), (149, 86), (155, 92), (146, 94)],
    129: [(145, 98), (165, 56), (168, 73), (151, 69)],
    133: [(147, 69), (162, 57), (169, 79)],
    136: [(154, 93), (159, 91)],
    138: [(157, 59), (164, 64), (167, 59), (169, 68), (164, 67), (162, 75)],
    144: [(162, 58), (167, 87), (164, 58), (169, 91), (161, 59), (165, 65),
          (169, 71), (162, 83)],
    152: [(151, 60), (157, 65), (152, 67), (155, 67), (152, 66), (154, 68)],
    158: [(160, 59), (166, 78)],
    160: [(151, 58), (167, 74), (156, 62), (167, 80)],
    164: [(143, 88), (133, 95), (138, 89), (125, 96)],
    168: [(139, 62), (149, 62), (154, 67), (152, 72)],
    172: [(148, 65), (155, 63), (157, 70), (157, 74), (161, 76), (164, 86)],
    178: [(152, 89), (160, 79), (148, 91), (161, 82), (154, 94), (156, 88),
          (149, 101), (164, 91), (152, 75), (159, 85)],
    188: [(88, 86)],
    189: [(53, 52), (47, 46)],
    191: [(146, 55), (153, 59), (154, 65), (157, 66), (155, 68), (160, 74)],
    197: [(165, 83), (161, 102), (169, 92), (145, 91), (127, 98)],
}
BASE = {start+i: pair for start, row in PLAN.items() for i, pair in enumerate(row)}
assert sorted(BASE) == list(range(1, 202))
ROCKETS = {2, 4, 6, 7, 8, 16, 18, 67, 69, 70, 71, 104, 106, 108, 109, 110, 161, 163}
TURNS = {22, 23, 24, 73, 74, 75, 77, 78, 81, 82, 83, 118, 119, 120,
         169, 170, 171, 173, 174, 175}
SPECIAL_TEMPO = {
    14: (142, 120, 108, 76), 116: (137, 108, 92, 67),
    20: (167, 169, 157, 136), 40: (166, 173, 172, 157),
    64: (167, 169, 164, 151), 87: (165, 170, 164, 142),
    100: (158, 156, 146, 130), 101: (135, 131, 124, 114), 102: (113, 110, 106, 93),
    135: (168, 173, 175, 157), 159: (167, 170, 164, 147),
    164: (143, 146, 149, 141), 165: (126, 84, 73, 58),
    166: (134, 143, 145, 132), 167: (119, 76, 65, 49),
    177: (165, 169, 164, 151), 179: (157, 167, 163, 141),
    181: (160, 169, 164, 140), 183: (162, 165, 149, 136),
    185: (165, 169, 171, 150), 186: (150, 156, 160, 164), 187: (162, 159, 151, 121),
    188: (93, 105, 102, 78, 197, 258, 280, 292, 288, 278, 258, 231, 188, 181, 152, 102),
    189: (65, 62, 60, 58), 190: (61, 59, 56, 51),
    197: (154, 165, 171, 162), 198: (152, 162, 169, 172),
    199: (170, 169, 164, 153), 200: (142, 127, 129, 120), 201: (124, 127, 132, 132),
}


def reprise(m):
    """Tempo, leading voice. More urgent at the outset, then sing more quietly."""
    for end, pulse, shade in [(6, 4, 3), (8, 2, 5), (13, 3, 2), (14, 6, 3), (20, 2, 1),
                              (24, -3, -3), (32, 1, 2), (36, -1, -2), (42, 4, 3),
                              (48, 3, -2), (56, 2, 2), (62, -3, -4), (64, 1, 1)]:
        if m <= end:
            return pulse, shade


def pulse(m, again):
    bpm, _ = BASE[m]
    f = gesture(m)
    if m in SPECIAL_TEMPO:
        p = SPECIAL_TEMPO[m]
    elif m in ROCKETS:
        p = bpm, bpm+5, bpm-4, bpm-18 if m in (8, 18, 71, 110, 163) else bpm-12
    elif f in (43, 45, 49, 51):
        p = bpm-6, bpm+1, bpm+6, bpm+3
    elif f in (44, 46, 50, 52):
        p = bpm-4, bpm+5, bpm+1, bpm-10
    elif f in (47, 48, 53, 54, 55, 56, 58, 60):
        p = bpm-4, bpm+3, bpm+1, bpm-11 if f in (48, 56, 60) else bpm-3
    elif m in TURNS:
        p = bpm-9 if m in (22, 73, 118) else bpm-3, bpm+5, bpm+4, bpm-5
    elif m in (30, 32, 126, 128, 36, 132):
        p = bpm-9, bpm+1, bpm+5, bpm-6
    elif m in (33, 37, 129, 133):
        p = bpm-4, bpm-7, bpm+4, bpm+11
    elif m in (10, 12, 112, 114, 35, 131):
        p = bpm+1, bpm+3, bpm-2, bpm-10
    elif m in (42, 62, 79, 91, 94, 137, 157, 196):
        p = bpm, bpm+1, bpm-2, bpm-11
    else:
        next_bpm = BASE[m+1][0] if m+1 not in PLAN else bpm-6
        p = bpm-2, bpm+2, bpm+3, round(.6*bpm+.4*next_bpm)
    return [v + (reprise(m)[0] if again else 0) for v in p]


# Partial register compensation, guided by first-80-ms measurements at v60.
# Preserve natural differences, particularly the mellow low and top registers.
TRIM = [6, 6, 5, 5, 5, 4, 3, 5, 5, 4, 3, 2, 0, -1, 0, 1, 2, 1, 0, 1,
        1, 0, -1, -1, -2, -4, -2, -1, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, -4, -3,
        0, 0, 2, 0, 1, 1, 1, 2, 3, 4, 9, 8, 8, 3, 2, 6, 7, 9, 7, 6, 5]


def between(x, *points):
    """Piecewise curve through specific arrivals and releases."""
    for (a, v), (b, w) in zip(points, points[1:]):
        if x <= b:
            t = max(0, (x-a)/(b-a))
            return v + (w-v) * t*t*(3-2*t)
    return points[-1][1]


def gesture(m):
    # Common material transposed or redistributed in the recapitulation.
    if 103 <= m <= 116:
        return m-102
    if 117 <= m <= 134:
        return m-96
    if 136 <= m <= 159:
        return m-95
    if 191 <= m <= 196:
        return m-134
    return m


def shape(n, chord, again):
    m, q, k, d = n.m, n.q, n.key, n.dur
    f = gesture(m)
    right = n.hand == 'R'
    low, high = k == min(chord), k == max(chord)
    beat = int(q)
    strength = BASE[m][1]
    if again:
        strength += reprise(m)[1]
    staccato = "'" in n.mark or '`' in n.mark
    # Pick a line inside each texture, then shade its partners in relation to it.
    role = 'cantus' if right and high else 'bass' if not right and low else 'inner'
    v = strength
    delay = (4 if right else -3) + (k-min(chord))*.35
    gate = .94 if d >= .75 else .88
    if '(' in n.mark:
        gate = 1.035
    if ')' in n.mark:
        gate = .79
    if staccato:
        gate = .41 if '`' in n.mark else .54

    if n.role == 'ornament':
        role = n.role
        v += n.vel + (3 if n.mark == 'grace' else -6)
        delay, gate = n.delay, .89
        if m == 188:
            # One breath into and one out of the trill. Allow the returning
            # finger to catch up before the final relaxation into the run.
            delay += between(q, (0, 0), (.48, 31), (1.26, -8), (1.8, -26), (2.53, 17), (3.35, -25), (3.9, 1))
            gate = between(q, (0, .82), (1.8, .95), (3.86, .77))
            v += between(q, (0, 10), (1.4, -4), (2.3, 1), (3.95, -22))
        if m in (36, 132):
            v += between(q, (2, -3), (2.85, 5), (4, -8))
    elif f <= 8 or 15 <= f <= 20 or 65 <= m <= 71 or 160 <= m <= 163:
        burst = m in ROCKETS and q >= 3
        if burst:
            # Strike and release, two distinct chords caught by one pedal.
            v = strength + (29 if q == 3 else 14)
            v -= 0 if role == 'cantus' else 10 if role == 'bass' else 16
            v -= 5 if not right else 4 if not high else 2 if m <= 6 else 1
            if not right and q > 3:
                v -= 5
            delay = (-6 if not right else -1) + .61*(k-min(chord)) + (4 if q == 3 else -2)
            gate = .46 if q == 3 else .35
        elif q == 0 and m in (65, 66, 103, 160):
            v = 86 - (0 if role == 'cantus' else 7 if role == 'bass' else 15)
            gate = .60 if right else .43
        elif right:
            role = 'ascent'
            rush = m in ROCKETS
            v += between(q, (0, -3), (1.4, 3), (3 if rush else 4, 13 if rush else 9))
            # Groups pass the thumb on the second sixteenth. Let the top
            # note lead through the crossing, without accenting the thumb.
            v += (3, -3, -1, 1)[int(q*4) % 4]
            delay = (3, 4, 1, -1)[int(q*4) % 4] - 1.35*q
            if not rush:
                delay += between(q, (0, 7 if m in (1, 15, 103) else 3), (1.8, -2), (4, 3))
                v += (1, -1, 2, 0)[beat] if again else (0, 0, 0, 1)[beat]
            if rush and q >= 2.5:
                delay += (q-2.5)*14
            gate = .60 if staccato else .80 if ')' in n.mark else 1.09 if not again else 1.04
            if m in (7, 8, 70, 71, 109, 110) and q % 1 == 0:
                v += 4
            if f == 20:
                v += between(q, (0, -11), (1.75, -2), (3.75, -25)) - q*1.4
        else:
            role = 'bass' if q % 1 == 0 else 'pulse'
            v += (-5 if role == 'bass' else -14) + (4, -2, 1, -3)[beat]
            v += q*1.7 + (3 if again else 0)
            if m in (7, 8, 70, 71, 109, 110):
                v += 4
            delay = (-5, -2, -4, -1)[beat] + (2 if q % 1 else 0)
            gate = (.43 if role == 'bass' else .34) + (.07 if again else 0)
            if f in (19, 20):
                gate += .11
            if f == 20:
                v -= 9 + 2*q
    elif 9 <= f <= 13:
        if q == 0 and f == 9:
            v += 6 if role == 'cantus' else -7
        elif not right and d > 1:
            role, v, gate = 'foundation', strength-13, .97
        else:
            # Bring out the lower, moving strand against the reiterated high G#.
            line = f in (9, 11)
            v += between(q, (0, -8 if line else -2), (3 if line else 1, 6),
                         (4, 0 if line else -14))
            if right:
                role = 'pulse' if q % .5 else 'cantus'
                v -= 20 if role == 'pulse' else 1
                gate, delay = (.72, 1) if role == 'pulse' else (.93, -2)
            else:
                role = 'counter' if high else 'inner'
                v -= (6 if again else 9) if high else 16
                gate = .53 if staccato else .77 if ')' in n.mark else .99
            if f == 13:
                v += between(q, (0, -6), (2.9, 5), (3.75, -4)) - (4 if q % 1 else 0)
    elif f == 14:
        v += (5 if q == 1 else -3) - (0 if high and right else 6)
        gate = .36 if q == 0 else (.84 if m == 116 else .86)
        delay = (-8 if not right else 6) + .5*(k-min(chord))
    elif (21 <= f <= 32 or f == 36 or 72 <= m <= 87 or 168 <= m <= 177):
        inverted = 76 <= m <= 87 or 168 <= m <= 171
        solo = right != inverted
        if m in TURNS or m == 79:
            v += between(q % 2 + 2 if m == 79 else q, (0, 2), (1, -6), (2.4, -7),
                         (3.08, 8), (3.75, -10))
        if f in (21, 36, 72, 76, 80, 168, 172):
            v += between(q, (0, -6), (1, 7), (2.85, 0), (3.75, -9))
        if solo:
            role = ('tenor' if inverted else 'cantus') if high else 'inner'
            v -= 0 if high else 12 if low else 16
            if not inverted and high and f <= 28:
                v += 6 if d >= .75 else 3
            if m in (172, 173, 174, 175) and high:
                v += 4 if q else 1
            if m in (84, 86, 87):
                v -= 6
            if m in (176, 177) and high:
                v -= 4 if q % 2 == 1 else 2
            if m in (80, 172) and q == 0:
                v += 24
            if f in (25, 26, 27, 28):
                v += (-3, 4, 1, 4, 0, -1, 5, -5)[int(2*q)]
            if 29 <= f <= 32:
                v += 10 if 'sf' in n.mark else -8
            if m in (84, 86, 87, 176, 177):
                v += (12, -4, 4, -8)[int(q*2) % 4]
            if inverted:
                v += 1
            delay = (10 if d >= .75 else 0) + 3*int(high) - 3*int(not high)
            if q == 3 and m in TURNS:
                delay += 10
            if q == 3.75:
                delay, gate = -4, .76
            if n.delay:
                delay, gate = n.delay, .48
            if d >= 1 and not staccato:
                gate = .96 if ')' in n.mark else 1.018
            if ')' in n.mark and d >= 1.5:
                gate = .88
            if m in (84, 86, 87) and not staccato:
                gate = .89
        else:
            i = int(q*4) % 4
            role = 'bass' if not inverted and i == 0 else 'figures'
            v = .72*strength + (6, -3, 0, -5)[i] + (2, -1, 1, -2)[beat]
            if not inverted:
                v -= 3 if m in range(172, 178) else 1
            else:
                v += 6
            if inverted:
                v -= 4 if len(chord) == 1 else 8
            if 25 <= f <= 32 or 84 <= m <= 87 or m in (176, 177):
                v += 3
            if q == 0 and m in (72, 80):
                v += 16
            if m in TURNS:
                v += between(q, (0, 0), (2, -2), (3.1, 4), (4, 0))
            if 172 <= m <= 177:
                v += (3, -2, 0, -1)[beat] + 1.5*q - 1
            gate = (.88, .78, .91, .76)[i]
            delay = (-3, 0, 2, -2)[i] + (2 if inverted else 0)
    elif 33 <= f <= 40 or m == 135:
        crash = (f == 33 and q == 0) or (f == 37 and q == 1)
        if crash:
            v = (101 if right and high else 90 if role == 'bass' else 76) + (2 if m > 100 else 0)
            delay = (-8 if not right else 0) + (k-min(chord))*.61
            gate = .91 if right else .70
        elif f == 37 and q == 0:
            v -= 0 if right else 14
            gate = .57
        else:
            if f in (33, 37):
                v = 56 + 4*(q-2.25)
            elif f in (35, 39, 40) or m in (131, 134, 135):
                v += between(q, (0, -8), (2.5, 5), (4, -13 if f == 35 else 8))
            if right:
                role = 'ascent'
                v += (3, -4, -2, 1)[int(q*4) % 4] + (2 if again else 0)
                gate, delay = 1.03, (2, 1, -1, -2)[int(q*4) % 4]
            else:
                v -= 8 if low else 16
                gate = .43 if d == 1 else .58
                delay = -5 + (k-min(chord))*.4
    elif f in (41, 42):
        if right:
            v += (8 if 'sf' in n.mark else 3) - (0 if high else 11)
            gate = .91
        else:
            i = int(q*4) % 4
            v -= (12, 23, 17, 24)[i]
            gate = .86
            delay += (0, 3, 2, -1)[i]
            role = 'bass' if not i else 'figures'
    elif 43 <= f <= 56:
        # Repeated chords: one voice travels through the blocks. Give the
        # two-note slurs a weighted arrival and a much lighter release.
        if f in (43, 51, 53) and not q:
            v += 22
        if f in (49, 51):
            v += between(q, (0, -4), (.5, 0), (3.5, 25))
        elif f in (50, 52):
            v += between(q, (0, -5), (.5, 4), (2.5, -3), (4, -11))
        elif f == 55:
            v += q*3.4
        elif f == 56:
            v -= max(0, q-1.5)*11
        if f in (47, 48) or f >= 53:
            v += (0, -2, 5, -6)[int(q*2) % 4]
            gate = (.58, .46, .89, .56)[int(q*2) % 4]
        else:
            down = f in (43, 45, 49, 51)
            v += ((4, -1, -4, -1, 4, 1, 5, -3) if down else
                  (3, 5, -1, -3, 2, -2, 3, -4))[int(q*2)]
            gate = (.55 if staccato else .69) + (.09, -.03, .04, -.07)[int(q*2)%4]
            if q == 3.5:
                gate -= .07
            # Voice the repeated chords from the outside in. The upper note
            # lingers while the inner notes clear. The bass leans forward.
            if role == 'cantus':
                gate += (.02, .16, .04, .09, .12, .06, .12, -.04)[int(q*2)]
                v += (-1, 1, -2, -1, 1, -2, 2, -1)[int(q*2)]
            elif role == 'inner':
                gate -= .11
            elif role == 'bass' and q > 0:
                gate += (-.08, -.04, .07, .03)[int(q*2)%4]
                v += (2, -2, 0, 2)[int(q*2)%4]
            if f in (50, 52) and q > 0:
                v -= 6 if role == 'inner' else 3
                if right and not high and not low:
                    v -= 4
            if f in (45, 51) and .5 <= q <= 2.5:
                v += 3*(q-1.8)
        if not right:
            v -= 10 if low else 18
        elif not high:
            v -= 4 if f in (44, 46) and q >= 3 else 16
        elif f not in (50, 52):
            v += 3
        delay = (-4 if not right else 1) + (k-min(chord))*.43
        delay += ((3, 1, -3, -1, 1, -3, -6, -3) if f in (43, 45, 49, 51) else
                  (-1, 5, 2, -1, -3, -5, -2, 2))[int(q*2)]
        if f in (47, 48, 53, 54, 55, 56):
            delay += (0, -4, 6, -3)[int(q*2)%4]
        elif right:
            delay += (2, 6, 2, -1, 4, -3, 3, -6)[int(q*2)] + (4 if high else -2)
    elif 57 <= f <= 64:
        if f >= 63:
            v += 3.9*q-5 if f == 63 else 3.7*q-11
            v += (4, -1, 0, -4)[int(4*q) % 4]
            if not right or not high:
                v -= 10
            role = 'ascent' if right and high else 'pulse'
            gate = .91 if right else .76
            if not right:
                v -= 3 if q % 1 else 0
            delay += (2, 0, 1, -2)[int(q*4)%4]
        elif right:
            v += (10 if d >= 2 else 4) - (0 if high else 12)
            if f in (58, 60):
                v += (-4, 2, 5, -5)[beat]
            if f in (61, 62):
                v += (4 if f == 61 else -3) - 5*(q == 2)
            if q == 3.75:
                v -= 8
            gate = .49 if staccato else .92 if d >= 2 else .78
            delay = 9 if d >= 2 else 2 if high else -2
        else:
            i = int(4*q) % 4
            role = 'bass' if not i else 'figures'
            v -= (11, 23, 19, 25)[i]
            v += (2, -1, 1, -2)[beat]
            gate, delay = (.83, .72, .82, .71)[i], (-4, 1, 0, -1)[i]

    elif 88 <= m <= 100:
        if m == 89 or m in (95, 97, 99):
            v += 4*q - 3
        elif m in (90, 96, 98, 100):
            v -= 4.5*q
        elif m == 92:
            v += 4.5*q
        if right:
            if q == 0 and m == 88:
                v += 23
            if high:
                v += 7 if d >= 1 else -3 if ')' in n.mark else 2
            else:
                v -= 14 if k > 56 else 10
            if m in (89, 90, 91):
                gate = .99 if d >= 1 else 1.03
            if n.delay:
                delay = n.delay
        else:
            role = 'tremolo'
            v = .58*v + 4 + (4, -2, 1, -4)[int(q*4) % 4]
            if q == 0 and m == 88:
                v += 22
            gate, delay = .72, (-3, 1, -2, 0)[int(q*4) % 4]
    elif m in (101, 102, 189, 190):
        v -= 0 if role == 'cantus' or k < 37 else 9 if high else 13
        if m >= 189:
            v += 7
        elif role == 'cantus':
            v += 5
        delay = (k-min(chord))*.86 + (5 if right else -6)
        gate = {101: .98, 102: .87, 189: .99, 190: .92}[m]
    elif 164 <= m <= 167:
        role = 'roll' if n.mark == 'roll' else role
        if m in (164, 166):
            v += 2*q - (7 if q % 1 else 0)
            if q < 1.5 and q > 0:
                v -= 6
        elif right:
            v += (q-1)*19 + (7 if q == 1 else -3)
        elif not low:
            v -= 11
        gate = .90 if m in (164, 166) or d < 2 else .80
        delay = 0 if role == 'roll' else -5 + .6*(k-min(chord))
    elif 178 <= m <= 187:
        if not right and d == 8:
            role = 'foundation'
            v -= 3 if low else 13
            gate = .958
        else:
            role = 'ascent'
            v += (k-70)*.31
            if m in (179, 181, 183):
                v += between(q, (0, 1), (1, -1), (3.4, 10), (4, 2))
            if m >= 186:
                v += 3*q - 5
            v += 3 if q % 1 == 0 else -2 if ')' in n.mark else 0
            gate = .87 if ')' in n.mark else 1.04
            delay = 3 if q % 1 == 0 else -1 if q % 1 > .6 else 0
    elif m == 188:
        if q == 0:
            v -= 3 if low else 12
            gate = .97
        else:
            role = 'cadenza'
            v = between(q, (4, 69), (5.2, 59), (7.2, 64), (10, 56), (12.6, 51),
                        (13, 57), (15, 39))
            v += 2 if q % 1 == 0 and q < 13 else -1
            delay, gate = 0, (1.02 if q < 13 else .39)
    elif m >= 197:
        if m <= 199:
            role = 'ascent' if right else 'counter'
            v += (2*q if m == 197 else -2*q) - (5 if m == 198 else 1)
            v += (2, -5, -1, 1)[int(q*4) % 4]
            if not right:
                v -= 11 if low else 18
            gate, delay = .99, (1 if right else -2) + (2 if q % 1 == 0 else -1)
        else:
            v += (10 if m == 200 and q == 2 else 4 if m == 201 else 0)
            v -= 0 if role == 'cantus' else 6 if role == 'bass' else 16
            gate = .58 if m == 200 and q == 0 else .40 if m == 200 else .49
            delay = (-7 if not right else 1) + (k-min(chord))*.53
    else:
        raise ValueError(n)
    n.role, n.gate = role, gate
    n.vel = round(v + TRIM[k-29])
    n.delay = round(delay, 1)
    assert 0 < n.vel <= 127, n


def pedal(m, again):
    """Pedal arcs in quarters. Empty space is fully damped; adjacent arcs
    return to contact between harmonies even when the bass stays put."""
    f = gesture(m)
    strokes = []

    def catch(start, end, depth, fade=10, opening=6):
        # The CC sweeps use a 1/32-quarter grid, including fractional returns.
        a, b = round(start*32), round(end*32)
        width = b-a
        peak = min(a+opening, b-4)
        back = max(peak, b-fade)
        strokes.extend([(a, 0), (peak, depth), (back, depth), (b, 0)])
        assert a < peak <= back < b

    if m in ROCKETS:
        depth = 106 if m in (8, 18, 71, 110, 163) else 97
        strokes += [(94, 0), (100, depth), (104, depth), (111, 68 if again else 73),
                    (117, 83), (128, 0)]
    elif f in (9, 11):
        catch(.55 if f == 9 else .1, 2.03, 50)
        catch(2.08, 3.94, 55)
    elif f in (10, 12):
        catch(.06, 1.96, 52)
    elif f == 14:
        catch(.94, 3.91, 94, 22)
    elif f == 20:
        catch(.1, 2.53, 54)
    elif (21 <= f <= 28 or 72 <= m <= 83 or 168 <= m <= 177):
        depth = 62 if 76 <= m <= 83 or 168 <= m <= 171 else 72
        depth += (2 if again else 0)
        if m in TURNS:
            catch(.06, .97, depth-9)
            catch(1.08, 2.44, depth-4)
            catch(2.56, 3.89, depth+3)
        elif f in (21, 72, 76, 80, 168, 172):
            catch(.91, 3.01, depth+4, 14, 9)
            catch(3.07, 3.81, depth-7)
        else:
            catch(.47, 1.95, depth-3)
            catch(2.04, 3.55, depth-9)
    elif 29 <= f <= 32:
        if f % 2:
            catch(.04, 1.91, 75)
            catch(2.04, 3.91, 78)
        else:
            catch(.99, 2.6, 79)
            catch(2.75, 3.96, 63)
    elif f in (33, 37):
        catch(-.03 if f == 33 else .96, 2.11, 101, 13)
        catch(2.34, 3.91, 61)
    elif f in (34, 35, 38, 39, 40) or m == 135:
        catch(.10, 1.94, 63 if f in (34, 38) else 58)
        if f != 40 and m != 135:
            catch(2.08, 3.96, 54 if f == 35 else 61)
    elif f in (36, 41, 42):
        catch(.04, 1.92, 69 if f == 36 else 77)
        catch(2.05, 3.86, 53 if f == 36 else 68)
    elif f in (43, 44, 45, 46, 49, 50, 51, 52):
        # A shallow return under the stable harmony followed by a full
        # clearing as the outside voices move in contrary motion.
        if f in (44, 46, 50, 52):
            strokes += [(0, 0), (5, 56), (14, 0), (20, 67), (48, 64),
                        (56, 47), (70, 62), (85, 62), (96, 0)]
        else:
            peak = 67 if f in (43, 45) else 60
            strokes += [(1, 0), (7, 64), (21, 37), (32, peak), (43, peak),
                        (54, 52), (67, 69), (82, 62), (94, 0)]
    elif f in (47, 48, 53, 54, 55, 56):
        for b in (0, 2):
            catch(b+.95, b+1.8, 48 if f < 55 else 55)
    elif 57 <= f <= 62:
        if f in (58, 60):
            catch(.08, .92, 54)
            for b in (1, 2, 3):
                catch(b+.05, b+.88, 57 if b == 2 else 52)
        elif f in (61, 62):
            catch(-.1, 1.87, 71)
            catch(1.9, 3.85, 66)
        else:
            catch(.02, 1.54 if f == 57 else 2.82, 67)
            catch(3.01, 3.84, 60)
    elif f in (63, 64):
        catch(.12, 1.88, 47)
        catch(2.07, 3.85, 48)
    elif 84 <= m <= 87:
        catch(.01, 1.36, 58)
        catch(2.04, 3.43, 55)
    elif 88 <= m <= 91:
        catch(.08, 1.91, 58 if m != 88 else 51)
        catch(2.09, 3.91, 54)
    elif 95 <= m <= 100:
        catch(.12, 1.8, 54)
        catch(2.11, 3.8, 48)
    elif m in (101, 102):
        catch(.06, 3.96 if m == 101 else 3.78, 83 if m == 101 else 74, 16)
    elif m in (164, 166):
        catch(0, 7.64 if m == 164 else 7.55, 106, 18)
    elif 178 <= m <= 185 and not m % 2:
        catch(.02, 3.91, 75)
        catch(4.1, 7.87, 79 if m != 184 else 72)
    elif m == 188:
        strokes += [(0, 0), (6, 91), (20, 91), (40, 67), (114, 62), (128, 0)]
        catch(4.12, 6.94, 56)
        catch(7.12, 9.89, 52)
        catch(10.08, 12.6, 48)
    elif m in (189, 190):
        catch(.02, 4 if m == 189 else 3.89, 95 if m == 189 else 88, 11, 10)
    elif m in (197, 198, 199):
        catch(.04, 3.96 if m != 199 else 3.62, {197: 74, 198: 79, 199: 65}[m])
    elif m == 200:
        catch(0, .84, 72)
        catch(1.96, 3.73, 96, 18)
    elif m == 201:
        catch(-.04, 2.97, 101, 46)
    return strokes


# Only colour changes at structural boundaries. Not an interpretation of
# Beethoven's "con sordino" (which refers to the dampers).
SOFT = {
    21: [(-.5, 0), (.6, 35), (11.5, 35), (15.5, 0)],
    49: [(2, 0), (4.25, 34), (6.2, 32), (7.8, 0), (10.75, 0), (12.24, 26), (15.8, 0)],
    57: [(-.5, 0), (.6, 42), (14, 42), (22, 0)],
    100: [(2, 0), (5, 43), (8, 65), (10.75, 65), (11.92, 0)],
    117: [(-.38, 0), (.94, 43), (9.5, 43), (15, 0)],
    144: [(2.5, 0), (4.25, 23), (7.8, 0), (10.75, 0), (12.24, 19), (15.8, 0)],
    152: [(-.5, 0), (.5, 39), (13.5, 39), (21.5, 0)],
    168: [(-.55, 0), (0, 46), (8, 46), (15.9, 0)],
    188: [(.25, 0), (1.55, 41), (2.55, 16), (3.94, 44), (5.6, 27), (8, 0),
          (13, 50), (18, 50), (21, 60), (23.86, 0)],
}


def position(beat):
    b, q = divmod(beat, 4)
    return f'{int(b)+1}:{num(1+q)}'


def num(x):
    return f'{x:.9f}'.rstrip('0').rstrip('.')


def sweeps(name, points, start):
    for (a, x), (b, y) in zip(points, points[1:]):
        assert a <= b
        if x != y:
            yield f'sweep {name} {position(start+a)} {position(start+b)} {x} {y}'


class Clock:
    def __init__(self, tempi):
        self.tempi = tempi
        self.ms = [0.]
        for bpm in tempi:
            self.ms.append(self.ms[-1] + 60000/bpm)

    def at(self, beat):
        i = min(int(beat), len(self.tempi)-1)
        return self.ms[i] + (beat-i)*60000/self.tempi[i]

    def inverse(self, ms):
        i = min(bisect_right(self.ms, ms)-1, len(self.tempi)-1)
        return i + (ms-self.ms[i])*self.tempi[i]/60000


def fingers(notes, clock):
    """Leave room to reset a key and to move to the next hand position."""
    def attack(n):
        return clock.at(n.beat) + n.delay

    held = []
    for n in sorted(notes, key=attack):
        now = attack(n)
        held = [a for a in held if clock.at(a.beat+a.gate*a.dur)+a.delay > now-26]
        for a in held:
            if a.key == n.key:
                margin = 21
            elif a.hand == n.hand and a.beat != n.beat and abs(a.key-n.key) > 12:
                margin = min(32, 8 + (abs(a.key-n.key)-12)*1.4)
            else:
                continue
            latest = clock.inverse(now-margin-a.delay)
            a.gate = min(a.gate, (latest-a.beat)/a.dur)
        held.append(n)
    for n in notes:
        length = clock.at(n.beat+n.dur*n.gate)-clock.at(n.beat)
        assert length > 25, (n, length)


def build(source):
    score = read_score(source)
    rows, notes, tempi = [], [], []
    for index, m in enumerate(ORDER):
        again = 65 <= index < 128
        start = len(tempi)
        lines = [f'\n# m.{m}' + ('  反復' if again else '')]
        if m in SECTIONS:
            name = ('反復　' if again else '') + SECTIONS[m]
            lines.append(f'section {position(start)} {name}  m.{m}')
        for bpm in pulse(m, again):
            if not tempi or bpm != tempi[-1]:
                lines.append(f'tempo {position(len(tempi))} {bpm}')
            tempi.append(bpm)
        points = [(x/32, y) for x, y in pedal(m, again)]
        lines.extend(sweeps('pedal', points, start))
        if m in SOFT:
            lines.extend(sweeps('soft', SOFT[m], start))
        bar = ornaments(m, [replace(n) for n in score[m]])
        chords = defaultdict(list)
        for n in bar:
            if n.role != 'ornament':
                chords[n.hand, n.q].append(n.key)
        for n in bar:
            n.beat = start+n.q
            shape(n, chords[n.hand, n.q] or [n.key], again)
            if start == 0 and n.q == 0:
                n.delay = 0
        notes.extend(bar)
        rows.append((lines, bar))
    assert len(tempi) == 1068 and len(notes) == 6532
    clock = Clock(tempi)
    fingers(notes, clock)
    return rows, clock


def serialize(rows, clock):
    lines = ['piano 1', 'title ベートーヴェン《月光》第3楽章 • Presto agitato',
             'meter 4/4', 'key C# minor',
             '# L. van Beethoven, Op. 27 No. 2 / III. See docs/moonlight.md for editions.',
             '# Printed measures: 1–65, 2–64, 66–201. Free cadenza m.188 spans four roll bars.',
             '# The lines below specify key motion before the physical model, without random jitter.']
    for header, bar in rows:
        lines.extend(header)
        for n in sorted(bar, key=lambda x: (x.beat, x.delay, x.key)):
            pitch = 'C C# D D# E F F# G G# A A# B'.split()[n.key % 12] + str(n.key//12-1)
            lines.append(f'n {position(n.beat)} {pitch} {num(n.dur)} {n.vel} '
                         f'{n.role} {num(n.delay)} {num(round(n.gate, 6))}')
    lines.append(f'end {position(len(clock.tempi))}')
    return '\n'.join(lines)+'\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kern', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    performance = serialize(*build(args.kern))
    with args.output.open('x', encoding='utf-8', newline='\n') as out:
        out.write(performance)
