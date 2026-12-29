"""R67. Verify untouched keys, rendering state and native repeat cost."""
from pathlib import Path
import json

import numpy as np

from research.experiments.voicing07.check import cost
from research.framework.native import Engine, Event
from research.framework.render import schedule


def check(rate):
    paths = [Path(f'build-{id}/Release/atelier_engine.dll') for id in 'JD']
    with Engine(paths[0], rate) as j, Engine(paths[1], rate) as d:
        for key in range(80, 109):
            for velocity in (34, 78, 111):
                if not np.array_equal(j.tone(key, velocity, .32), d.tone(key, velocity, .32)):
                    raise ValueError((key, velocity, rate))
        events = [Event.cc(0, 64, 127)]
        for pos, v in ((0, 103), (2411, 42), (3751, 98), (6523, 74)):
            for key in (24, 36, 48, 52, 54, 60, 62, 64, 66, 69, 74, 85):
                events.extend((Event.on(pos, key, v), Event.off(pos+1145, key)))
        events.append(Event.cc(9721, 64, 0))
        events.sort(key=lambda e: e.frame)

        def repeat(block):
            d.reset()
            return schedule(d, rate, events, chunk=block)

        x = repeat(64)
        delta = float(np.max(abs(x-repeat(257))))
        if not delta < 1.e-6 or not np.array_equal(x, repeat(64)) or not np.max(abs(x)) < .991:
            raise ValueError('Block split, peak or repeatability')
        d.reset()
        if np.any(d.render(4096)):
            raise ValueError('Stale state')
        out = dict(rate=rate, backend=d.state()['backend'], unchanged=87,
                   repeat=delta, peak=float(np.max(abs(x))))
        if rate != 44100:
            out['cost'] = [cost(j, d, rate, keys, True) for keys in (range(46, 70), range(21, 109))]
        return out


if __name__ == '__main__':
    print(json.dumps([check(r) for r in (44100, 48000, 96000)], allow_nan=False, indent=1))
