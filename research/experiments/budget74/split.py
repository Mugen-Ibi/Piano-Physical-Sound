"""Verify identical outputs within each partition, at changing chord and pedal timing."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from research.framework.native import Engine, Event
import numpy as np


def run(before, trial, rate, backend):
    digest = sha256()
    samples = 0
    with Engine(before, rate, backend) as a, Engine(trial, rate, backend) as b:
        for width in (1, 7, 31, 64, 145, 257):
            for api in (a,b):
                api.reset()
            for i in range(4):
                events = []
                for j,k in enumerate((29,31,35,40,49,52,57,60,64,69,74,80)):
                    events += [Event.cc(0,67,25+(k*7+i*13)%103), Event.on(0,k,20+(k*17+i*43)%108)]
                n = 1024
                while n:
                    frames = min(n,width)
                    x, y = (api.render(frames, events) for api in (a,b))
                    if not np.isfinite(x).all() or x.tobytes() != y.tobytes() or a.state() != b.state():
                        raise ValueError((rate,backend,width,i,n))
                    digest.update(x)
                    samples += frames
                    n -= frames
                    events = []
    return dict(rate=rate,backend=backend,samples=samples,sha256=digest.hexdigest())


if __name__ == '__main__':
    result = [run(*sys.argv[1:3],r,b) for b in ['avx2','sse2'] for r in [44100,48000,88200,96000]]
    Path(sys.argv[3]).write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
