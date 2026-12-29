"""Op. 27 no. 2, III. A reading of the 1915 Durand score (see docs/moonlight.md).

Run from the project root with python -m research.experiments.recital07.play.
The source reader, editorial decisions and voice labels are shared with the
previous performance. No external performance or audio is an input.
"""
import argparse
from collections import defaultdict
from pathlib import Path

from research.tools import moonlight as score

curve = score.between

# Four quarters per bar, from one printed landmark to the next. No modulo
# time warp. Even where the hands part company there is a single pulse.
FIRST = {
    1: """154 163 169 173   174 176 168 161   166 171 174 175   177 178 175 165
          169 173 178 179   180 182 177 172   174 181 180 176   178 180 172 151""",
    9: """158 167 171 176   179 175 171 169   172 176 179 180   182 180 176 172
          174 178 172 151   136 109 87 61""",
    15: """146 154 162 165  170 174 168 161   167 173 176 177   181 176 168 157
           159 166 172 176  177 174 168 135""",
    21: """138 132 142 148  142 153 158 151   150 161 165 158   152 161 159 139
           151 156 159 164  163 167 170 172   174 175 174 176   175 172 161 149""",
    29: """146 156 153 159  156 146 154 158   151 159 155 160   148 139 147 127""",
    33: """124 138 148 160  165 170 172 174   177 179 173 157   141 149 153 148
           136 128 152 166  170 173 174 175   176 177 180 181   179 182 175 158
           151 159 155 163  157 161 146 137""",
    43: """154 163 167 170  166 173 171 166   169 172 177 178   173 176 173 163
           161 171 169 176  173 177 166 149""",
    49: """147 155 162 168  161 171 172 151   139 147 159 174   166 177 181 161
           159 170 173 177  174 178 171 165   167 171 172 175   176 169 154 131""",
    57: """141 149 153 145  151 158 163 159   149 156 161 154   158 165 168 151
           148 159 155 162  155 164 163 168   169 173 175 179   179 182 181 173""",
    65: "166 175 179 181",
}

# In the first ending the chord belongs to the previous crescendo, but the
# next sixteenth already belongs to the repeat. Slow the song on this pass.
AGAIN = {
    2: """182 183 179 176   172 178 181 184   184 185 182 180   179 184 185 184
          184 182 178 173   175 181 183 179   182 183 180 166""",
    9: """162 174 179 181   182 180 178 175   173 177 181 184   184 182 180 176
          179 182 178 164   151 126 109 92""",
    15: """159 167 173 178  181 179 177 173   174 178 183 185   182 180 176 166
           171 177 181 183  182 175 158 121""",
    21: """127 119 134 142  131 142 149 140   135 148 155 147   146 155 152 132
           143 155 163 168  170 173 174 170   167 173 176 178   180 178 171 156""",
    29: """153 164 161 167  163 158 166 165   159 164 163 169   161 148 153 135""",
    33: """131 143 158 166  171 176 177 181   182 181 174 158   149 157 153 140
           133 121 144 157  161 167 170 173   174 177 176 178   179 182 179 168
           161 167 163 170  164 167 153 144""",
    43: """168 175 179 180  177 182 180 177   175 181 185 182   181 183 185 178
           174 179 183 180  177 181 173 162""",
    49: """155 162 171 178  169 176 177 157   143 151 163 176   173 179 182 171
           167 174 178 181  178 181 182 176   176 180 178 175   174 171 163 145""",
    57: """152 159 165 161  165 169 171 173   158 165 168 166   169 174 176 167
           157 165 163 172  164 171 169 174   173 177 179 181   180 178 167 137""",
}

AFTER = {
    66: """133 154 162 168  172 175 169 159   163 169 174 178   180 176 171 164
           168 175 178 174  174 171 159 132""",
    72: """134 129 142 151  146 154 161 154   151 159 162 158   152 157 148 130""",
    76: """134 126 139 145  138 146 151 144   146 153 158 149   148 159 161 138
           124 132 145 149  147 154 159 157   151 160 165 161   158 167 163 147
           149 159 154 162  166 169 174 177   165 173 169 179   176 181 167 136""",
    88: """137 150 158 162  166 169 172 174   171 166 162 159   153 160 155 145
           148 157 164 168  172 175 178 179   180 175 166 137""",
    95: """143 151 159 162  145 151 146 141   151 161 165 160   152 158 160 151
           163 169 171 165  159 147 126 101   112 109 105 98    90 85 77 65""",
    103: """143 162 171 175  178 182 177 169  171 178 181 184   184 186 181 174
            176 181 184 183  181 185 182 178  181 185 183 177   174 181 175 155""",
    111: """161 169 175 180  183 181 178 174  174 178 181 184   185 182 179 177
            177 182 172 141  129 96 74 49""",
    117: """146 137 147 153  145 155 163 154  153 159 165 161   158 165 161 147
            154 161 168 171  171 174 175 173  174 177 181 182   183 181 174 158""",
    125: """149 160 155 163  159 148 154 158  146 154 150 156   142 125 120 102""",
    129: """105 111 136 151  158 164 169 171  174 179 176 159   143 149 153 138
            130 117 137 154  162 169 172 175  176 179 182 167   157 163 159 166
            159 163 144 132""",
    138: """151 165 169 174  171 176 179 177  175 177 181 179   176 182 179 174
            169 178 176 183  182 179 174 152""",
    144: """153 159 165 176  168 178 181 162  149 155 164 178   172 182 185 173
            167 178 179 183  179 183 181 177  174 179 176 183   181 169 156 128""",
    152: """139 145 150 148  153 159 161 157  148 154 161 157   157 164 171 156
            146 156 154 163  156 167 165 169  171 175 178 182   184 185 181 162""",
    160: """162 173 177 180  183 184 181 175  175 181 184 186   182 179 172 143""",
    164: """130 146 159 164  141 114 102 86   139 154 163 162   114 82 58 42""",
    168: """127 119 133 142  135 142 147 139  139 147 153 150   145 151 146 127
            125 120 137 142  141 149 154 146  147 154 159 155   157 165 169 161
            165 172 173 177  176 181 174 141""",
    178: """143 151 156 161  164 171 172 156  139 148 153 161   168 174 178 157
            142 156 163 169  174 170 154 124  119 144 157 164   169 175 179 168
            157 166 172 176  172 165 152 119""",
    188: """77 94 100 78   158 209 241 253   246 232 213 195   168 129 95 63""",
    189: """68 67 65 63    59 56 52 47""",
    191: """154 158 163 161  163 168 171 169   158 162 167 164   165 171 176 170
            161 170 165 175  169 179 177 161""",
    197: """155 170 178 173  146 166 179 184   185 184 179 159   144 128 113 95
            94 104 118 130""",
}


