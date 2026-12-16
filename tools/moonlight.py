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
                    if m in (189, 190) and key > 40:
                        hand = 'R'  # Durand's m.d. over m.g. in the two low octaves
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


def ornaments(m, notes, again):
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
            if count == 5:
                n.delay = ((-3, 6, 3, -4, -7) if m in (30, 126) else (1, 9, 2, -8, -4))[j]
                n.vel = (6, -1, 1, -7, -4)[j]
            elif count == 11:
                n.delay = (0, 10, 13, 7, 2, -4, -11, -14, -17, -13, -7)[j] * (.78 if again else 1)
                n.vel = (6, 0, 2, -2, 1, 0, 3, -1, -3, -8, -7)[j]
            # The free trill is timed as a single gesture once its clock is known.
            notes.append(n)
    for q, group in graces.items():
        main = [n for n in notes if n.q == q and n.dur and n.hand == 'R']
        if len(group) == 3:  # Turn after the dotted figure, m.22 and parallels
            # The turn borrows the end of the previous sixteenth. Bring
            # the third one closer to the beat as the phrase tightens.
            group_start = 22 if m < 72 else 73 if m < 118 else 118 if m < 169 else 169
            i = (m - group_start) % 4
            length = (150, 139, 127, 143)[i] + (7 if again else 0)
            main[-1].delay = length
            offsets = (-13, round(.33*length), round(.64*length))
        elif m in (96, 98):
            next(n for n in main if n.key == 66).delay = -42
            offsets = (-98,)
        else:
            offsets = (-113, -47) if q == 0 else (-96, -39)
            if m == 197:
                offsets = (-105, -43)
        for j, (g, delay) in enumerate(zip(group, offsets, strict=True)):
            notes.append(replace(g, dur=.14, role='ornament', mark='grace',
                                 delay=delay, vel=-13 + 4*j))
    return [n for n in notes if n.dur]


# Each pair sets the local pulse and foreground dynamic. Interpolate within
# phrases only, so a subito piano need never bleed back into the previous bar.
PLAN = {
    1: [(149, 50), (162, 61), (158, 47), (165, 61), (160, 55), (168, 66),
        (164, 65), (166, 71)],
    9: [(159, 85), (166, 87), (163, 74), (168, 88), (162, 86), (143, 88)],
    15: [(149, 47), (163, 65), (157, 55), (166, 69), (161, 58), (166, 82)],
    21: [(144, 63), (151, 60), (156, 66), (150, 71)],
    25: [(155, 69), (160, 74), (166, 78), (163, 83)],
    29: [(150, 85), (154, 85), (156, 87), (147, 91)],
    33: [(145, 95), (159, 55), (166, 68), (145, 67)],
    37: [(144, 68), (157, 53), (163, 62), (169, 82)],
    41: [(151, 91), (155, 89)],
    43: [(156, 58), (163, 62), (165, 55), (165, 66), (161, 65), (154, 72)],
    49: [(158, 55), (165, 88), (155, 51), (169, 90), (156, 57), (163, 64),
         (165, 67), (154, 82)],
    57: [(147, 63), (155, 64), (151, 68), (159, 68), (155, 67), (157, 70)],
    63: [(161, 58), (168, 74)],
    65: [(154, 54)],
    66: [(146, 56), (163, 69), (158, 52), (167, 72), (168, 72), (161, 75)],
    72: [(144, 64), (154, 61), (156, 64), (149, 70)],
    76: [(145, 65), (152, 67), (155, 72), (158, 77)],
    80: [(143, 70), (149, 63), (155, 69), (161, 78)],
    84: [(162, 83), (165, 77), (165, 88), (166, 91)],
    88: [(143, 67), (155, 65), (160, 73), (154, 59)],
    92: [(156, 61), (165, 80), (159, 86)],
    95: [(148, 60), (157, 81), (156, 67), (161, 87), (153, 63), (151, 79)],
    101: [(129, 50), (111, 37)],
    103: [(147, 52), (164, 65), (161, 51), (168, 66), (164, 58), (171, 72),
          (167, 71), (170, 78)],
    111: [(162, 88), (167, 93), (167, 82), (169, 93), (162, 91), (142, 94)],
    117: [(139, 61), (149, 60), (154, 65), (148, 69)],
    121: [(154, 68), (160, 74), (166, 80), (165, 84)],
    125: [(150, 87), (152, 85), (156, 91), (144, 93)],
    129: [(143, 98), (161, 55), (166, 71), (145, 68)],
    133: [(141, 69), (162, 56), (170, 82)],
    136: [(150, 94), (155, 92)],
    138: [(155, 56), (162, 62), (164, 53), (167, 66), (163, 64), (157, 74)],
    144: [(158, 55), (167, 88), (159, 54), (171, 92), (162, 56), (165, 63),
          (168, 72), (156, 84)],
    152: [(145, 61), (155, 66), (150, 64), (158, 68), (152, 67), (155, 69)],
    158: [(159, 56), (166, 78)],
    160: [(152, 58), (169, 76), (157, 61), (169, 82)],
    164: [(143, 84), (133, 91), (138, 87), (125, 97)],
    168: [(137, 60), (147, 61), (153, 65), (148, 68)],
    172: [(143, 65), (148, 64), (155, 69), (154, 74), (158, 78), (164, 88)],
    178: [(152, 86), (160, 77), (148, 88), (161, 78), (154, 91), (156, 83),
          (149, 99), (164, 88), (152, 71), (159, 82)],
    188: [(88, 86)],
    189: [(77, 54), (69, 45)],
    191: [(144, 58), (153, 61), (155, 66), (159, 66), (154, 70), (160, 76)],
    197: [(165, 82), (161, 100), (169, 89), (145, 92), (127, 98)],
}
BASE = {start+i: pair for start, row in PLAN.items() for i, pair in enumerate(row)}
assert sorted(BASE) == list(range(1, 202))
ROCKETS = {2, 4, 6, 7, 8, 16, 18, 67, 69, 70, 71, 104, 106, 108, 109, 110, 161, 163}
TURNS = {22, 23, 24, 73, 74, 75, 77, 78, 81, 82, 83, 118, 119, 120,
         169, 170, 171, 173, 174, 175}
