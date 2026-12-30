"""R154: two modes of the impact, followed through the whole signal path."""

import argparse
import csv
import json
import os
from pathlib import Path
import random
import subprocess

import numpy as np
from scipy.signal import butter, sosfilt

from research.experiments.listening07.blind import RATE, energy, pair, save
from research.framework.native import Engine, Library, Event, NOTE_ON, NOTE_OFF, CONTROL
from research.framework.render import schedule, frame_at


KEYS = (91, 98, 105, 103, 98, 94)
LABEL = 'ATELIER_TEST_IMPACT'
F = frame_at
LENGTH = F(2.45)


def passage(cli):
    score = Path('examples/steps.piano')
    lines = subprocess.check_output([str(cli), 'events', str(score)]).splitlines()
    seq = [Event(F(t), (NOTE_OFF, NOTE_ON, CONTROL)[kind], k, v)
           for t, kind, k, v in map(json.loads, lines) if F(t) < F(5.60)]
    return F(3.15), seq


def taps(keys=KEYS, step=.3, speed=80):
    notes = []
    for j, k in enumerate(keys):
        t = .20 + step * j
        notes.extend([Event.on(F(t), k, speed), Event.off(F(t + .13), k)])
    return 0, sorted(notes, key=lambda x: x.frame)


def synth(engine, events, skip, mode, chunk=257):
    os.environ[LABEL] = str(mode)
    engine.reset()
    return schedule(engine, skip + LENGTH, events, chunk=chunk)[skip:]


def db(x):
    return 10 * np.log10(max(1.e-30, np.mean(x.astype('float64')**2)))


def capture(j_ref, trial, cli, folder):
    # A/D captures only. The score already contains controller sweeps.
    outputs, rows = {}, []
    with (Engine(Library(j_ref), RATE, 'avx2') as parent,
          Engine(Library(trial), RATE, 'avx2') as altered):
        for name, (start, seq) in {
                'steps': passage(cli), 'spaced': taps(),
                'overlap': taps(KEYS[:4], .011), 'other': taps((92, 97, 104, 102, 97, 93)),
                'soft': taps(speed=25), 'forte': taps(speed=113)}.items():
            shifts = [e for e in seq if e.kind == NOTE_ON and e.frame >= start and e.number in KEYS]
            if name not in ('other', 'overlap'):
                assert tuple(x.number for x in shifts) == KEYS
            ref = synth(parent, seq, start, 0)
            # Change conditions repeatedly on a single instance. A reset
            # must discard all previous shifted modes.
            for mode in (0, 3, 4, 1, 2, 0):
                y = synth(altered, seq, start, mode)
                assert np.array_equal(y, synth(altered, seq, start, mode, 71))
                assert np.all(np.isfinite(y)) and abs(y).max() < 1
                outputs[name,mode] = y
                if not mode or name == 'other':
                    assert np.array_equal(y, ref)
                    if name == 'other':
                        continue
                else:
                    assert not np.array_equal(y, ref)
                    # If no earlier modified strike, even the prefix is identical.
                    if not start:
                        assert np.array_equal(y[:shifts[0].frame], ref[:shifts[0].frame])
                if name == 'overlap' or (mode == 0 and any(
                        p['name'] == name and p['mode'] == mode for p in rows)):
                    continue
                # Same causal bandpass on the stereo mixture including all
                # preceding notes. These are not isolated source estimates.
                filt = butter(3, [800, 1110], btype='bandpass', fs=RATE, output='sos')
                band = sosfilt(filt, y, axis=0)
                for n, strike in enumerate(shifts):
                    first = strike.frame-start
                    for a,b in ((0,8), (8,25), (25,60)):
                        w = slice(first+48*a,first+48*b)
                        rows.append(dict(name=name, mode=mode, hit=n+1, note=strike.number,
                                         ms=a, band_db=db(band[w]), total_db=db(y[w]),
                                         diff_db=db(y[w]-ref[w]), change=db(y[w])-db(ref[w])))
    folder.mkdir(parents=True,exist_ok=False)
    with open(folder/'attacks.csv','x',newline='') as f:
        report = csv.DictWriter(f,fieldnames=rows[0].keys())
        report.writeheader()
        report.writerows(rows)
    return outputs


def blind(clips, out, seed):
    # Lower/higher, every mixed vs either fixed, and both mixed vs J.
    rng = random.Random(seed)
    order = [(s, s, a, b) for a,b in ((1,2),(1,3),(1,4),(2,3),(2,4),(0,3),(0,4))
             for s in ('spaced','steps')]
    order.extend([('soft','forte',0,0),('steps','steps',0,0)])
    rng.shuffle(order)
    answers=[]
    out.mkdir()
    for i,(a,b,x,y) in enumerate(order, 1):
        if rng.randint(0,1):
            a,b,x,y = b,a,y,x
        u,w = clips[a,x], clips[b,y]
        (left,right), gains=pair(u,w)
        save(out/f'{i:02}a.wav',left)
        save(out/f'{i:02}b.wav',right)
        assert abs(10*np.log10(energy(left)/energy(right)))<.05
        answers.append(dict(i=i,scene=[a,b],modes=[x,y],g=gains,diff=db(u-w)-db(u)))
    out.with_suffix('.json').write_text(json.dumps(answers,indent=1))


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('parent','trial','cli','out'):
        p.add_argument(arg,type=Path)
    options=p.parse_args()
    clips=capture(options.parent,options.trial,options.cli,options.out)
    for label, seed in [('studio',31372),('second',953022)]:
        blind(clips,options.out/label,seed)