def tempos():
    tempi = []
    for plan, first, last in ((FIRST, 1, 65), (AGAIN, 2, 64), (AFTER, 66, 201)):
        starts = [*plan, last + 1]
        assert starts[0] == first
        for m, end in zip(starts, starts[1:]):
            line = list(map(int, plan[m].split()))
            assert len(line) == (end - m) * 4 + (12 if m == 188 else 0), m
            tempi.extend(line)
    assert len(tempi) == 1068
    return score.Clock(tempi)


# Values before partial keyboard compensation. Each row follows a single
# ascent, even if that ascent is cut to one bar. In mm.7–8 the thumb repeats
# in the middle of the slur; give the outgoing note a clean release.
# Last measure: initial colour, crossing, summit, sforzando, reply, bass.
FLIGHTS = {
    2: (36, 53, 74, 92, 66, 56), 4: (32, 48, 68, 88, 62, 52),
    6: (42, 60, 76, 93, 72, 61), 7: (49, 62, 77, 90, 72, 65),
    8: (56, 69, 83, 96, 83, 70), 16: (32, 52, 76, 94, 68, 53),
    18: (44, 58, 81, 98, 81, 63), 20: (47, 67, 84, 0, 0, 68),
    67: (41, 60, 79, 94, 77, 66), 69: (39, 56, 76, 91, 70, 64),
    70: (52, 66, 80, 96, 81, 70), 71: (56, 69, 82, 98, 75, 79),
    104: (31, 49, 73, 93, 75, 59), 106: (37, 56, 78, 95, 78, 65),
    108: (46, 63, 81, 97, 84, 70), 109: (54, 68, 84, 94, 84, 74),
    110: (59, 73, 89, 99, 85, 80), 161: (39, 63, 85, 97, 79, 72),
    163: (53, 74, 91, 99, 87, 79),
}
REPLY = {
    2: (41, 57, 76, 89, 77, 65), 4: (44, 56, 74, 89, 78, 68),
    6: (49, 63, 80, 92, 81, 71), 7: (56, 70, 83, 94, 83, 76),
    8: (60, 72, 86, 97, 85, 78), 16: (46, 59, 74, 91, 79, 64),
    18: (43, 61, 79, 96, 84, 73), 20: (52, 68, 85, 0, 0, 76),
}


def flight(n, repeat, spread):
    m, q, r = n.m, n.q, n.role
    end = 2 if m == 65 else m if m in FLIGHTS else m + 1
    push = repeat or m == 65
    lo, mid, high, hit, back, root = (REPLY if push else FLIGHTS)[end]
    single = end in (7, 8, 70, 71, 109, 110)
    x = q + (4 if m == end and not single else 0)
    if m in (65, 66, 160) and q == 0:
        # C# minor, E# naturalising the major chord, then the coda's fp.
        weight = {65: 89, 66: 94, 160: 98}[m]
        if r == "cantus":
            return weight, 8 if m == 66 else 3, .81
        return weight - (3 if r == "bass" else 19), -6 + spread * 7, .72
    if m in score.ROCKETS and q >= 3:
        head = q == 3
        summit = m in (8, 18, 71, 110, 163)
        weight = hit if head else back
        # Change the leading edge from soprano to bass on the second pass.
        if r == "cantus":
            return (weight, (9 if head else -3) if not push else (3 if head else -6),
                    (.55 if summit else .48) if head else .39 if push else .33)
        if r == "bass":
            return weight - (5 if push else 10) - (0 if head else 8), -8 if head else -4, .45
        inner = 17 if head else 13
        if m in (4, 8, 106, 110) and n.key in (72, 79):
            inner -= 6  # B# and Fx in the changing harmony
        return weight - inner - 4 * (n.hand == "L"), -4 + spread * 8, .38 if head else .31
    if r == "ascent":
        pos = int(q * 4) % 4
        line = curve(x, (0, lo), (2.8, mid + 1), (4.3, mid - 2), (6.85, high))
        if single:
            line = curve(q, (0, lo), (1.1, mid), (1.5, mid - 3), (2.8, high))
        if m == 20:
            line = curve(q, (0, mid), (2, high), (3.8, 43 if push else 49))
        # The returning thumb takes weight on the repeat. On the first pass
        # hear a line at the top, with a shallow dip as the next octave opens.
        edge = (2, 3, -3, -1) if push else (5, -5, -2, 1)
        dt = curve(x, (0, 4 if push else 11), (2, -2), (3.25, -6), (4.5, 0), (6, -5), (7, 5))
        if single:
            dt = curve(q, (0, 6), (1, -1), (2, -5), (2.9, 3))
        dt += (2, 1, -1, -2)[pos]
        if m == 20:
            dt += curve(q, (2, -1), (3.8, 9))
        gate = (.95, 1.04, 1.07, 1.08)[pos] - (.09 if push else 0)
        if single:
            gate = (.68, 1.02, 1.04, .83)[pos]
        return line + edge[pos], dt, gate
    if m == 103 and q == 0:
        return 94, -6, .56
    down = r == "bass"
    stress = (3, -6, -1, -5) if push else (3, -7, -3, -6)
    level = root + stress[int(q)] - (5 if x >= 4 else 0)
    if m == 20:
        level -= 4 * q
    if down:
        return level, (-7, -4, -5, -8)[int(q)] if push else (-4, -1, -4, -2)[int(q)], .53 if q == 0 else .43
    return level - (12 if push else 16), -2 if push else 1, .36 if q < 2 else .32