SPECIAL_TEMPO = {
    # The two dominant pauses are unequal. The second must make room
    # for the much lower register at the return of the singing theme.
    1: (141, 151, 158, 161), 7: (163, 170, 168, 148), 8: (161, 172, 155, 131),
    9: (149, 155, 161, 167), 10: (162, 166, 161, 148),
    11: (153, 158, 165, 170), 12: (166, 170, 164, 142),
    13: (156, 166, 158, 136), 14: (133, 111, 107, 73),
    20: (167, 171, 155, 129), 21: (145, 137, 148, 153),
    24: (148, 153, 151, 133), 25: (144, 151, 155, 150),
    28: (162, 170, 164, 136), 32: (145, 134, 150, 126),
    33: (126, 118, 142, 161), 37: (143, 120, 149, 162),
    40: (166, 173, 172, 150), 42: (146, 156, 149, 136),
    43: (146, 156, 163, 155), 46: (164, 172, 168, 147),
    48: (157, 161, 154, 135), 49: (148, 155, 164, 158),
    50: (144, 159, 166, 144), 51: (137, 150, 163, 172),
    52: (151, 172, 178, 149), 56: (157, 163, 150, 128),
    57: (137, 149, 154, 146), 60: (159, 163, 162, 140), 62: (151, 164, 154, 144),
    64: (167, 171, 165, 146), 66: (131, 150, 157, 162),
    71: (159, 166, 153, 122), 72: (137, 124, 137, 144),
    73: (139, 151, 154, 145), 75: (145, 155, 144, 128),
    76: (143, 136, 149, 153), 79: (157, 164, 158, 147), 80: (128, 133, 145, 151),
    83: (151, 160, 159, 137), 84: (144, 155, 151, 157),
    87: (165, 172, 166, 136), 88: (130, 147, 150, 154),
    94: (167, 162, 147, 121), 95: (140, 147, 151, 139),
    96: (132, 155, 152, 140), 97: (150, 159, 158, 141),
    98: (131, 155, 161, 144), 99: (143, 154, 161, 152),
    100: (157, 151, 136, 111), 101: (126, 118, 113, 105), 102: (104, 96, 86, 72),
    103: (136, 154, 163, 169), 110: (169, 176, 163, 137),
    111: (145, 154, 162, 168), 112: (164, 169, 163, 149),
    113: (157, 164, 170, 174), 114: (169, 173, 166, 148), 115: (162, 171, 161, 134),
    116: (133, 102, 88, 64), 117: (140, 133, 144, 151),
    120: (142, 155, 152, 133), 121: (146, 156, 164, 154),
    124: (166, 170, 169, 142), 128: (151, 138, 147, 121),
    129: (117, 116, 133, 158), 133: (144, 118, 143, 160),
    135: (168, 175, 172, 146), 137: (147, 155, 143, 138),
    138: (142, 156, 164, 156), 144: (143, 153, 166, 173), 145: (149, 164, 173, 150),
    146: (145, 158, 164, 173), 147: (157, 173, 177, 158),
    151: (155, 163, 155, 127), 152: (132, 144, 152, 146), 159: (166, 172, 165, 140),
    164: (137, 150, 159, 148), 165: (131, 110, 98, 86),
    166: (132, 144, 154, 137), 167: (105, 80, 66, 47),
    168: (131, 123, 136, 139), 169: (137, 150, 146, 139), 171: (147, 153, 145, 125),
    172: (132, 121, 136, 141), 173: (134, 148, 147, 137),
    174: (145, 152, 150, 143), 175: (143, 155, 159, 150),
    177: (162, 170, 152, 124),
    178: (142, 152, 157, 162), 179: (160, 167, 163, 141),
    180: (134, 151, 155, 163), 181: (162, 169, 167, 147),
    182: (141, 157, 159, 164), 183: (162, 159, 137, 111),
    184: (121, 149, 161, 168), 185: (169, 171, 162, 144),
    186: (134, 151, 161, 167), 187: (162, 155, 136, 111),
    188: (82, 97, 91, 71, 146, 203, 229, 239, 245, 236, 222, 194, 162, 133, 105, 80),
    189: (80, 78, 75, 71), 190: (73, 71, 67, 62),
    191: (125, 138, 148, 141), 192: (144, 146, 153, 148), 196: (155, 164, 160, 139),
    197: (145, 163, 172, 157), 198: (139, 161, 170, 175),
    199: (174, 175, 160, 139), 200: (135, 119, 114, 108), 201: (111, 115, 125, 132),
}


def reprise(m):
    """Tempo and foreground for the second pass, relative to the first."""
    for end, pulse, shade in [(4, 5, 1), (6, 3, 4), (8, 2, 5), (10, 2, 4),
                              (12, 6, -3), (14, 7, 1), (18, 2, -2), (20, 3, 0),
                              (22, -4, -4), (24, -2, -1), (26, 3, 0), (29, 3, 3),
                              (32, 0, 2), (36, -3, -2), (42, 4, 2),
                              (46, 4, -3), (50, 1, 1), (52, 3, 3), (56, 3, 1),
                              (59, -3, -4), (62, -1, -2), (64, 2, 1)]:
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
    elif m in (10, 12, 112, 114, 35, 131):
        p = bpm+1, bpm+3, bpm-2, bpm-10
    elif m in (42, 62, 79, 91, 94, 137, 157, 196):
        p = bpm, bpm+1, bpm-2, bpm-11
    else:
        next_bpm = BASE[m+1][0] if m+1 not in PLAN else bpm-6
        p = bpm-2, bpm+2, bpm+3, round(.6*bpm+.4*next_bpm)
    if again:
        change, _ = reprise(m)
        # Carry more speed across the bar on the return, then make room
        # inside each turn. The bass takes over before the second ending.
        give = ((1, 3, 1, -2) if m in ROCKETS else (-2, 2, 3, 1) if m <= 20 else
                (2, -3, 1, -5) if m in TURNS else (0, 1, 3, -4) if m <= 42 else
                (3, 0, -3, -1) if m < 49 else (-3, 1, 2, 4) if m <= 56 else
                (-1, -2, 1, 4))
        p = [x + change + d for x, d in zip(p, give, strict=True)]
    return p


# Key weights in MIDI velocity units. Two deliberately partial corrections
# guided by the K-weighted first 100 ms of Atelier 0.6 at v62 and v102.
# Start at C#2 (29). Leave space for the naturally darker bass and for
# the unforced top of a singing octave. Never level the output waveform.
QUIET = (5, 5, 5, 4, 4, 3, 2, 5, 5, 4, 4, 2,
         -1, 0, 1, 1, 2, 2, -1, 1, 2, -1, 1, -1,
         -1, -3, -1, 1, 2, 4, 0, 0, 1, 0, 1, 2,
         2, -3, -2, 2, 0, 2, -2, 0, -1, -1, -1, 0,
         1, 6, 6, 5, 1, -5, 2, 2, 8, 2, 3, 3)
STRONG = (5, 5, 4, 4, 3, 2, 1, 5, 4, 5, 5, 3,
          -1, -1, 1, 2, 3, 3, 0, 1, 1, 0, 2, 0,
          -1, -3, 0, 3, 4, 5, -1, 0, -1, -1, 0, 0,
          0, -6, -5, 0, -3, 1, -5, -2, -2, -3, -3, -1,
          1, 6, 6, 5, -1, -8, -2, -2, 7, -1, 0, -1)


def voice_key(key, velocity):
    i = key - 29
    return round(velocity + between(velocity, (24, QUIET[i]*.66), (62, QUIET[i]), (102, STRONG[i])))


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


def detached(n):
    return "'" in n.mark or '`' in n.mark


def default_touch(n, chord, again):
    m, k, d = n.m, n.key, n.dur
    right = n.hand == 'R'
    low, high = k == min(chord), k == max(chord)
    strength = BASE[m][1]
    if again:
        strength += reprise(m)[1]
    # Pick a line inside each texture, then shade its partners in relation to it.
    role = 'cantus' if right and high else 'bass' if not right and low else 'inner'
    delay = (4 if right else -3) + (k-min(chord))*.35
    gate = .94 if d >= .75 else .88
    if '(' in n.mark:
        gate = 1.035
    if ')' in n.mark:
        gate = .79
    if detached(n):
        gate = .41 if '`' in n.mark else .54
    return role, strength, gate, delay


def play_ornament(n, chord, again):
    m, q = n.m, n.q
    f = gesture(m)
    _, v, _, _ = default_touch(n, chord, again)
    role = n.role
    v += n.vel + (3 if n.mark == 'grace' else -5)
    delay, gate = n.delay, .89
    if n.mark == 'grace':
        gate = .82 if n.delay < 0 else .88
    if f in (61, 62):
        # Let the grace pair climb out of the preceding harmony.
        v -= 5 if f == 61 else 2
    if m in (36, 132):
        v += between(q, (2, -3), (2.85, 5), (4, -8))
    return role, v, gate, delay


