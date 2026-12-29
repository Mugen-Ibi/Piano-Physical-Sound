"""Analytic design checks, no audio, no trial records. Run from repository root."""
import json
from math import comb, fsum, isclose, log, sqrt
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[3]
d = json.loads((root / 'research/measurements/rd07/eartrial-design.json').read_text(encoding='utf-8-sig'))
assert d['protocol'] == 'eartrial-07.1'
n = len(d['families']) * len(d['registers']) * len(d['dynamics']) * d['per_cell']
r = sqrt(-log(d['alpha']) / (2*n))
accepted = [i for i in range(n+1) if abs(i/n-d['chance'])+r < d['equivalence_margin']]
lo, hi = min(accepted), max(accepted)
assert (n, lo, hi) == (720, 321, 399)


def mass(size, p, a, b):
    return fsum(comb(size, i) * p**i * (1-p)**(size-i) for i in range(a, b+1))


def primary(p):
    return mass(n, p, lo, hi)


def screen(p):
    return mass(16, p, 14, 16)


def positive(p):
    return mass(24, p, 20, 24)


fail = [1-primary(.5), 1-screen(.95), 1-positive(.95)]
for k, m in [('family', 5), ('register_dynamic', 9), ('cell', 45), ('choice_A', 1)]:
    a = d['guards'][k]
    fail.append(m * (1-mass(n//m, .5, a, n//m-a)))
bound = 1-fsum(fail)
print('n, r, lo, hi, union lower bound:', n, r, lo, hi, bound)
for p in (.5, .52, .54, .55, .56, .58, .6):
    print('iid primary', p, primary(p))
for p in (.5, .8, .9, .95):
    print('screen, positive, product if independent', p, screen(p), positive(p), screen(p)*positive(p))
print('all delivered', [(u, (1-u)**760) for u in (.0001, .001, .005)])
print('cell with <=3 or >=13 real-A assignments, any:', 1-mass(16, .5, 4, 12)**45)

# One shared latent state per experiment. Controls and screens unaffected.
w, p0 = .1, .5
p1 = (.6-w*p0)/(1-w)
icc = (w*(p0-.6)**2 + (1-w)*(p1-.6)**2)/(.6*.4)
print('mixed p1, ICC, primary, full lower bound:', p1, icc,
      w*primary(p0)+(1-w)*primary(p1), w*bound)
# Independent blocks, shared conditional hit probability .6 +/- delta per block.
for m in (16, 80, 180):
    delta = sqrt(.05*.6*.4)
    block = [sum(.5*mass(m, .6+s*delta, i, i) for s in (-1, 1)) for i in range(m+1)]
    dist = [1.]
    for _ in range(n//m):
        out = [0.] * (len(dist)+m)
        for j, x in enumerate(dist):
            for k, y in enumerate(block):
                out[j+k] += x*y
        dist = out
    assert isclose(fsum(dist), 1.)
    print('block size, ICC, primary only:', m, .05, fsum(dist[lo:hi+1]))

# Compare to current scorer with fabricated hits. All rows and columns average 1/2.
sys.path.insert(0, str(root / 'research/tools'))
import eartrial as ear
assert isclose(ear.plan()['full_power_lower'], bound)
targets, choices = [], []
for idx, cell in enumerate(ear.CELLS):
    i, j = divmod(idx, 9)
    hits = 8 if i == 4 or j == 8 else (14 if (i+j)%2 else 2)
    for k in range(16):
        hit, real_a = k//2 < hits//2, k%2 == 0
        targets.append((cell, hit))
        choices.append('A' if real_a == hit else 'B')
result = ear.confirmatory(targets, [True]*24, choices)
assert result['primary']['hits'] == 360 and not result['failures']
print('checkerboard:', result['decision'])