def contrary(n, repeat, spread):
    m, q, r = n.m, n.q, n.role
    f = score.gesture(m)
    heavy = repeat or m > 100
    if f == 14:
        if q == 0:
            return 90 - 15 * (r == "inner"), 5 if r == "cantus" else -5, .29
        return (100 if r == "cantus" else 94 if r == "bass" else 80,
                15 if r == "cantus" else -10 + spread * 8,
                (.79 if m == 116 else .87 if repeat else .8) - .05 * (r == "inner"))
    if f == 9 and not q:
        return 94 - 17 * (r == "inner") - 7 * (r == "bass"), -5 + 12 * spread, .41
    x = (f - 9) * 4 + q
    v = curve(x, (0, 71), (3, 83), (5, 89), (7.7, 72), (8, 62 if not heavy else 75),
              (11, 81), (13, 91 if heavy else 86), (15.8, 71), (18, 92), (20, 75))
    dt = curve(x % 8, (0, 6), (2, -3), (5, -6), (6, -2), (7.75, 4))
    if r == "foundation":
        return 73 if heavy else 66, -6, .98
    if r == "pulse":
        return v - (22 if heavy else 19), dt + 1, .79
    if r == "inner":
        return v - 18, dt - 4, .34
    if r == "counter":
        return v - (0 if heavy else 7) - (5 if q % 1 else 0), dt - 5, .4 if f == 13 else .95
    return v - (5 if heavy else 0) - (4 if q % 1 else 0), dt + 3, .87 if f == 13 else 1.02


# The singer's syllables, indexed by printed bar then attack, not by time.
# A suspension may keep its weight into the next beat; the little notes
# after the dotted eighth open the next phrase instead of ending this one.
SONG = {
    21: (56, 78, 62, 48), 22: (70, 56, 53, 75, 46), 23: (72, 62, 58, 81, 53),
    24: (81, 72, 62, 87, 52), 25: (61, 81, 75, 70, 75, 61),
    26: (68, 78, 85, 74, 80, 60), 27: (70, 87, 83, 76, 85, 68),
    28: (76, 88, 93, 81, 91, 71), 29: (89, 97), 30: (93,), 31: (92, 96), 32: (98,),
    36: (59,), 41: (90, 95), 42: (94, 86),
    57: (65, 62, 46), 58: (56, 73, 65, 53), 59: (79, 73, 56),
    60: (69, 74, 83, 61), 61: (82, 68), 62: (75, 59),
    72: (61, 72, 57, 45), 73: (65, 53, 49, 70, 46), 74: (68, 58, 53, 73, 50),
    75: (73, 61, 57, 77, 47), 76: (69, 84, 72, 54), 77: (72, 59, 57, 79, 56),
    78: (81, 68, 66, 87, 61), 79: (64, 66, 80, 55, 71, 76, 90, 67),
    80: (93, 71, 63, 50), 81: (68, 56, 51, 75, 50), 82: (75, 60, 60, 81, 56),
    83: (82, 72, 69, 90, 63), 84: (90, 62, 78, 59, 92, 69, 79, 63),
    85: (81, 71, 82, 68), 86: (93, 71, 82, 70, 95, 76, 87, 69),
    87: (95, 77, 85, 72, 98, 79, 89, 68),
    117: (79, 66, 49), 118: (74, 58, 56, 80, 50), 119: (75, 68, 58, 84, 54),
    120: (83, 72, 67, 89, 62), 121: (69, 81, 76, 65, 67, 56),
    122: (68, 79, 85, 71, 81, 64), 123: (72, 86, 82, 74, 85, 66),
    124: (78, 91, 93, 84, 92, 74), 125: (93, 98), 126: (91,), 127: (92, 99), 128: (94,),
    132: (61,), 136: (93, 96), 137: (98, 101),
    152: (67, 63, 45), 153: (54, 68, 73, 52), 154: (76, 68, 57),
    155: (67, 75, 83, 64), 156: (84, 74), 157: (79, 63),
    168: (52, 68, 57, 44), 169: (63, 54, 49, 69, 43), 170: (71, 61, 54, 75, 47),
    171: (75, 63, 58, 82, 49), 172: (70, 74, 62, 49), 173: (70, 61, 55, 81, 52),
    174: (75, 65, 61, 84, 55), 175: (82, 73, 67, 89, 63),
    176: (83, 64, 77, 58, 87, 69, 83, 62), 177: (91, 73, 85, 70, 96, 79, 92, 69),
    191: (49, 54, 42), 192: (51, 59, 66, 48), 193: (69, 65, 50),
    194: (61, 71, 80, 64), 195: (78, 72), 196: (84, 81),
}
ECHO = {
    21: (48, 70, 56, 44), 22: (62, 48, 45, 68, 42), 23: (66, 58, 50, 75, 44),
    24: (76, 62, 59, 84, 49), 25: (58, 71, 78, 60, 71, 53),
    26: (61, 79, 73, 64, 75, 56), 27: (66, 79, 86, 71, 83, 65),
    28: (72, 88, 84, 74, 90, 73), 29: (92, 95), 30: (89,), 31: (89, 98), 32: (95,),
    36: (54,), 41: (92, 92), 42: (95, 91),
    57: (69, 60, 48), 58: (61, 65, 72, 55), 59: (73, 69, 54),
    60: (64, 78, 71, 68), 61: (73, 81), 62: (76, 85),
}