def climb(n, chord, again):
    m, q, k = n.m, n.q, n.key
    f = gesture(m)
    right = n.hand == 'R'
    high = k == max(chord)
    beat = int(q)
    staccato = detached(n)
    role, v, gate, delay = default_touch(n, chord, again)
    burst = m in ROCKETS and q >= 3
    if burst:
        # Strike and release, two distinct chords caught by one pedal.
        reply = 18 if f in (6, 7, 16) or m in (69, 70, 161) else 12
        v += 31 if q == 3 else reply
        if right and high:
            v -= {4: 2, 8: 4, 67: 3, 69: 4, 70: 6, 71: 5, 108: 4,
                  109: 6, 110: 6, 161: 7, 163: 9}.get(m, 0)
            if again and m in (6, 7, 8):
                v -= 3 if q == 3 else 1
        v -= 0 if role == 'cantus' else 10 if role == 'bass' else 16
        v -= 5 if not right else 4 if not high else 2 if m <= 6 else 1
        if not right and q > 3:
            v -= 5
        if q == 3:
            delay = (-7 if not right else .48*(k-min(chord))) + (2 if f in (2, 6) else 0)
            gate = .49 if high and right else .39
        else:
            delay = (-3 if not right else .31*(k-min(chord))) - (6 if again else 2)
            gate = .29 if f in (4, 8, 18) else .34
        if again:
            if right and high:
                v += (2 if m in (2, 16) else -4) if q == 3 else (-3 if m in (2, 6) else 4)
                delay += 4 if q == 3 else -2
            elif not right:
                v += 5 if q == 3 else 1
    elif q == 0 and m in (65, 66, 103, 160):
        v = {65: 86, 66: 91, 103: 94, 160: 97}[m] - (0 if role == 'cantus' else 6 if role == 'bass' else 15)
        gate = .60 if right else .43
    elif right:
        role = 'ascent'
        rush = m in ROCKETS
        # Withhold the tonal summit until the two wedges. A second
        # bass-led ascent is a closer response, not a second climax.
        v += between(q, (0, -7), (1.22, 1 if again else 4),
                     (1.72, -2 if rush else 1),
                     (3 if rush else 4, 14 if rush else 10))
        # Groups pass the thumb on the second sixteenth. Let the top
        # note lead through the crossing, without accenting the thumb.
        v += (5, -6, -2, 1)[int(q*4) % 4]
        delay = (3, 4, 1, -1)[int(q*4) % 4] - 1.35*q
        if not rush:
            delay += between(q, (0, 7 if m in (1, 15, 103) else 3), (1.8, -2), (4, 3))
            v += (3, -3, 2, 1)[beat] if again else (0, -1, 0, 2)[beat]
        if rush:
            delay += between(q, (0, 1), (1.45, -4 if again else -2),
                             (2.5, 1), (2.75, 6 if f == 8 else 3))
            if m in (4, 106, 69, 163) and q >= 2:
                v -= 4*(q-2)
        if f in (3, 5, 7, 8, 17) or m in (68, 70, 71, 162):
            delay += between(q, (0, 5), (.75, -1), (2, 2), (3.75, -2))
        if again:
            v += between(q, (0, -3), (1.3, -4), (3, 1))
            delay += (1, 3, 0, -1)[int(4*q) % 4]
        gate = .60 if staccato else .80 if ')' in n.mark else 1.09 if not again else 1.04
        if m in (7, 8, 70, 71, 109, 110) and q % 1 == 0:
            v += 4
        if f == 20:
            v += between(q, (0, -11), (1.75, -2), (3.75, -25)) - q*1.4
    else:
        role = 'bass' if q % 1 == 0 else 'pulse'
        v += (-5 if role == 'bass' else -14) + (4, -2, 1, -3)[beat]
        v += q*1.35
        if q % 1:
            v -= 5 if beat in (0, 2) else 3
        if q == 0:
            v += 6 if f in (3, 5, 7, 17, 19) or m in (68, 70, 162) else 2
        if again:
            v += (6 if role == 'bass' else 1) - .62*q
        if m in (7, 8, 70, 71, 109, 110):
            v += 4
        delay = (-5, -2, -4, -1)[beat] + (2 if q % 1 else 0)
        gate = (.43 if role == 'bass' else .32) + (.09 if again else 0)
        if q == 0:
            gate += .07
        if f in (3, 7) and q < 1:
            delay -= 2
        if f in (19, 20):
            gate += .11
        if m in (1, 3, 5, 15, 103, 105, 107):
            gate += .07 if role == 'bass' else .04
            if role == 'bass' and not again:
                v += 5 if q == 0 else 1
        if f == 20:
            v -= 9 + 2*q
    return role, v, gate, delay


def moving_octaves(n, chord, again):
    m, q, k, d = n.m, n.q, n.key, n.dur
    f = gesture(m)
    right = n.hand == 'R'
    high = k == max(chord)
    beat = int(q)
    staccato = detached(n)
    role, v, gate, delay = default_touch(n, chord, again)
    if q == 0 and f == 9:
        v += 6 if role == 'cantus' else -7
    elif not right and d > 1:
        role, v, gate = 'foundation', v-13, .97
    else:
        # Bring out the lower, moving strand against the reiterated high G#.
        line = f in (9, 11)
        v += between(q, (0, -8 if line else -2), (3 if line else 1, 6),
                     (4, 0 if line else -14))
        if right:
            role = 'pulse' if q % .5 else 'cantus'
            v -= 20 if role == 'pulse' else 2
            gate, delay = (.82, 1) if role == 'pulse' else (.98, -2)
            if role == 'pulse':
                v += (-1, 2, 3, 0)[beat] - (3 if again else 0)
        else:
            role = 'counter' if high else 'inner'
            v -= (8 if again else 11) if high else 16
            gate = .53 if staccato else .77 if ')' in n.mark else .99
        if f in (9, 11):
            delay += between(q, (0, 6), (1, 1), (2.5, -6), (3.75, -3))
            if not right and high:
                v += 5 if again else 3 if f == 11 else 1
        elif f in (10, 12):
            delay += between(q, (0, -2), (1.1, 5), (2.7, -3), (3.75, 5))
            if not right and high:
                v += 2 if q < 2 else 5
            if again:
                # Draw the answer forward out of the left hand.
                v += (-5, -2, 1, 4)[beat] if right else (5, 2, 0, -3)[beat]
        if f == 13:
            v += between(q, (0, -6), (2.9, 5), (3.75, -4)) - (4 if q % 1 else 0)
            if not right:
                gate = .75 if high else .59
            elif q % .5:
                v -= 3
            else:
                gate, delay = .92 if not staccato else .65, delay + 2
            if again:
                v -= (3, 7, 4, 0)[beat] if right else 1
                delay += (2, -3, -5, 6)[beat]
            elif not right:
                delay += (1, 0, 3, -2)[beat]
    return role, v, gate, delay


def dominant_pause(n, chord, again):
    m, q, k = n.m, n.q, n.key
    right = n.hand == 'R'
    low = k == min(chord)
    high = k == max(chord)
    role, v, gate, delay = default_touch(n, chord, again)
    v += (5 if q == 1 else -3) - (0 if high and right else 6)
    gate = .36 if q == 0 else (.92 if m == 116 else .93)
    delay = (-8 if not right else 6) + .5*(k-min(chord))
    if q == 1:
        v += 5 if low else -1
        delay += 13 if m == 116 else 7
        gate += .01 if low else -.015
    return role, v, gate, delay


