"""R69. Native J/I checks and Aalto's six development recordings."""
import argparse
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.check import cost
from research.framework.native import Engine, Event
from research.framework.render import schedule
from research.tools import dampers


def release(models, recordings):
    result = {}
    for idx, mode in enumerate(dampers.TIMES):
        rows = []
        for name, (key, off, _) in dampers.NOTES.items():
            target = dampers.takes(recordings, name)[idx]
            refs = [dampers.response(target, name, mode, True, t) for t in (-40, 0, 40)]
            pred = []
            for model in models:
                model.reset()
                events = [Event.cc(0, 64, (0, 64, 127)[idx]), Event.on(4800, key, 76),
                          Event.off(round(48000*(.1+off)), key), Event.cc(124800, 64, 0)]
                x = schedule(model, 144000, events)[4800:]
                pred.append(dampers.response((48000, x), name, mode))
            rows.append(abs(np.maximum(-32, np.array(refs)[:, None])-np.maximum(-32, pred)))
        result[mode] = np.mean(rows, axis=(0, 3)).round(5).tolist()
    return result


def dynamics(model):
    out = []
    for k in range(31, 70):
        row = []
        for v in range(1, 128):
            signal = model.tone(k, v, .2).astype(float)
            if not np.isfinite(signal).all() or abs(signal).max() > .991:
                raise ValueError((k, v))
            row.append([np.mean(signal[:960]**2), np.mean(signal[960:]**2)])
        out.append(row)
    levels = 10*np.log10(out)
    d = np.diff(levels, axis=1)
    j = abs(np.diff(levels[:, :, 1], axis=0))
    k, v = np.unravel_index(d[:, :, 1].argmin(), d.shape[:2])
    return dict(inversions=(d < 0).sum(axis=(0, 1)).tolist(), severe=int((d[:, :, 1] < -.05).sum()),
                worst_step=[int(k+31), int(v+2), round(float(d[k, v, 1]), 5)],
                over6=int((j > 6).sum()), jump=round(float(j.max()), 5),
                span=round(float(np.mean(levels[:, -1, 1]-levels[:, 0, 1])), 5))


def states(rate, old, new):
    outside = [k for k in range(21, 109) if k <= 31 or k >= 69]
    for key in outside:
        for v in (34, 78, 111):
            if not np.array_equal(old.tone(key, v, .2), new.tone(key, v, .2)):
                raise ValueError((rate, key, v))
    notes = (27, 36, 48, 51, 54, 57, 60, 61, 66, 69, 74, 84)
    events = [Event.cc(0, 64, 127)]
    for pos, velocity in ((0, 103), (2411, 42), (3751, 98), (6523, 74)):
        events.extend(Event.on(pos, k, velocity) for k in notes)
        events.extend(Event.off(pos+1145, k) for k in notes)
    events.append(Event.cc(9721, 64, 0))

    def render(chunk):
        new.reset()
        return schedule(new, rate, events, chunk=chunk)

    x = render(64)
    assert np.array_equal(x, render(64)) and np.isfinite(x).all() and abs(x).max() < .991
    error = float(abs(x-render(257)).max())
    assert error < 1e-6
    new.reset()
    assert not np.any(new.render(4096))
    return dict(rate=rate, unchanged=len(outside)*3, peak=float(abs(x).max()), repeat_error=error)


def main(libraries, recordings, output):
    record = dict(check=[], cost=[])
    for rate in (44100, 48000, 96000):
        with Engine(libraries/'J.dll', rate) as old, Engine(libraries/'I.dll', rate) as new:
            record['backend'] = new.state()['backend']
            record['check'].append(states(rate, old, new))
            if rate == 48000:
                record['release'] = release((old, new), recordings)
                record['dynamics'] = [dynamics(m) for m in (old, new)]
            if rate > 44100:
                record['cost'].extend(cost(old, new, rate, keys, True)
                                      for keys in (range(42, 66), range(21, 109)))
    with output.open('x', encoding='utf8') as f:
        json.dump(record, f, indent=2, allow_nan=False)
        f.write('\n')
    print(record)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path)
    parser.add_argument('recordings', type=Path)
    parser.add_argument('output', type=Path)
    main(**vars(parser.parse_args()))
