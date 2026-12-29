"""R70 block and release checks using the V07 cost and R66 release probes."""
import argparse
import json

import numpy as np

from research.experiments.onset66.release import note
from research.experiments.voicing07.check import cost
from research.framework.native import Engine, Event
from research.framework.render import schedule


def release(j, f, v):
    keys = list(range(41, 78))
    values = np.array([[note(engine, k, v) for engine in (j, f)] for k in keys])
    out = {}
    for i, tag in enumerate(('early', 'late')):
        level = values[:, :, i, 0]
        delta = level[:, 1] - level[:, 0]
        worst = int(np.argmax(delta))
        out[tag] = dict(key=keys[worst], dbfs=level[worst].round(4).tolist(),
                        hz=values[worst, :, i, 1].round(2).tolist(),
                        median_db=round(float(np.median(delta)), 4), over6=int((delta > 6).sum()))
    return out


def report(rate, version):
    with Engine('artifacts/J/v.dll', rate) as j, Engine(f'artifacts/{version}/v.dll', rate) as f:
        count = 0
        for k in [*range(21, 41), *range(78, 109)]:
            for v in (34, 78, 111):
                if not np.array_equal(j.tone(k, v, .32), f.tone(k, v, .32)):
                    raise ValueError((rate, k, v))
                count += 1
        events = [Event.cc(0, 64, 127)]
        for pos, velocity in [(0, 103), (2411, 42), (3751, 98), (6523, 74)]:
            for k in (36, 41, 46, 48, 50, 55, 57, 60, 66, 70, 74, 84):
                events.extend([Event.on(pos, k, velocity), Event.off(pos+1145, k)])
        events.append(Event.cc(9721, 64, 0))
        events.sort(key=lambda e: e.frame)

        def run(chunk):
            f.reset()
            return schedule(f, rate, events, chunk=chunk)

        x = run(64)
        delta = float(np.max(abs(x-run(257))))
        if not delta < 1.e-6 or not np.array_equal(x, run(64)) or not np.max(abs(x)) < .991:
            raise ValueError('Repeat or block split')
        f.reset()
        if np.any(f.render(4096)):
            raise ValueError('Stale reset')
        result = dict(rate=rate, backend=f.state()['backend'], unchanged=count, repeat=delta,
                      peak=float(np.max(abs(x))))
        if rate == 48000:
            result['release'] = {v: release(j, f, v) for v in (34, 78, 102)}
        if rate != 44100:
            result['cost'] = [cost(j, f, rate, keys, True) for keys in (range(46, 70), range(21, 109))]
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', choices=('F', 'G'))
    args = parser.parse_args()
    version = args.version
    print(json.dumps([report(rate, version) for rate in (44100, 48000, 96000)], allow_nan=False))