def singing_theme(n, chord, again):
    m, q, k, d = n.m, n.q, n.key, n.dur
    f = gesture(m)
    right = n.hand == 'R'
    low = k == min(chord)
    high = k == max(chord)
    beat = int(q)
    staccato = detached(n)
    role, v, gate, delay = default_touch(n, chord, again)
    strength = v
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
            v += 6 if q else 1
        if m in (84, 86, 87):
            # sf is on the staccato eighth. The following slur
            # must retain motion, especially on descending to F#1.
            v -= (7, 11, 13, 9)[int(q*2) % 4]
            if m == 87:
                v -= 2 if q < 2 else 0
        if m in (176, 177) and high:
            v -= 4 if q % 2 == 1 else 2
        if m in (80, 172) and q == 0:
            v += 21 if m == 80 else 17
        if f in (25, 26, 27, 28):
            v += (-3, 4, 1, 4, 0, -1, 5, -5)[int(2*q)]
            if high and q % 1 == .5:
                v += (6, 2, 5, 0)[beat] if f in (25, 27) else (1, 5, 2, 0)[beat]
        if 29 <= f <= 32:
            v += 10 if 'sf' in n.mark else -8
        if m in (84, 86, 87, 176, 177):
            v += (12, -4, 4, -8)[int(q*2) % 4]
        if inverted:
            # The tenor arrives from the upper note of the figure.
            # Leave the next note to the right hand as a reply.
            v += (4 if m < 84 or m >= 168 else 0) if high else -1
            if 76 <= m <= 78 and q == 3:
                v += 3
            if m >= 168 and not q:
                v -= 3
            if m in (77, 78, 79, 81, 82, 83):
                v -= 5 if q == 3 else 2 if d < 1 else 0
                if m == 79 and q < 2:
                    v -= 4
        elif f <= 24 or m in (72, 73, 74, 75, 172, 173, 174, 175):
            if high:
                v += 4 if d >= 1 else 2
                if m == 117 or m == 172:
                    v += (3 if m == 117 else -12) if q == 1 else 0
                if q == 3:
                    v += 4 if f in (22, 24) else -2
                if q == 1 and d == 2:
                    v += 3 if m in (21, 72, 117) else 0
            elif m >= 172 and low:
                v += 4 if q else 1
        if again and high and f <= 28:
            v += (3 if q <= 1 else -3) if f in (21, 23, 27) else 1
        if f in (29, 31):
            v += (2 if q else 0) if high else (3 if not q else -2)
            if again:
                v += (3 if high else -2) if f == 29 else (-4 if high else 6)
        if 25 <= f <= 28 and not high:
            v += (0, 2, 5, 1)[beat] if f in (26, 28) else -1
        delay = (10 if d >= .75 else 0) + (3 if high else -3)
        if d >= .75:
            delay += 6 if q == 1 else -5
            if again or m in (117, 172):
                delay += 5 if q == 1 else -2
        if inverted:
            delay -= 1 if 76 <= m <= 79 else 6 if q == 0 else 2
        if 25 <= f <= 28:
            delay += (4, 0, -4, 2)[beat] + (2 if q == beat else -2)
        if 'sf' in n.mark:
            delay = (4 if high else -1) + (5 if q == 2 else 0)
        if q == 3 and m in TURNS:
            delay += 10
        if q == 3.75:
            delay, gate = -4, .76
        if n.delay:
            delay = n.delay
        if d >= 1 and not staccato:
            gate = .96 if ')' in n.mark else 1.018
        if ')' in n.mark and d >= 1.5:
            gate = .92
        if f in (30, 32) and q == 0:
            role, delay, gate = 'inner', -6, .86
            v -= 6
        if 25 <= f <= 28 and not staccato:
            gate = (1.01 if high else .84) - (.21 if ')' in n.mark else 0)
        if q == 3.75:
            v -= 4
        if q == 1 and d == 2 and high and not staccato:
            gate = .992
        if m in (84, 86, 87):
            if not staccato:
                gate = 1.01 if '(' in n.mark else .80 if ')' in n.mark else .98
            delay += (-1, 5, 3, -4)[int(q*2) % 4]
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
        if 29 <= f <= 32 or 84 <= m <= 87 or m in (176, 177):
            v += 3
        if 25 <= f <= 28 and not i:
            v += 2 if q in (0, 2) else -1
        if q == 0 and m in (72, 80):
            v += 16
        if m in TURNS:
            v += between(q, (0, 0), (2, -2), (3.1, 4), (4, 0))
        if 172 <= m <= 177:
            v += (2, -3, 0, -1)[beat] + 1.5*q - 2
        # Keep the broken chords in the same breath as the long note.
        # The chord change (and the leap to it) shapes the bass.
        if q == 0 and f in (21, 23, 25, 27, 29, 31):
            v += 3
        if f <= 24 and q >= 1:
            v -= 5 if i else 2
        if inverted:
            v -= 3 if m < 84 and not i else 2 if i else 0
            if 76 <= m <= 79:
                v += (3, 5, 3, 4)[i] if m != 79 else (2, 2, 2, 1)[i]
        if f in (29, 30, 31, 32) and not i:
            v += (2 if q in (0, 2) else -2) + (2 if again else 0)
        if m >= 117 and not inverted and i:
            v -= 3 if m <= 128 else 1
        v += between(q, (0, 0), (1.2, 2), (2.5, -1), (3.3, 2), (4, -2))
        gate = (.93, .86, .92, .81)[i]
        delay = (-3, 0, 2, -2)[i] + (3 if inverted else 0)
        delay += between(q, (0, -2), (.9, 4), (1.8, 0), (2.7, -5), (3.75, 1))
        if again:
            delay += (2, 2, 1, -1)[i] if beat < 2 else (-3, 0, -1, 1)[i]
    return role, v, gate, delay


def outburst(n, chord, again):
    m, q, k, d = n.m, n.q, n.key, n.dur
    f = gesture(m)
    right = n.hand == 'R'
    low = k == min(chord)
    high = k == max(chord)
    role, v, gate, delay = default_touch(n, chord, again)
    crash = (f == 33 and q == 0) or (f == 37 and q == 1)
    if crash:
        v = (101 if right and high else 90 if role == 'bass' else 76) + (2 if m > 100 else 0)
        delay = (-8 if not right else 0) + (k-min(chord))*.61
        gate = (.97 if high else .80) if right else (.88 if low else .73)
        if m > 100 and low:
            v += 4
        if f == 37:
            delay += 7
        if again:
            v += (-4 if right else 5) if f == 33 else (3 if right else -3)
            delay += 6 if right and f == 33 else 0
    elif f == 37 and q == 0:
        v -= 0 if right else 14
        gate = .57
    else:
        if f in (33, 37):
            v = (48 if f == 33 else 44) + (7 if f == 33 else 6)*(q-2.25)
        elif f in (35, 39, 40) or m in (131, 134, 135):
            v += between(q, (0, -8), (2.5, 5), (4, -13 if f == 35 else 8))
        if right:
            role = 'ascent'
            v += (4, -6, -2, 1)[int(q*4) % 4] + (2 if again else 0)
            gate, delay = 1.06, (2, 1, -1, -2)[int(q*4) % 4]
            if f in (33, 37):
                delay += between(q, (2.25, 11), (3.1, 1), (3.75, -4))
            elif f in (34, 38, 39) or m == 134:
                v += between(q, (0, 0), (1.55, -4), (2.8, 3), (3.9, 0))
                delay += between(q, (0, 5), (1.2, -5), (2.1, 3), (3.8, -3))
            elif f in (35, 40) or m == 135:
                delay += between(q, (0, 4), (2, -6), (3.6, 2))
                if q > 2:
                    v -= 4 if f == 35 else 1
        else:
            v -= 8 if low else 16
            gate = .43 if d == 1 else .58
            delay = -5 + (k-min(chord))*.4
    return role, v, gate, delay


def octave_answer(n, chord, again):
    q, k = n.q, n.key
    right = n.hand == 'R'
    high = k == max(chord)
    beat = int(q)
    role, v, gate, delay = default_touch(n, chord, again)
    if right:
        v += (8 if 'sf' in n.mark else 3) - (0 if high else 9)
        gate = .94 if high else .86
        delay += 4 if 'sf' in n.mark else -2
    else:
        i = int(q*4) % 4
        v -= (11, 26, 20, 30)[i]
        if beat % 2:
            v -= 3
        gate = .86
        delay += (0, 3, 2, -1)[i]
        role = 'bass' if not i else 'figures'
    return role, v, gate, delay


