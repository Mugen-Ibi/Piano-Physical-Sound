"""Replay tests and paired callback costs. Expects artifacts/J and artifacts/M."""
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.check import cost
from research.framework.native import Engine, Event
from research.framework.render import schedule


def checks(rate):
    base, trial = (Path(f'artifacts/{tag}/atelier_engine.dll') for tag in 'JM')
    with Engine(base, rate) as a, Engine(trial, rate) as b:
        count = 0
        for k in [*range(21, 45), *range(72, 109)]:
            for v in (34, 78, 111):
                assert np.array_equal(a.tone(k, v, .32), b.tone(k, v, .32)), (k, v, rate)
                count += 1
        events = [Event.cc(0, 64, 127)]
        for pos, v in [(0, 103), (2411, 42), (3751, 98), (6523, 74)]:
            for k in (36, 48, 52, 55, 60, 62, 64, 66, 69, 71, 74, 85):
                events += [Event.on(pos, k, v), Event.off(pos+1145, k)]
        events.append(Event.cc(9721, 64, 0))
        events.sort(key=lambda e: e.frame)

        def run(chunk):
            b.reset()
            return schedule(b, rate, events, chunk=chunk)

        x = run(64)
        assert np.isfinite(x).all() and abs(x).max() < .991 and np.array_equal(x, run(64))
        err = float(abs(x-run(257)).max())
        assert err < 1e-6
        b.reset()
        assert not b.render(4096).any()
        row = dict(backend=b.state()['backend'], rate=rate, unchanged=count,
                   repeat=err, peak=float(abs(x).max()))
        if rate != 44100:
            row['cost'] = [cost(a, b, rate, notes, True) for notes in (range(46, 70), range(21, 109))]
        return row


if __name__ == '__main__':
    print(json.dumps([checks(rate) for rate in (44100, 48000, 96000)], allow_nan=False, indent=2))
