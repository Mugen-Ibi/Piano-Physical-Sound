"""V07. Native paired timing and state tests on held and repeated chords."""
import argparse
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from research.framework.native import Engine, Event
from research.framework.render import schedule
from .collect import field


def verify(old, new, rate):
    for k in range(21, 56):
        for v in (34, 78, 111):
            if not np.array_equal(old.tone(k, v, .32), new.tone(k, v, .32)):
                raise AssertionError((rate, k, v, 'unexpected bass change'))
    notes = (57, 60, 68, 69, 74, 78, 82, 88, 94, 100, 105, 108)
    events = [Event.cc(0, 64, 127)]
    for pos, velocity in [(0, 103), (2411, 42), (3751, 98), (6523, 74)]:
        events.extend(Event.on(pos, k, velocity) for k in notes)
        events.extend(Event.off(pos+1145, k) for k in notes)
    events.append(Event.cc(9721, 64, 0))
    if new.state()['sample_rate'] != rate:
        raise AssertionError('Unexpected rate')
    def run(chunk):
        new.reset()
        return schedule(new, rate, events, chunk=chunk)
    a = run(64)
    b = run(257)
    if not np.isfinite(a).all() or abs(a).max() > .991 or not np.array_equal(a, run(64)):
        raise AssertionError('Invalid or nondeterministic output')
    err = float(np.max(abs(a-b)))
    if not err < 1e-6:
        raise AssertionError(f'Block-dependent output at {rate}: {err}')
    new.reset()
    silence = new.render(4096)
    if np.any(silence):
        raise AssertionError('Stale reset state')
    return dict(rate=rate, bass_equal=105, repeat_difference=err, peak=float(abs(a).max()))


def timing(engine, repeat, notes, blocks, frames):
    engine.reset()
    buf = np.empty((frames, 2), np.float32)
    on = [Event.on(0, k, 70) for k in notes]
    off = [Event.off(0, k) for k in notes]
    times = np.empty(blocks)
    for i in range(-100, blocks):
        events = on if i == -100 else ()
        if repeat and i > -100 and i % 64 in (0, 32):
            events = on if i % 64 == 0 else off
        t = perf_counter_ns()
        engine.process_into(buf, events)
        if i >= 0:
            times[i] = (perf_counter_ns() - t) / 1000
    return times


def cost(old, new, rate, notes, repeat, blocks=960, frames=64):
    data = [[], []]
    for j in (0, 1, 1, 0, 1, 0, 0, 1):
        data[j].append(timing([old, new][j], repeat, notes, blocks, frames))
    out = dict(rate=rate, frames=frames, keys=len(notes), repeat=repeat,
               blocks=blocks*4, deadline_us=round(1.e6*frames/rate, 3))
    for key, views in zip(['old', 'new'], data):
        x = np.stack(views)
        out[key] = dict(mean_us=round(float(x.mean()), 3), p99_us=round(float(np.percentile(x, 99)), 3),
                        late=int((x > 1.e6*frames/rate).sum()), runs_us=x.mean(axis=1).round(3).tolist())
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    data = dict(sha=list(map(field.sha, [args.before, args.candidate])), checks=[], cost=[])
    for rate in (44100, 48000, 96000):
        with Engine(args.before, rate) as old, Engine(args.candidate, rate) as new:
            data['backend'] = new.state()['backend']
            data['checks'].append(verify(old, new, rate))
            if rate != 44100:
                for notes, repeat in [(range(21, 109), False), (range(21, 109), True), (range(76, 100), True)]:
                    row = cost(old, new, rate, notes, repeat)
                    data['cost'].append(row)
                    print(row, flush=True)
    with args.output.open('x', encoding='utf8') as report:
        json.dump(data, report, allow_nan=False, indent=2)
        report.write('\n')


if __name__ == '__main__':
    main()