def repeated_chords(n, chord, again):
    m, q, k = n.m, n.q, n.key
    f = gesture(m)
    right = n.hand == 'R'
    low = k == min(chord)
    high = k == max(chord)
    beat = int(q)
    staccato = detached(n)
    role, v, gate, delay = default_touch(n, chord, again)
    # The melody changes hands twice here. On the octave repetitions
    # let the two hands converge before separating for the next reply.
    i = int(q*2)
    if f in (47, 48, 53, 54, 55, 56):
        if f == 53 and not q:
            v += 21
        if f == 55:
            v += 4*q
        elif f == 56:
            v -= max(0, q-(1.5 if m == 151 else 2.5))*15
        singing = right == (f in (47, 48, 53, 54))
        v += (1, -3, 6, -7)[i % 4] - (0 if high else 11)
        if not singing:
            v -= 5 if low else 9
        if singing and high:
            v += 3 if q < 2 else 5
        if f in (55, 56):
            # Hand off the last note beneath the slur, then
            # bring out the new bass a half-beat later.
            if right:
                v += (0, 4, 5, 4)[i % 4] if high else -2
            else:
                v -= (1, 5, 3, 2)[i % 4] + (3 if not high else 0)
                if high and i % 4:
                    role = 'tenor'
            if m in (150, 151):
                v += (0, -3, -2, 1, 0, 0, 2, 0)[i] if m == 150 else (0, 0, -2, -5, -2, -3, -2, 1)[i]
                delay += (-4, 3, 6, -3)[i % 4] if not right else (0, -3, -1, 1)[i % 4]
        elif m in (148, 149):
            v += (1, -1, 4, 1, 0, -2, 1, -3)[i] if high and right else -1
            delay += (-3, -2, 2, 5, -2, -3, 5, 1)[i]
        gate = (.54, .45, .95, .56)[i % 4]
        # The pairs under a single slur always belong together.
        if '(' in n.mark:
            gate = 1.02 if high else .88
        if ')' in n.mark:
            gate = .56
        if staccato and '(' in n.mark:
            gate = .64 if high else .51
        delay += (2, -3, 7 if singing else 2, -3)[i % 4]
        if q >= 2:
            delay -= 3 if f in (47, 53, 55) else -1
    else:
        # The piano at 51 follows the downbeat. The crescendi on the
        # return at 144 and 146 start later than the first two.
        if f in (49, 51):
            start = 2 if m >= 144 else .5 if f == 49 else 1
            if not i and (f == 51 or m == 144):
                v += 26 if f == 51 else 16
            elif f == 49:
                v += between(q, (0, -2), (start, 0), (3, 24), (3.5, 22))
            else:
                v += between(q, (.5, -4), (start, -2), (2.75, 19), (3.5, 31))
            if again and i:
                v += (-3 if right else 3) if f == 49 else (3 if right else -2)
        elif f in (50, 52):
            v += between(q, (0, -5), (.5, 6), (2.5, -4 if f == 50 else 0), (4, -10))
            if i:
                v -= 4 if not high else 1
                if i >= 5 and f == 52:
                    v += 5
        elif f == 43 and not q:
            v += 24
        elif f == 45 and .5 <= q <= 2.5:
            v += 3*(q-1.8)
        outward = f in (43, 45, 49, 51)
        # Shape each group as a unit, with moving inner parts
        # at the end. Release the middle first so repetitions stay clear.
        v += ((3, 1, -3, -1, 3, 0, 4, -3) if outward else
              (1, 4, -1, -3, 2, -2, 2, -4))[i]
        if right and high:
            v += 3 if f not in (50, 52) else -2
            if f in (49, 51):
                v += (1, 2, 1, 2, 2, 3, 3, 0)[i] if f == 49 else (2, 0, -1, -2, 1, 4, 5, -2)[i]
            elif f in (50, 52):
                v += ((3, -1, -2, 0, 0, 0, 3, 2) if f == 50 else
                      (4, 1, -3, -2, -1, -4, -1, 1))[i]
                if i in (1, 4) and m < 138:
                    v -= 2  # E6 projects over the lower octave
            if f in (43, 44, 45, 46):
                v += (0, 2, -1, 0, 1, -2, 3, -2)[i]
            gate = (.61 if staccato else .82) + (.04, .08, .02, -.035)[i % 4]
        elif not right and low:
            v -= 8 if i in (0, 1, 6) else 11
            if again or m >= 138:
                v += 3 if outward else 1
            gate = (.47 if staccato else .62) + (.025, -.06, .05, -.02)[i % 4]
        else:
            v -= 18 if right else 17
            if f in (49, 50, 51, 52):
                v -= 7 if i in (1, 2, 3, 4, 5) else 3
                if right and low and q >= 2.5:
                    v += 4 if f == 50 or f == 52 else 1
            if q >= 3:
                v += 10 if f in (44, 46) else 6
            gate = .42 if staccato else .56
        if f in (50, 52):
            # Chords move from the bass in 50, from the top in 52.
            if right:
                gate += (.08 if high else -.06) if i < 6 else 0
            elif low:
                v -= (2, 3, 6, 5, 6, 4, 1, 2)[i] if f == 50 else (1, 5, 7, 7, 4, 2, 1, 0)[i]
        elif f in (49, 51) and not right and low and i:
            v -= 4 if i < 5 else 2
        if again and 43 <= f <= 46:
            v += (4, 3, 2, 0)[beat] if right == (f in (44, 45)) else (-4, -3, 1, 3)[beat]
            delay += (4, 3, -2, -3)[beat] if right else (-4, -2, 0, 3)[beat]
        if i == 7:
            gate -= .10
        if 43 <= f <= 46:
            gate -= .024 if i in (2, 3, 5, 7) else 0
            v += (0, 0, -1, -1, 1, -2, 1, -1)[i]
            if f in (44, 46) and high and not right:
                v += 4 if i in (0, 1, 4, 6) else 0
        if f in (49, 51) and i in (5, 6):
            v -= 3 if f == 49 else 1
        if f in (50, 52) and q == .5:
            v += 1 if not right else 2
        delay = (-4 if not right else 1) + (k-min(chord))*.44
        if f in (49, 50):
            delay += ((6, 5, 3, -1, -4, -6, -4, 0) if outward else
                      (-3, 8, 6, 2, 0, -3, -1, 3))[i]
        elif f in (51, 52):
            delay += ((1, 11, 7, 3, -2, -8, -7, -6) if outward else
                      (-2, 7, 2, -1, -4, -6, -4, -1))[i]
        else:
            delay += ((3, 1, -3, -1, 1, -3, -6, -3) if outward else
                      (-1, 5, 2, -1, -3, -5, -2, 2))[i]
        if right:
            delay += (2, 5, 0, -1, 3, -2, 2, -4)[i] + (2 if high else -1)
            if f == 52 and high:
                delay -= (4, 8, 6, 7, 6, 7, 4, 1)[i]
            if f in (50, 52) and high:
                v += (0, 0, 1, 2, 2, 1, 2, 0)[i]
        elif again:
            delay -= 2 if i in (0, 4, 6) else 0
    return role, v, gate, delay