def singing(n, repeat, spread, syllables):
    q, m, r, d = n.q, n.m, n.role, n.dur
    f = score.gesture(m)
    tenor = 76 <= m <= 87 or 168 <= m <= 171
    line = ECHO[m] if repeat else SONG[m]
    if r in ("figures", "bass"):
        # The accompaniment wakes up inside a long note, then recedes
        # before the singer returns. One bar of fp changes its whole register.
        if m == 72 and q == 0:
            return 67 - 12 * spread, -9 + 6 * spread, .78
        if m == 80 and q == 0:
            return 70, 4, .81
        age = min((q - t for t in syllables if t <= q), default=1)
        v = max(line) - (41 if tenor else 36)
        if 29 <= f <= 32 or f in (41, 42):
            v += 4 if q % 2 == 0 else 0
        if 21 <= f <= 24 or 72 <= m <= 75:
            v -= 5 if m >= 117 else 3
        if 76 <= m <= 83:
            v += 3
        if 84 <= m <= 87:
            v += 10
        if 168 <= m <= 171:
            v += 5 if m < 170 else 3
        if m in (57, 152, 191):
            v += 4
        if m in (194, 195, 196):
            v -= 4
        if m == 80:
            v -= 11
        if m >= 191:
            v += 7
        if f == 36:
            v += 13
        v += curve(age, (0, -3), (.5, 0), (1.35, 6), (2.7, -1))
        dt = curve(q, (0, 2), (1.1, 5), (2.6, -4), (3.75, -1))
        if r == "bass":
            extra = 5 if repeat and f >= 25 else 3 if m >= 117 else 0
            return (v + (14, 6, 10, 7)[int(q)] + extra,
                    dt - (8 if repeat else 5), .96 if q % 2 == 0 else .83)
        pos = int(4 * q) % 4
        contour = (5, -2, 2, -4) if tenor else (0, -2, 3, -3)
        # Lower octave of the repeated accompaniment speaks on the offbeat.
        return (v + contour[pos] - 4 * spread,
                dt + (4 if tenor else -1) + (1, 2, -1, -2)[pos],
                (.93, .79, .92, .75)[pos] + (.05 if m >= 168 else 0))
    v = syllables.get(q, 72)  # thumb under trill at 30, 32 and parallels
    lead = q in (1, 3) and m in score.TURNS or q == 1 and d >= 2
    if r == "inner":
        shade = 12 if 172 <= m <= 175 or (repeat and f >= 25) else 18
        v -= shade + (4 if d <= .5 else 0)
    if d >= 2.5:
        dt = 16 if repeat else 11
    elif lead:
        dt = 18 if q == 3 else 26 if repeat else 21
    elif q == 3.75:
        dt = -6
    elif f in (25, 26, 27, 28):
        dt = (3, 12, 0, 8, 0, -3, 3, -4)[int(q * 2)]
    elif f in (58, 60):
        dt = (6, 9, 1, -6)[int(q)]
    else:
        dt = 5 + (7 if q == 0 else -2 if q % 1 else 0)
    if tenor:
        dt = (-6 if q in (0, 2) else 4 if lead else -2) + (7 if m >= 168 else 0)
    if r == "inner":
        dt -= 6 + 3 * (1 - spread)
    gate = 1.015 if "(" in n.mark or d >= 2 else .92
    if ")" in n.mark:
        gate = .93 if d >= 1 else .76
    if m in (30, 32, 126, 128) and q == 0:
        gate = .96
    if score.detached(n):
        gate = .43 if d <= .5 else .48
    if f in (58, 60) and q:
        gate = (.47, .55, .4)[int(q) - 1]
    if r == "inner" and d <= .75:
        gate -= .09
    if (m in (21, 72, 117, 168, 172) and q == 1) or (m in score.TURNS and q == 3):
        gate = .98
    if 84 <= m <= 87:
        if "z" in n.mark:
            gate = .51
        v -= 2
    if m == 191 and q == 0:
        dt = -4
    return v, dt, gate


# Every eighth of the repeated chords has an intended weight. The accents
# turn inward at the end of mm.44/46. At m.51 the piano is *after* the bass.
CHORDS = {
    43: (86, 58, 51, 47, 59, 53, 67, 49), 44: (59, 72, 62, 54, 66, 53, 58, 46),
    45: (55, 61, 52, 50, 67, 58, 73, 57), 46: (63, 74, 67, 59, 70, 65, 69, 56),
    47: (63, 52, 73, 56, 50, 57, 76, 56), 48: (54, 59, 78, 59, 58, 61, 81, 58),
    49: (54, 57, 53, 57, 69, 73, 80, 78), 50: (82, 90, 79, 73, 84, 74, 78, 68),
    51: (82, 48, 43, 47, 61, 70, 85, 88), 52: (90, 97, 87, 84, 91, 80, 88, 78),
    53: (82, 56, 73, 55, 48, 51, 70, 53), 54: (55, 54, 72, 55, 54, 57, 74, 55),
    55: (56, 61, 79, 64, 62, 69, 86, 70), 56: (66, 72, 88, 73, 65, 59, 69, 50),
    144: (78, 50, 46, 43, 52, 61, 76, 82), 145: (88, 94, 85, 78, 90, 81, 86, 73),
    146: (84, 54, 48, 52, 57, 69, 80, 94), 147: (95, 99, 91, 87, 96, 85, 90, 81),
}


