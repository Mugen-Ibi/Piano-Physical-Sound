"""R66 native checks and timing. Call only after the measurements finish."""
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.check import cost
from research.framework.native import Engine, Event
from research.framework.render import schedule
from .measure import cycles


def check(rate):
    t = np.arange(rate) / rate
    def harmonic(f):
        return np.column_stack([np.sin(2*np.pi*f*t), np.cos(2*np.pi*f*t)])
    assert min(cycles(harmonic(2540), rate, 254)) > .999
    assert max(cycles(harmonic(2667), rate, 254)) < -.999
    with Engine(Path('artifacts/J/v.dll'), rate) as old, Engine(Path('artifacts/S/v.dll'), rate) as new:
        outside = [k for k in range(21, 109) if not 27 <= k <= 76]
        for key in outside:
            for v in (34, 78, 111):
                assert np.array_equal(old.tone(key, v, .32), new.tone(key, v, .32)), (rate, key, v)
        notes = (27, 36, 48, 54, 57, 60, 61, 66, 69, 74, 76, 84)
        events = [Event.cc(0, 64, 127)]
        for pos, velocity in [(0, 103), (2411, 42), (3751, 98), (6523, 74)]:
            events.extend(Event.on(pos, k, velocity) for k in notes)
            events.extend(Event.off(pos+1145, k) for k in notes)
        events.append(Event.cc(9721, 64, 0))

        def render(n):
            new.reset()
            return schedule(new, rate, events, chunk=n)

        x = render(64)
        assert np.array_equal(x, render(64)) and np.isfinite(x).all() and np.max(abs(x)) < .991
        error = float(abs(x-render(257)).max())
        assert error < 1e-6
        new.reset()
        assert not np.any(new.render(4096))
        data = dict(rate=rate, backend=new.state()['backend'], unchanged=len(outside)*3,
                    block_error=error, peak=float(abs(x).max()))
        if rate > 44100:
            data['cost'] = [cost(old, new, rate, keys, True) for keys in (range(42, 66), range(21, 109))]
        return data


if __name__ == '__main__':
    print(json.dumps([check(r) for r in (44100, 48000, 96000)], allow_nan=False))