def closing_theme(n, chord, again):
    m, q, k, d = n.m, n.q, n.key, n.dur
    f = gesture(m)
    right = n.hand == 'R'
    low = k == min(chord)
    high = k == max(chord)
    beat = int(q)
    staccato = detached(n)
    role, v, gate, delay = default_touch(n, chord, again)
    if f >= 63:
        v += 3.9*q-5 if f == 63 else 3.7*q-11
        v += (4, -1, 0, -4)[int(4*q) % 4]
        if not right or not high:
            v -= 10
        v += between(q, (0, -3), (1.8, 2), (3.8, 4 if m != 159 else 7))
        if again and not right:
            v += 3 if q < 2 else -2
        role = 'ascent' if right and high else 'pulse'
        gate = .91 if right else .76
        if not right:
            v -= 3 if q % 1 else 0
        delay += (2, 0, 1, -2)[int(q*4)%4]
    elif right:
        v += (13 if d >= 2 else 6) - (0 if high else 14)
        if f in (57, 59) and high:
            v += 3 if q == 3 else 1
        if f in (58, 60):
            v += (-4, 2, 5, -5)[beat] if f == 58 else (-4, 5, 1, -6)[beat]
        if f in (61, 62):
            v += (2 if f == 61 else -1) - (3 if q == 2 else 0)
            if m >= 195:
                v += 3*q if m == 196 else -3
        if q == 3.75:
            v -= 8
        gate = (.50 if f == 58 else .57) if staccato else .98 if d >= 2 else .84
        delay = 12 if d >= 2 else 3 if high else -3
        if staccato:
            delay += (0, 5, 1, -4)[beat]
        if m == 191 and not q:
            v -= 13
            delay = 7
        if again:
            if f in (58, 60):
                v += (-2, 3, -5, -1)[beat] if f == 58 else (0, -6, 4, -3)[beat]
                delay += (3, -5, -1, 8)[beat]
            if f in (61, 62) and high:
                v -= 4 if q == 2 and f == 62 else 1
                delay += 7 if q == 0 else -5
        if f in (58, 60) and q >= 1:
            # The upper note completes the ninth. Let the thumb
            # release into each next attack underneath the slur.
            delay += 4 if high else -5 if low else 0
            gate += (.11, .07, -.02)[beat-1] if high else -.06
            v += 2 if high else -2
        if q == 3.75:
            delay += 5 if again else -3
    else:
        i = int(4*q) % 4
        role = 'bass' if not i else 'figures'
        v -= (10, 22, 18, 23)[i]
        v += (2, -1, 1, -2)[beat]
        if f in (57, 59):
            v += between(q, (0, 1), (1.6, 4 if f == 57 else 2), (3, -2))
        if m >= 152:
            v -= 2 if i == 2 else 1 if i else 0
        if m >= 191:
            v += between(q, (0, 0), (2, 1), (3.75, 3 if f in (60, 62) else -1))
        v -= 2 if i else 3
        if m == 191:
            v -= between(q, (0, 8), (1.9, 4), (3.25, 0))
        gate, delay = (.92, .84, .92, .83)[i], (-4, 1, 0, -1)[i]
        delay += between(q, (0, 1), (1.5, -5 if f % 2 else 3), (3, 1), (4, 3))
    return role, v, gate, delay


def dominant_tremolo(n, chord, again):
    m, q, k, d = n.m, n.q, n.key, n.dur
    right = n.hand == 'R'
    low = k == min(chord)
    high = k == max(chord)
    role, v, gate, delay = default_touch(n, chord, again)
    if 88 <= m <= 100:
        if m in (89, 95, 97, 99):
            v += between(q, (0, -3), (1.45, 0), (3.6, 16 if m == 97 else 12))
        elif m in (90, 96, 98, 100):
            v -= 5.8*q if m == 100 else 4.25*q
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
            if 95 <= m < 100 and q == 0 and high:
                v += 5 if m in (96, 98) else 2
            if m in (89, 90, 91) and not high:
                v += 5 if q == 2 else 2
            if 95 <= m <= 100:
                delay += (6 if m in (95, 99) else -3) + (4 if q == 2 else -1)
                if not high and m in (97, 98):
                    v += 5 if low else 2
                if m == 100 and q >= 2:
                    v -= 4*q-5
            if n.delay:
                delay = n.delay
        else:
            role = 'tremolo'
            v = .58*v + 4 + (4, -2, 1, -4)[int(q*4) % 4]
            if q == 0 and m == 88:
                v += 22
            if m >= 95 and q % .5:
                v -= 6
            gate, delay = .72, (-3, 1, -2, 0)[int(q*4) % 4]
            if m in (92, 93, 94, 97, 98):
                v += 3 if q % 1 == 0 else 1
            if m == 100:
                v += 5 if q == 2 else -5 if q > 2.5 else 0
                gate -= .08 if q >= 3 else 0
            delay += between(q, (0, 0), (1.3, -2), (2, -4), (3.8, 3 if m % 2 else -1))
    elif m in (101, 102):
        v += 4 if role == 'cantus' else 3 if k < 37 else -8 if high else -13
        delay = (k-min(chord))*.73 + (8 if right else -7)
        gate = (.99 if high else .95) if m == 101 else (.91 if low else .86)
    return role, v, gate, delay


def diminished_roll(n, chord, again):
    m, q, k = n.m, n.q, n.key
    right = n.hand == 'R'
    low = k == min(chord)
    role, v, gate, delay = default_touch(n, chord, again)
    role = 'roll' if n.mark == 'roll' else role
    if m in (164, 166):
        if role == 'roll':
            # Each hand spans one diminished seventh plus its octave.
            # The thumb lands a little later, the crossing hand takes
            # its cue from the high note, not from a metronomic grid.
            leaf = round((q - .5) * 8) % 8
            if leaf <= 4:
                delay = (3, 2, -1, -3, 0)[leaf] if right else (-2, 0, 1, 1, 4)[leaf]
                v += (0, -5, -1, 1, 5)[leaf]
            v += between(q, (.5, -10), (1.5, -3), (2.5, -6), (3.5, 1), (4, 5))
            if not right:
                v -= 4
            gate = .92 if q < 3 else .87
        else:
            v += 3
            gate, delay = .86, -5
    else:
        if right:
            v += (12 if q == 1 else -4) - (1-q)*18
            delay = 6 if q == 1 else 3 - 9*q
        else:
            v -= 1 if low else 11
            delay = -8 + (k-min(chord))*.63
        if right and q == 1:
            v -= 7 if m == 165 else 6
        gate = (.87 if m == 165 else .835) - (.036 if not right and not low else 0)
    return role, v, gate, delay


def triplets_and_scale(n, chord, again):
    m, q, k, d = n.m, n.q, n.key, n.dur
    right = n.hand == 'R'
    low = k == min(chord)
    role, v, gate, delay = default_touch(n, chord, again)
    if not right and d == 8:
        # The changing foundation tells us where the two-bar waves go.
        role = 'foundation'
        v -= 1 if low else 14
        if m == 180:
            v += 3
        gate = .98 if low else .93
        delay -= 4
    else:
        role = 'ascent'
        if m in (178, 180, 182, 184):
            # Draw back on the descent. The first and second triplets
            # share one impulse. Only the tonic return reaches ff.
            v += between(q, (0, 10 if m == 184 else 8), (.67, 1), (1.66, -6),
                         (2, 0), (2.67, -5), (3.75, -9))
            if m in (178, 180):
                v += between(q, (0, 6 if m == 178 else 7), (.34, 0), (1, 5),
                             (2, 4), (2.7, 3), (3.9, 0))
            delay = between(q, (0, 8 if m in (180, 184) else 5), (.34, 11),
                            (1.25, -2), (1.8, -4), (2, 3), (3.7, -4))
        elif m in (179, 181, 183, 185):
            if m == 185:
                v += between(q, (0, 2), (1.2, 0), (2, -7), (3.8, -16))
            else:
                v += between(q, (0, 1), (1.25, -4), (2.1, 1), (3.25, 11),
                             (3.88, 4 if m != 183 else 7))
            if m in (179, 181):
                v += between(q, (0, -3), (1.7, -1), (2.6, 6), (3, 10), (3.5, 1), (4, 0))
            delay = between(q, (0, 2), (1.3, 6), (2.5, -5), (3.15, -7), (3.9, 4))
        else:
            # One chromatic sweep across the hand change at middle C.
            step = q + (4 if m == 187 else 0)
            v = between(step, (0, 70), (1.5, 62), (3.7, 75),
                        (5, 71), (6.55, 86), (7.84, 94))
            delay = between(step, (0, 7), (1.8, -3), (3.85, -6),
                            (4.25, 1), (6.4, -5), (7.85, 4))
        if m <= 185:
            v += 2 if q % 1 == 0 else -2 if ')' in n.mark else 0
            if m in (182, 184):
                v -= between(q, (0, 4 if m == 182 else 5), (.34, 12), (1, 6), (2, 2), (3.7, 6))
            if m == 183 and q > 3:
                v -= (q-3)*5
                delay += (q-3)*8
        delay += 1 if q % 1 == 0 else -1 if q % 1 > .6 else 0
        gate = .86 if ')' in n.mark else 1.055
    return role, v, gate, delay