def chords(n, repeat, spread):
    m, q, r = n.m, n.q, n.role
    f = score.gesture(m)
    i = int(q * 2)
    v = CHORDS.get(m, CHORDS[f])[i]
    answer = f in (44, 46, 50, 52)
    paired = f in (47, 48, 53, 54, 55, 56)
    surge = 49 <= f <= 52
    left = n.hand == "L"
    if repeat:
        v += (3, 4, 0, -2, 2, 0, -4, -3)[i] if left else (-2, -5, -3, -5, -2, -2, 1, -3)[i]
    elif m >= 138 and not surge:
        v += 3 if left or i >= 6 else -2
    if r == "inner":
        v -= 23 if surge else 18
        if i >= 6 and answer:
            v += 17 if not left else 15
    if r == "bass":
        v -= 4 if i == 0 or (not answer and i >= 6) else 12
        if surge and answer and i >= 1:
            v -= 4
        if paired and i in (0, 4):
            v += 9
        if not paired and not answer and i >= 6:
            # Contrary motion at the end of each block. The bass takes
            # the second step into the new chord after the upper release.
            v += 6 if i == 7 else 2
    if r == "tenor":
        v += 2 if f == 55 else 5
    if paired:
        # A two-note slur, not two equal strikes. Lean on its first note.
        dt = (2, -1, 9, 2, -3, -4, 5, -4)[i]
        gate = (.46, .38, .97, .51)[i % 4]
    elif answer:
        dt = (-4, 9, 6, 1, -1, -5, -3, -6)[i]
        gate = (.54, .73, .59, .49, .62, .53, .59, .44)[i]
        if surge and f == 52:
            dt -= 6 if not left else 0
        if i >= 6 and r == "inner":
            gate += .16
    else:
        dt = (2, 6, 2, 0, -2, -5, -6, -2)[i]
        gate = (.54, .6, .42, .41, .53, .43, .57, .4)[i]
        if f == 51 or m in (144, 146):
            dt += (-5, 9, 5, 1, 0, -2, -4, -5)[i]
    dt += (-7 if left else 0) + 6 * spread
    if r == "inner":
        gate -= .11 if i < 6 else .04
    if repeat:
        gate += .04 if left else -.06
    return v, dt, max(.29, gate)


def outburst(n, repeat, spread):
    q, m, r = n.q, n.m, n.role
    f = score.gesture(m)
    if "ff" in n.mark:
        v = (104 if m == 129 else 100 if f == 33 else 96)
        w = v - (4 if r == "bass" else 18 if r == "inner" else 0)
        return w, (-9 if n.hand == "L" else -1) + 10 * spread, .81 if r == "inner" else .91
    if f == 37 and not q:
        return 63 if r == "cantus" else 47, -3 + 10 * spread, .41
    if f in (33, 37):
        v = curve(q, (2.25, 39), (3.5, 59), (4, 53))
    elif f in (34, 38, 39):
        v = curve(q, (0, 56), (1.5, 67), (2, 55), (3.5, 71 if f == 39 else 62), (4, 60))
    elif f == 35:
        v = curve(q, (0, 59), (2, 84), (3, 75), (3.75, 47))
    else:
        v = curve(q, (0, 61), (1.8, 72), (3.8, 90))
    if m >= 129:
        v -= 6 if f in (33, 34) else -3
    if r == "ascent":
        dt = curve(q, (0, 3), (1.5, -6), (2.25, 7), (3.5, -4), (3.75, 0))
        return v + (2, -4, 1, -1)[int(q * 4) % 4] - 3 * repeat, dt, 1.03
    return v - (19 if r == "inner" else 6) + 3 * repeat, -6 + 7 * spread, .56 if q else .65


def tremolo(n, spread):
    q, m, r = n.q, n.m, n.role
    x = m + q / 4
    v = curve(x, (88, 67), (89, 62), (90, 80), (91, 58), (92, 55),
              (93, 68), (94.8, 86), (95, 51), (96, 77), (96.75, 56),
              (97, 51), (98, 74), (98.9, 46), (99, 46), (100, 68), (101, 38))
    if m == 88 and q == 0:
        return (94 if r == "cantus" else 82 if r == "tremolo" else 74), -8 + 14 * spread, .61
    if r == "tremolo":
        high = n.key > 40
        val = 25 + (v - 38) * .56 + (2 if high else -2)
        if m == 100 and q == 2:
            val += 14
        dt = curve(x, (88, 1), (90, -4), (92, 1), (94, -6), (96, 2), (99, -3), (101, 5))
        return val, dt + (1 if high else -1), .74 if high else .81
    if m in (101, 102):
        level = (48 if m == 101 else 34)
        return (level - (13 if r == "inner" else 0),
                (-10 if n.hand == "L" else 1) + spread * (15 if m == 101 else 22),
                (.96 if m == 101 else .79) - (.06 if r == "inner" else 0))
    dt = (4 if q % 1 else 9) + 6 * spread
    if n.key == 66 and not q and m in (96, 98):
        # Tied to the second note of the grace chord.
        return v - 12, -50, .96
    if r == "inner":
        v -= 17 if m < 95 else 11
    if m in (93, 94):
        v += (4, -3, 5, -6)[int(q * 2) % 4]
        dt -= 7
    if m >= 99:
        v += 4 if q % 1 else -2
    return v, dt, .44 if score.detached(n) else .79 if ")" in n.mark else .98


def diminished(n, spread):
    # Keep both arrivals in the fingers; pull the damper away from the
    # repeated root long enough for the second strike to read as an answer.
    m, q, r = n.m, n.q, n.role
    second = m >= 166
    if r == "bass" and not q:
        return 99 if second else 96, -8, .64 if second else .67
    if r != "roll":
        return (95 if r == "bass" else 82) + 3 * second, -9 + 13 * spread, .86 if second else .92
    if m % 2:
        i = round(q * 4 - 1) if second else round(q * 8 - 4)
        if second:
            return (74, 80, 91, 104)[i], (-2, -7, -3, 15)[i], .82 + .025 * i
        return (78, 75, 82, 88, 97)[i], (3, 1, -3, -4, 8)[i], .87 + .016 * i
    index = int(q - .5)
    i = round((q - .5 - index) * 8)
    level = ((73, 65, 69, 76, 81), (84, 71, 75, 80, 86),
             (75, 71, 74, 80, 88), (79, 74, 79, 84, 91))[index][i]
    dt = (5, -4, 0, -6)[index] + (4, 0, -3, -4, 0)[i]
    return level + 3 * second, dt, .89 + .019 * i


