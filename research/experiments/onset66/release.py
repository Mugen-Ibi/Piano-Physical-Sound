"""R66 follow-up. Check if the longer sound after key release remains without pedal."""
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.collect import field
from research.framework.native import Engine, Event
from research.framework.render import schedule

RATE = 48000
OFF = round(.165 * RATE)


def note(engine, key, velocity):
    engine.reset()
    x = schedule(engine, RATE, [Event.on(0, key, velocity), Event.off(OFF, key)])
    level = []
    for a, b in ((.15, .25), (.60, .75)):
        frame = x[OFF+round(a*RATE):OFF+round(b*RATE)].astype(float)
        p = np.sum(abs(np.fft.rfft(frame.T * np.hanning(len(frame))))**2, axis=0)
        peak = round(np.fft.rfftfreq(len(frame), 1/RATE)[np.argmax(p)], 2)
        level.append([float(field.db(np.mean(frame**2))), peak])
    return level


def report(old, new, velocity):
    keys = list(range(27, 77))
    rows = np.array([[note(m, k, velocity) for m in (old, new)] for k in keys])
    out = {}
    for i, tag in enumerate(('early', 'late')):
        level = rows[:, :, i, 0]
        delta = level[:, 1]-level[:, 0]
        order = np.argsort(-delta)
        out[tag] = dict(median=round(float(np.median(delta)), 4), over3=int((delta>3).sum()),
                        worst=[dict(key=keys[j], dbfs=level[j].round(4).tolist(), hz=rows[j, :, i, 1].tolist())
                               for j in order[:3]])
    return out


if __name__ == '__main__':
    with Engine(Path('artifacts/J/v.dll'), RATE) as j, Engine(Path('artifacts/S/v.dll'), RATE) as s:
        print(json.dumps({v: report(j, s, v) for v in (34, 78, 102)}, allow_nan=False))