def cadenza(n, chord, again):
    q, k = n.q, n.key
    low = k == min(chord)
    role, v, gate, delay = default_touch(n, chord, again)
    if q == 0:
        v -= 2 if low else 10
        delay = -8 + .85*(k-min(chord))
        gate = .962 if low else .93
    else:
        role = 'cadenza'
        v = between(q, (4, 70), (5.5, 55), (6, 61), (7.75, 55), (8.1, 63),
                    (10, 57), (11.6, 53), (12.6, 47), (13, 54), (14, 43), (15, 34))
        delay = between(q, (4, 4), (4.33, 12), (6.5, -6), (8, -2), (9.8, 7),
                        (11.5, -12), (13, 2), (14, 16), (15, 34))
        gate = 1.035 if q < 13 else (.49, .44, .40)[int(q)-13]
    return role, v, gate, delay


def adagio(n, chord, again):
    m = n.m
    right = n.hand == 'R'
    # Split the octave between hands. The lower note leads the G.
    # Let G# emerge in the upper voice as the previous G dies away.
    role = 'inner' if right else 'bass'
    if m == 189:
        v, delay, gate = (54, 9, .965) if right else (58, -7, .994)
    else:
        v, delay, gate = (49, -4, .977) if right else (49, 4, .938)
    return role, v, gate, delay


def finale(n, chord, again):
    m, q, k = n.m, n.q, n.key
    right = n.hand == 'R'
    low = k == min(chord)
    role, v, gate, delay = default_touch(n, chord, again)
    if m <= 199:
        role = 'ascent' if right else 'counter'
        v += (3, -6, -2, 1)[int(q*4) % 4]
        if m == 197:
            v += between(q, (0, -4), (1.5, 1), (3, 7), (3.75, 10))
        elif m == 198:
            v += between(q, (0, 5), (.75, -4), (2, -6), (3.8, -12))
        else:
            v += between(q, (0, -3), (1.7, -10), (3.55, 0))
        if m == 198:
            v -= between(q, (0, 7), (.5, 12), (1, 6), (2.25, 8), (3.7, 3))
        if m == 197 and q > 2.5:
            v -= (q-2.5)*4
        if not right:
            v -= 10 if low else 18
            if m == 199:
                v += 5
        gate = 1.04 if right else .98
        delay = (1 if right else -3) + (1 if q % 1 == 0 else -1)
        delay += between(q, (0, 4), (1, -2), (2.5, -6), (3.75, 0 if m == 199 else -3))
    else:
        v += 10 if m == 200 and q == 2 else 8 if m == 201 else 0
        v -= 0 if role == 'cantus' else 4 if role == 'bass' else 15
        gate = .66 if m == 200 and q == 0 else .44 if m == 200 else .55
        if role == 'inner':
            gate -= .08
        delay = (-7 if not right else 1) + (k-min(chord))*(.46 if m == 200 else .65)
        if m == 201:
            delay += 16
    return role, v, gate, delay


def shape(n, chord, again):
    """Apply the phrasing for this texture, then the keyboard voicing."""
    m, f = n.m, gesture(n.m)
    if n.role == 'ornament':
        play = play_ornament
    elif f <= 8 or 15 <= f <= 20 or 65 <= m <= 71 or 160 <= m <= 163:
        play = climb
    elif 9 <= f <= 13:
        play = moving_octaves
    elif f == 14:
        play = dominant_pause
    elif (21 <= f <= 32 or f == 36 or 72 <= m <= 87 or 168 <= m <= 177):
        play = singing_theme
    elif 33 <= f <= 40 or m == 135:
        play = outburst
    elif f in (41, 42):
        play = octave_answer
    elif 43 <= f <= 56:
        play = repeated_chords
    elif 57 <= f <= 64:
        play = closing_theme
    elif 88 <= m <= 102:
        play = dominant_tremolo
    elif 164 <= m <= 167:
        play = diminished_roll
    elif 178 <= m <= 187:
        play = triplets_and_scale
    elif m == 188:
        play = cadenza
    elif m in (189, 190):
        play = adagio
    elif m >= 197:
        play = finale
    else:
        raise ValueError(n)
    n.role, v, n.gate, delay = play(n, chord, again)
    n.vel = voice_key(n.key, v)
    n.delay = round(delay, 1)
    assert 0 < n.vel <= 127, n