def torrent(n, spread):
    m, q = n.m, n.q
    # Four two-bar gestures. The thumb at the bottom starts the answer.
    if m <= 185:
        base = m - m % 2
        x = q + (m - base) * 4
        if n.role == "foundation":
            root = {178: 87, 180: 92, 182: 91, 184: 104}[m]
            return root - 13 * (spread > 0) + 5 * (m == 180 and n.key == 38), -11 + spread * 12, .962
        levels = {
            178: (91, 68, 80, 62, 89, 70), 180: (94, 72, 86, 68, 93, 74),
            182: (92, 77, 85, 72, 95, 83), 184: (104, 89, 97, 85, 87, 74),
        }[base]
        v = curve(x, *zip((0, 1.7, 2, 4.7, 7, 7.8), levels))
        if base == 180:
            # Let the altered second degree emerge in the arpeggio.
            v += 4 if n.key % 12 == 2 else -4 if x > 5 else -1
        if base == 182 and x > 6.5:
            v = curve(x, (6.5, 85), (7.55, 94), (7.85, 83))
        dt = curve(x, (0, 10), (1.6, -6), (2, 5), (3.7, -5), (4.8, 6),
                   (6.4, -6), (7.6, 1), (8, 7))
        return v + (3 if q % 1 == 0 else -1), dt, .88 if ")" in n.mark else 1.045
    x = q + 4 * (m - 186)
    v = curve(x, (0, 68), (1, 56), (3, 66), (4, 64), (5, 62), (6.5, 78), (8, 98))
    dt = curve(x, (0, 4), (1.7, -5), (3.9, -1), (4.3, 2), (6.7, -6), (8, 4))
    return v + (2 if not q % 1 else 0), dt, 1.02


def release(n, spread):
    m, q = n.m, n.q
    if m == 188:
        if q == 0:
            return 94 - 17 * spread, -10 + spread * 11, .93
        v = curve(q, (4, 68), (6, 56), (8, 65), (10, 79), (12, 72),
                  (13, 64), (14, 51), (15, 39))
        dt = curve(q, (4, 8), (6, -3), (9, -8), (10, -5), (12, 6),
                   (13, -3), (14, 9), (15, 21))
        # The descending line comes to the left hand, eighteen notes in.
        if q < 13:
            return v + (2, -3, 0)[round((q - 4) * 3) % 3], dt, 1.05
        return v, dt, (.69, .52, .35)[int(q - 13)]
    if m == 189:
        return (53, 15, .9) if n.hand == "R" else (54, -12, .94)
    if m == 190:
        return (37, -6, .78) if n.hand == "R" else (39, 12, .84)
    if m <= 199:
        x = 4 * (m - 197) + q
        v = curve(x, (0, 89), (.4, 70), (1.8, 79), (3.85, 94), (4, 105), (4.7, 90),
                  (6, 86), (7.8, 74), (8, 83), (9.6, 74), (11.8, 96))
        dt = curve(x, (0, 7), (2.6, -4), (4, 7), (6, -3), (8, 0), (10, -5), (12, 8))
        if n.hand == "L":
            v -= curve(x, (0, 7), (3.7, 13), (5, 12), (9, 4), (11.8, -1)) + 10 * spread
            dt -= 5
        return v + (2, -4, 0, -2)[int(q * 4) % 4], dt, 1.03 if m != 199 else .97
    if m == 200 and q == 0:
        return 99 if n.role == "bass" else 91, -8 if n.hand == "L" else 4, .64
    # The high chord is an abrupt catch. Only the answer can settle.
    weight = 101 if m == 200 else 106
    if n.role == "inner":
        weight -= 21 if m == 200 else 17
    if n.role == "cantus":
        weight += 1 if m == 200 else -4
    dt = (-6 if n.hand == "L" else 1) + 6 * spread
    if m == 201:
        dt += 3 if n.hand == "L" else 11 + 6 * spread
    return weight, dt, (.35 if m == 200 else .58) - .09 * (n.role == "inner")


def touch(n, repeat, spread, syllables):
    m, q, f = n.m, n.q, score.gesture(n.m)
    if f <= 8 or 15 <= f <= 20 or 65 <= m <= 71 or 160 <= m <= 163:
        return flight(n, repeat, spread)
    if 9 <= f <= 14:
        return contrary(n, repeat, spread)
    if m in SONG:
        return singing(n, repeat, spread, syllables)
    if 33 <= f <= 40 or m == 135:
        return outburst(n, repeat, spread)
    if 43 <= f <= 56:
        return chords(n, repeat, spread)
    if f in (63, 64):
        x = q + (f - 63) * 4
        v = curve(x, (0, 50), (3.8, 68), (4, 61), (7.8, 83 if m == 159 or repeat else 78))
        dt = curve(x, (0, 5), (3.6, -3), (4, 2), (6.8, -6), (8, 2))
        if n.role == "pulse":
            v -= (4 if repeat else 9) + 8 * spread
            dt -= 5
        return v + (5, -3, 0, -4)[int(q * 4) % 4], dt, .87 if repeat else .98
    if 88 <= m <= 102:
        return tremolo(n, spread)
    if 164 <= m <= 167:
        return diminished(n, spread)
    if 178 <= m <= 187:
        return torrent(n, spread)
    if m >= 188:
        return release(n, spread)
    raise ValueError(n)


