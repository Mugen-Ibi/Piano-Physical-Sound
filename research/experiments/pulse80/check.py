"""R80. Block boundaries, repeated notes, soft and damper pedals."""
import argparse
import json
from pathlib import Path

import numpy as np

from research.framework.native import Engine, Event
from research.framework.render import schedule


def compare(path, rate, backend):
    events = [Event.cc(0, 64, 127)]
    notes = (80, 81, 84, 88, 89, 93, 94, 96, 99, 100, 105, 108)
    for pos, velocity, soft in [(0, 102, 0), (397, 55, 127), (999, 112, 0)]:
        events.append(Event.cc(pos, 67, soft))
        events.extend(Event.on(pos, k, velocity) for k in notes)
        events.extend(Event.off(pos+283, k) for k in notes)
    events.append(Event.cc(1431, 64, 0))
    with Engine(path, rate, backend) as engine:
        def render(chunk):
            engine.reset()
            result = schedule(engine, 2048, events, chunk=chunk)
            if not np.isfinite(result).all() or not np.any(result):
                raise ValueError('Invalid output')
            return result
        a = render(2048)
        diff = max(float(np.max(abs(render(n)-a))) for n in [*range(1, 66), 257])
        engine.reset()
        if np.any(engine.render(2048)):
            raise ValueError('Stale reset state')
        return diff


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path, nargs=2)
    args = parser.parse_args()
    for backend in ['sse2', 'avx2']:
        for rate in [44100, 48000, 96000]:
            print(json.dumps(dict(backend=backend, rate=rate,
                                  max_error=[compare(p, rate, backend) for p in args.libraries])),
                  flush=True)


if __name__ == '__main__':
    main()