def pedal(m, again):
    """CC64 curves in 32nds of a quarter. Return to zero between harmonies."""
    f = gesture(m)
    strokes = []

    def catch(start, end, depth, fade=10, opening=6):
        # The CC sweeps use a 1/32-quarter grid, including fractional returns.
        a, b = round(start*32), round(end*32)
        peak = min(a+opening, b-4)
        back = max(peak, b-fade)
        strokes.extend([(a, 0), (peak, depth), (back, depth), (b, 0)])
        assert a < peak <= back < b

    if m in ROCKETS:
        # Con sordino during the climb. Lift the dampers for the two
        # wedges, bringing them close to the strings after the first.
        summit = m in (8, 18, 71, 110, 163)
        depth = 105 if summit else 98 if m % 2 == 0 else 94
        strokes += [(96, 0), (101, depth), (105, depth),
                    (110, 61 if again else 69), (116, 88 if summit else 79),
                    (122 if again else 124, 36), (128, 0)]
    elif 21 <= f <= 28 or 72 <= m <= 83 or 168 <= m <= 177:
        # Follow the singer. On the inversion the tenor must carry
        # through changes in the upper figuration without doubling it.
        depth = (60 if 80 <= m <= 83 or 168 <= m <= 171 else 65 if 76 <= m <= 79
                 else 70 if 117 <= m <= 124 or m >= 172 else 76)
        if again:
            depth += 5 if m <= 24 else -6
        if m in TURNS or m == 79:
            catch(.08, .95, depth-18)
            catch(1.02, 2.48, depth-2, 12)
            catch(2.58, 3.76, depth+2, 14)
        elif f in (21, 72, 76, 80, 168, 172):
            strokes += [(1, 0), (9, depth-13), (26, depth-21),
                        (40, depth+7), (65, depth+4), (97, 0)]
            catch(3.09, 3.75, depth-11)
        else:
            catch(.48, 1.94, depth-6)
            catch(2.04, 3.56, depth-12)
    elif 29 <= f <= 32:
        if f % 2:
            catch(.03, 1.9, 76 if again else 81)
            catch(2.04, 3.89, 73 if m > 100 else 79)
        else:
            catch(.01, .91, 54)
            catch(1, 2.68, 68 if f == 30 else 72, 13)
            catch(2.96, 3.87, 56)
    elif f in (33, 37):
        # Leave the p sixteenths outside the resonance of the ff blow.
        catch(0 if f == 33 else 1, 2.09, 104 if m == 129 else 100, 16)
        catch(2.44, 3.86, 49)
    elif f in (34, 35, 38, 39, 40) or m == 135:
        catch(.10, 1.94, 63 if f in (34, 38) else 58)
        if f != 40 and m != 135:
            catch(2.08, 3.96, 54 if f == 35 else 61)
    elif f in (36, 41, 42):
        catch(.04, 1.92, 69 if f == 36 else 77)
        catch(2.05, 3.86, 53 if f == 36 else 68)
    elif f in (43, 44, 45, 46, 49, 50, 51, 52):
        # A small return as the bass withdraws, a full return for
        # the contrary motion. Let the two crescendi gather separately.
        depth = {43: 64, 44: 67, 45: 57, 46: 66,
                 49: 72, 50: 73, 51: 79, 52: 68}[f]
        depth += -6 if m >= 138 else -3 if again else 0
        if f in (44, 46, 50, 52):
            catch(0, .45, depth-15, 5, 4)
            strokes += [(16, 0), (23, depth), (41, depth-3), (54, 41),
                        (69, depth-5), (78, depth-5), (94, 0)]
        else:
            lift = 57 if f == 51 or m in (144, 146) else 45
            strokes += [(1, 0), (7, depth-7), (26, 38), (lift, depth-12),
                        (73, depth), (94, 0)]
    elif f in (47, 48, 53, 54, 55, 56):
        for b in (0, 2):
            catch(b+.95, b+1.82, 46 if f < 55 else 53)
    elif 57 <= f <= 62:
        depth = 78 if m <= 62 else 67 if m < 191 else 71
        if again:
            depth -= 4
        if f in (58, 60):
            catch(.06, .88, depth-20)
            for b in (1, 2, 3):
                catch(b+.04, b+.89, depth-(19 if b == 2 else 25))
        elif f in (61, 62):
            catch(.01, 1.93, depth+1 if f == 61 else depth-4)
            catch(2.02, 3.87, depth-5)
        else:
            strokes += [(1, 0), (7, depth+4), (32, depth), (53, depth-22),
                        (67, depth-7), (91, 0)]
            catch(3.04, 3.83, depth-14)
    elif f in (63, 64):
        catch(.12, 1.88, 51)
        catch(2.07, 3.83, 45)
    elif 84 <= m <= 87:
        catch(.37, 1.65, 53)
        catch(2.35, 3.57, 48)
    elif 88 <= m <= 91:
        catch(.08, 1.91, 53 if m != 88 else 46)
        catch(2.09, 2.94, 47)
    elif 95 <= m <= 100:
        catch(.05, 1.82, 50 if m % 2 else 58)
        catch(2.08, 3.76, 53 if m == 100 else 46)
    elif m in (101, 102):
        catch(.07, 3.95 if m == 101 else 3.64, 84 if m == 101 else 73, 23)
    elif m in (164, 166):
        # Diminished-seventh rolls. The second pause is longer. Keep
        # the bass until the top answers and ease the dampers back.
        strokes += [(0, 0), (7, 103), (161, 103), (198, 97), (220, 89),
                    (232 if m == 164 else 228, 74), (247 if m == 164 else 245, 0)]
    elif m in (178, 180, 182, 184):
        depth = {178: 73, 180: 69, 182: 64, 184: 83}[m]
        strokes += [(1, 0), (8, depth+7), (62, depth), (91, depth-14), (125, 0),
                    (133, 0), (145, depth-22), (183, depth-7), (210, depth),
                    (228, depth-9), (250, 0)]
    elif m == 188:
        strokes += [(0, 0), (6, 87), (19, 80), (36, 54), (57, 45),
                    (83, 57), (101, 51), (123, 0)]
        catch(4.09, 6.92, 51)
        catch(7.15, 9.89, 46)
        catch(10.08, 12.5, 43)
    elif m in (189, 190):
        # Fingers hold the octave. Expose the aftersound without
        # carrying G into G# or G# into the bass of Tempo I.
        strokes += [(2, 0), (12, 97 if m == 189 else 92), (66, 87),
                    (100, 76), (116, 63), (126 if m == 189 else 123, 0)]
    elif m in (197, 198, 199):
        catch(.04, 3.9 if m != 199 else 3.58, {197: 79, 198: 83, 199: 61}[m], 16)
    elif m == 200:
        catch(0, .86, 68)
        strokes += [(64, 0), (70, 102), (81, 93), (91, 68), (100, 0)]
    elif m == 201:
        strokes += [(0, 0), (6, 106), (29, 102), (50, 94), (64, 76), (84, 0)]
    return strokes


# Only colour changes at structural boundaries. Not an interpretation of
# Beethoven's "con sordino" (which refers to the dampers).
SOFT = {
    21: [(-.5, 0), (.48, 26), (10.5, 19), (15.4, 0)],
    49: [(2, 0), (4.32, 27), (5, 32), (7.93, 0), (10.8, 0), (12.3, 22), (15.7, 0)],
    57: [(-.5, 0), (.35, 37), (10.5, 34), (22, 0)],
    76: [(-.5, 0), (1.25, 19), (11, 13), (15.7, 0)],
    100: [(2, 0), (4.5, 38), (8, 62), (10.6, 62), (11.91, 0)],
    117: [(-.42, 0), (.9, 36), (7.2, 27), (15, 0)],
    144: [(2.5, 0), (4.25, 22), (7.8, 0), (10.75, 0), (12.24, 16), (15.8, 0)],
    152: [(-.5, 0), (.4, 30), (12, 30), (20.5, 0)],
    168: [(-.58, 0), (0, 38), (8, 33), (15.7, 0)],
    188: [(.2, 0), (3.6, 25), (6, 19), (10.5, 0),
          (15.6, 26), (19, 26), (19.93, 42), (22.8, 42), (24.5, 34), (29.5, 0)],
}
SOFT_REPEAT = {
    21: [(-.47, 0), (.52, 41), (9, 38), (14.5, 0)],
    49: [(1.9, 0), (4.3, 21), (7.83, 0), (10.55, 0), (12.5, 32), (15.9, 0)],
    57: [(-.45, 0), (.4, 43), (12.5, 38), (21, 0)],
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


def free_trill(notes, clock):
    """Distribute the fermata between the 35 strokes and the first G#.

    Each column is one outgoing interval and one hammer velocity. First
    lean on the dissonance, then let B emerge, resist once more on A and
    release the hand into the written descent. Retain the notated grid.
    """
    intervals = (111, 96, 85, 74, 70, 66, 63, 62, 64, 69, 73,
                 81, 86, 82, 75, 72, 65, 67, 61, 62, 64, 68,
                 73, 72, 68, 69, 71, 77, 76, 82, 88, 97, 105, 113, 124)
    touch = (102, 89, 93, 86, 90, 82, 88, 80, 84, 78, 82,
             80, 81, 83, 84, 86, 88, 88, 90, 87, 93, 85,
             89, 84, 86, 78, 83, 74, 78, 71, 74, 68, 66, 60, 59)
    trill = [n for n in notes if n.m == 188 and n.mark == 'trill']
    assert len(trill) == len(intervals) == len(touch)
    start = trill[0].beat
    time = clock.at(start)
    scale = (clock.at(start+4) - time) / sum(intervals)
    for i, (n, span, v) in enumerate(zip(trill, intervals, touch, strict=True)):
        n.delay = round(time - clock.at(n.beat), 1)
        n.vel = v
        hold = between(i, (0, .90), (7, 1.03), (12, .88), (19, 1.05),
                       (25, .96), (31, .84), (34, .76))
        off = clock.at(n.beat) + hold*span*scale
        n.gate = (clock.inverse(off)-n.beat) / n.dur
        time += span*scale


def fingers(notes, clock):
    """Leave room to reset a key and to move to the next hand position."""
    def attack(n):
        return clock.at(n.beat) + n.delay

    held = []
    for n in sorted(notes, key=attack):
        if n.m in TURNS and not n.q and n.delay > 100:
            # A turn takes its time out of the principal. Release with
            # the following semitone even if its arrival was late.
            n.gate = (clock.inverse(clock.at(n.beat+1)+11-n.delay)-n.beat)/n.dur
        now = attack(n)
        held = [a for a in held if clock.at(a.beat+a.gate*a.dur)+a.delay > now-26]
        for a in held:
            if a.key == n.key:
                margin = 21
            elif a.hand == n.hand and a.beat != n.beat and abs(a.key-n.key) > 12:
                if a.m == n.m and gesture(a.m) in (30, 32) and n.mark == 'trill':
                    # Keep the thumb under the trill, a minor ninth at most.
                    assert abs(a.key-n.key) == 13
                    continue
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
            lines.extend(sweeps('soft', SOFT_REPEAT[m] if again else SOFT[m], start))
        bar = ornaments(m, [replace(n) for n in score[m]], again)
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
    free_trill(notes, clock)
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