def decorate(bar, m, repeat, clock):
    graces = defaultdict(list)
    trill = []
    for n in bar:
        if n.mark == "grace":
            graces[n.q].append(n)
        elif n.mark == "trill":
            trill.append(n)

    for q, group in graces.items():
        main = max((n for n in bar if n.q == q and n.hand == "R" and n.role != "ornament"),
                   key=lambda n: n.key)
        if len(group) == 3:
            # Borrow a different fraction of the principal in each register.
            length = {22: 182 if repeat else 151, 73: 139, 118: 164}[m]
            main.delay = length
            offsets = (-7, round(length * .34), round(length * .67))
            gains = (-23, -15, -7)
        elif len(group) == 1:
            offsets, gains = (-119 if m == 96 else -108,), (-22,)
        else:
            width = 62 if not q else 54
            if repeat or m == 197:
                width -= 6
            offsets, gains = (-2 * width + 4, -width + 7), (-25, -14)
        for n, dt, dv in zip(group, offsets, gains, strict=True):
            n.delay, n.vel, n.gate = dt, max(23, main.vel + dv), .9

    if not trill:
        return
    if m == 188:
        # Two breaths: A loses its edge before the hand slows, the neighbour
        # grows back against the speeding A, then both abruptly withdraw.
        waits = (127, 106, 94, 82, 75, 68, 64, 63, 61, 64, 68, 71,
                 73, 83, 91, 94, 86, 76, 68, 64, 59, 62, 61, 60,
                 64, 66, 69, 74, 80, 84, 92, 98, 105, 113, 124)
        strikes = (103, 83, 93, 79, 87, 69, 81, 64, 76, 58, 67, 52,
                   61, 54, 60, 61, 66, 72, 75, 79, 84, 86, 93, 90,
                   97, 84, 89, 73, 81, 68, 71, 57, 61, 48, 47)
    elif len(trill) == 11:
        waits = (94, 80, 73, 64, 59, 57, 59, 66, 68, 76, 81)
        strikes = (64, 55, 61, 57, 65, 61, 71, 63, 62, 48, 51)
    else:
        waits = (94, 71, 63, 67, 80) if m in (30, 126) else (88, 78, 72, 64, 76)
        strikes = (87, 72, 80, 65, 74) if m in (30, 126) else (85, 69, 74, 64, 79)
    start = clock.at(trill[0].beat)
    end = clock.at(trill[-1].beat + trill[-1].dur)
    elapsed = 0
    for i, (n, span, v) in enumerate(zip(trill, waits, strikes, strict=True)):
        step = span * (end - start) / sum(waits)
        n.vel = v - 3 * repeat
        n.delay = round(start + elapsed - clock.at(n.beat), 1)
        hold = .94 if i + 1 < len(trill) else .8
        n.gate = (clock.inverse(clock.at(n.beat) + step * hold) - n.beat) / n.dur
        elapsed += step


# The una corda moves over several bars. No periodic pumping of the foot.
COLOUR = {
    20: [(3.3, 0), (4, 31), (7, 36), (12, 22), (19, 0)],
    50: [(3.85, 0), (4.5, 31), (6, 22), (7.4, 0)],
    57: [(-.5, 0), (.15, 44), (6, 38), (12, 16), (15, 0)],
    75: [(2, 0), (4, 32), (10, 21), (17, 0)],
    94: [(3.4, 0), (4, 25), (15, 40), (20, 48), (26, 63), (30, 79), (35, 79), (35.8, 0)],
    117: [(-.6, 0), (.35, 21), (8, 12), (14, 0)],
    145: [(3.8, 0), (4.48, 26), (6, 21), (7.42, 0)],
    152: [(-.5, 0), (.2, 36), (6, 36), (11, 18), (16, 0)],
    168: [(-.7, 0), (-.2, 53), (8, 43), (14, 29), (17, 37), (22, 28), (30, 0)],
    188: [(1, 0), (1.65, 21), (2.35, 0), (11.8, 0), (15, 35), (17, 44),
          (19.65, 44), (19.96, 64), (23, 64), (24, 46), (29, 28), (36, 0)],
}
RETURN_COLOUR = {
    20: [(3.1, 0), (4, 52), (8, 61), (12, 45), (17, 18), (20, 0)],
    50: [(3.85, 0), (4.5, 25), (5, 20), (7, 0)],
    57: [(-.46, 0), (.1, 28), (4, 15), (8, 0)],
}


def pedal(m, repeat):
    f = score.gesture(m)
    points = []

    def catch(a, b, depth):
        points.extend([(a, 0), (a + .19, depth), (b - .31, depth - 5), (b, 0)])

    if m in score.ROCKETS:
        full = m in (8, 18, 71, 110, 163)
        # One lift per sf pair, shading the reply without a second thump.
        return [(3, 0), (3.17, 106 if full else 94), (3.42, 89 if full else 78),
                (3.67, 83 if full else 72 if repeat else 66), (3.89 if repeat else 3.98, 0)]
    if m in (164, 166):
        # Let go before the second low strike; the fingers keep the roll.
        second = m == 166
        return [(0, 0), (.21, 88), (.72, 82), (1.28, 17 if second else 26),
                (1.68, 58), (2.63, 77), (3.53, 72), (4.9, 94), (5.25, 108),
                (6.45, 96), (7.18 if second else 7.39, 74), (7.44 if second else 7.78, 0)]
    if m in (178, 180, 182, 184):
        depth = {178: 75, 180: 82, 182: 70, 184: 92}[m]
        return [(0, 0), (.24, depth), (1.4, depth - 4), (2.1, 49), (3, 55),
                (4.5, 32), (5.6, 47), (6.9, depth - 14), (7.3, depth - 18), (7.86, 0)]
    if m == 188:
        return [(0, 0), (.17, 92), (.52, 74), (1.4, 39), (2.21, 32),
                (2.93, 56), (3.85, 0), (4.4, 0), (5, 46), (8, 37), (10, 52), (12.7, 0)]
    if m == 189:
        return [(0, 0), (.35, 92), (2, 86), (3.08, 76), (3.94, 0)]
    if m == 190:
        return [(0, 0), (.24, 87), (1.8, 78), (2.95, 64), (3.49, 0)]
    if m in (197, 198, 199):
        catch(.01, 3.91 if m != 199 else 3.64, {197: 76, 198: 79, 199: 58}[m])
    elif m == 200:
        catch(.03, .84, 56)
        catch(2, 2.89, 101)
    elif m == 201:
        return [(0, 0), (.18, 111), (1.02, 103), (1.64, 91), (2.23, 59), (2.93, 0)]
    elif m in (101, 102):
        catch(.01, 3.92 if m == 101 else 3.33, 88 if m == 101 else 77)
    elif 88 <= m <= 100:
        if m not in (92, 93, 94, 99, 100):
            catch(.03, 1.89, 54 if m in (89, 96, 98) else 47)
            catch(2.03, 3.91, 47)
    elif 21 <= f <= 28 or 72 <= m <= 87 or 168 <= m <= 177:
        depth = 56 if 76 <= m <= 87 else 69 if 168 <= m <= 171 else 81 if repeat else 74
        if m in score.TURNS:
            catch(.07, .95, depth - 17)
            catch(1.03, 2.38, depth - 3)
            catch(2.62, 3.78, depth)
        elif f in (21, 72, 76, 80, 168, 172):
            catch(.9, 2.94, depth + 6)
            catch(3.02, 3.72, depth - 13)
        elif 79 <= m <= 87:
            catch(.38, 1.72, 48)
            catch(2.36, 3.65, 45)
        else:
            catch(.45, 2.46, 67 if repeat else 58)
    elif 29 <= f <= 32 or f in (36, 41, 42):
        if f in (30, 32):
            catch(1, 2.8, 78)
        else:
            catch(.03, 1.92, 81)
            catch(2.03, 3.83, 79 if f != 36 else 48)
    elif f in (33, 37):
        catch(0 if f == 33 else 1, 1.98, 97)
    elif f in (34, 38, 39, 40) or m == 135:
        catch(.12, 1.86, 51)
    elif f in (43, 44, 45, 46, 49, 50, 51, 52):
        if f % 2:
            catch(.6 if f == 51 or m == 144 else .08, 2.89, 52 if repeat else 58)
        else:
            return [(.5, 0), (.69, 74 if f > 46 else 57), (1.42, 52), (2.23, 55), (2.92, 0)]
    elif f in (47, 48, 53, 54, 55, 56):
        catch(.92, 1.85, 44)
        catch(2.93, 3.85, 51)
    elif 57 <= f <= 62:
        if f in (58, 60):
            catch(0, .88, 56)
        elif f in (61, 62):
            catch(.02, 1.75, 77 if f == 61 else 71)
            catch(2.04, 3.77, 73)
        else:
            catch(.03, 2.79, 83 if m < 191 else 72)
    elif f in (63, 64):
        catch(.11, 3.65, 53 if repeat else 48)
    return points


def fingers(notes, clock):
    """Finish a turn with the following resolution. Make room for jumps."""
    active = []
    for n in sorted(notes, key=lambda x: clock.at(x.beat) + x.delay):
        now = clock.at(n.beat) + n.delay
        if n.role == "cantus" and n.m in score.TURNS and n.delay > 100:
            # This is the principal only. The graces have their own releases.
            n.gate = (clock.inverse(clock.at(n.beat + 1) + 9 - n.delay) - n.beat) / n.dur
        active = [a for a in active if clock.at(a.beat + a.gate * a.dur) + a.delay > now - 55]
        for a in active:
            distance = abs(a.key - n.key)
            if not distance:
                gap = 25
            elif a.hand == n.hand and a.beat != n.beat and distance > 12:
                if a.m == n.m and score.gesture(a.m) in (30, 32) and n.mark == "trill":
                    assert distance == 13
                    continue
                gap = min(55, 11 + (distance - 12) * 3.2)
            else:
                continue
            latest = clock.inverse(now - gap - a.delay)
            a.gate = min(a.gate, (latest - a.beat) / a.dur)
        active.append(n)
    for n in notes:
        length = clock.at(n.beat + n.dur * n.gate) - clock.at(n.beat)
        assert .01 <= n.gate <= 2 and length > 40, (n, length)


def perform(source):
    # Read the same edition and voice assignments as 0.7.0-beta.1. Replace
    # every tempo, pedal, onset, gate and strike. Never read a render.
    rows, _ = score.build(source)
    clock = tempos()
    all_notes = []
    start = 0
    for i, (header, bar) in enumerate(rows):
        m, repeat = score.ORDER[i], 65 <= i < 128
        header[:] = [s for s in header if not s.startswith(("tempo ", "sweep "))]
        end = start + (16 if m == 188 else 4)
        for beat in range(start, end):
            if not beat or clock.tempi[beat] != clock.tempi[beat - 1]:
                header.append(f"tempo {score.position(beat)} {clock.tempi[beat]}")
        header.extend(score.sweeps("pedal", pedal(m, repeat), start))
        colour = RETURN_COLOUR if repeat else COLOUR
        header.extend(score.sweeps("soft", colour.get(m, []), start))
        chord = defaultdict(list)
        for n in bar:
            if n.role != "ornament":
                chord[n.q, n.hand].append(n.key)
        syllables = {}
        if m in SONG:
            attacks = sorted({n.q for n in bar if n.role in ("cantus", "tenor")})
            syllables = dict(zip(attacks, (ECHO if repeat else SONG)[m], strict=True))
        for n in bar:
            if n.role == "ornament":
                continue
            keys = chord[n.q, n.hand]
            spread = (n.key - min(keys)) / max(1, max(keys) - min(keys))
            v, dt, gate = touch(n, repeat, spread, syllables)
            n.vel = max(20, min(112, score.voice_key(n.key, v)))
            n.delay = round(dt, 1) if n.beat else 0
            n.gate = gate
        decorate(bar, m, repeat, clock)
        all_notes.extend(bar)
        start = end
    fingers(all_notes, clock)
    return rows, clock


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kern", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = score.serialize(*perform(args.kern))
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(result)

