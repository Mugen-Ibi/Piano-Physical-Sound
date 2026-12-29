"""R106. Compare bounded silent preparation with a continuous score-only render."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter

import numpy as np

from research.framework.native import CONTROL, NOTE_OFF, NOTE_ON, Engine, Event, Library

CLI_HASH = '6d054b4bc5bab058d64204fa4b86fb5b60ea6febe72e55dda5bbc4fc1c331626'
DLL_HASH = '60b05ba9a40725ad04d59334950abbc7428e9ef76b3a2778dc077111b0056f98'
RATE = 48000
LOOKBACKS = (0., .125, 1.6, 4., 8.)
WINDOWS = (20, 500)
MOON = 'moonlight-iii'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def frame(seconds):
    # All scores start at nonnegative times, as in Host::State::render.
    return math.floor(seconds * RATE + .5)


def beat(mark):
    if ':' not in mark:
        return float(mark)
    bar, position = mark.split(':')
    return (int(bar) - 1) * 4 + float(position) - 1


def times(path):
    """Recover unrounded times for these two 4/4 scores only. See score/text.cpp."""
    lines = [line.split() for line in path.read_text(encoding='utf-8').splitlines()
             if line.strip() and not line.startswith('#')]
    beats, times_s, speeds = [0.], [0.], [120.]

    def seconds(x):
        i = bisect_right(beats, x) - 1
        return times_s[i] + (x - beats[i]) * 60 / speeds[i]

    for row in lines:
        if row[0] == 'tempo':
            x = beat(row[1])
            if x < beats[-1]:
                raise ValueError('Expected ordered tempo map')
            times_s.append(seconds(x))
            beats.append(x)
            speeds.append(float(row[2]))

    stamps, markers, previous = [], [], {}
    for row in lines:
        if row[0] == 'n':
            start = beat(row[1])
            delay = float(row[6]) / 1000 if len(row) > 6 else 0.
            gate = float(row[7]) if len(row) > 7 else 1.
            pair = [seconds(start) + delay, seconds(start + float(row[3]) * gate) + delay]
            stamps.extend(pair * len(row[2].split(',')))
        elif row[0] in ('pedal', 'soft', 'sostenuto'):
            stamps.append(seconds(beat(row[1])))
        elif row[0] == 'sweep':
            name = row[1]
            start, end = map(beat, row[2:4])
            a, b = map(int, row[4:6])
            n = min(192, max(2, math.ceil((end - start) * 96)))
            if previous.get(name) != start:
                stamps.append(seconds(start))
            previous[name] = end
            last = a
            for i in range(1, n):
                x = i / n
                value = math.floor(a + x*x*(3 - 2*x)*(b - a) + .5)
                if value != last and value != b:
                    stamps.append(seconds(start + x * (end - start)))
                last = value
            stamps.append(seconds(end))
        elif row[0] == 'section':
            markers.append((row[1], seconds(beat(row[1]))))
        elif row[0] == 'end':
            duration = seconds(beat(row[1]))
    return sorted(stamps), markers, duration


def load(cli, name):
    path = Path('examples') / (name + '.piano')
    stamps, markers, duration = times(path)
    raw = subprocess.check_output([str(cli), 'events', str(path)], timeout=30)
    source = [json.loads(line) for line in raw.splitlines()]
    if (len(markers), len(source)) != ((27, 32897) if name == MOON else (6, 261)):
        raise ValueError('Unexpected edition')
    cases = markers + [('chord', 409.25), ('tail', 411.3)] if name == MOON else [
        ('sustain', 6.), ('held', 8.5), ('sostenuto', 13.), ('undamped', 20.)]
    events = []
    for t, (rounded, kind, key, value) in zip(stamps, source, strict=True):
        if abs(t - rounded) > 5.01e-10:
            raise ValueError((name, t, rounded))
        events.append((t, frame(t), (NOTE_OFF, NOTE_ON, CONTROL)[kind], key, value))
    meta = dict(score_sha256=digest(path), events_sha256=sha256(raw).hexdigest(), events=len(source),
                duration_s=duration, cli_rounding_frame_changes=sum(
                    frame(t) != frame(e[0]) for t, e in zip(stamps, source, strict=True)))
    return events, cases, meta


def begin(engine, events, offset):
    """preparePlayback on seconds, then Host::State::begin without live keys."""
    engine.reset()
    keys, captured, soft, cc = ([0] * 128 for _ in range(4))
    idx = 0
    for seconds, _, kind, k, v in events:
        if seconds >= offset:
            break
        idx += 1
        if kind == CONTROL:
            if k == 66:
                if v < 64:
                    captured = [0] * 128
                elif cc[66] < 64:
                    captured = keys.copy()
            cc[k] = v
        elif kind == NOTE_ON:
            keys[k], soft[k] = v, cc[67]
        else:
            keys[k] = 0

    # Immediate C calls do not advance the instrument by a dummy frame.
    lib, handle = engine.lib, engine._owned()
    controls = {64: 0, 66: 0, 67: 0}

    def pedal(n, value):
        if controls[n] != value:
            lib.check(lib.control(handle, n, value))
            controls[n] = value

    pedal(64, cc[64])
    for latched in (True, False):
        if not latched:
            pedal(66, cc[66])
        for k in range(21, 109):
            if keys[k] and bool(captured[k]) == latched:
                pedal(67, soft[k])
                lib.check(lib.note_on(handle, k, keys[k]))
    pedal(67, cc[67])
    return idx, sum(bool(v) for v in keys)


def render(engine, events, idx, pos, end, grid):
    out = np.empty((end - pos, 2), dtype=np.float32)
    base = pos
    edge = bisect_right(grid, pos)
    while pos < end:
        stop = min(grid[edge], end)
        block = []
        while idx < len(events) and events[idx][1] < stop:
            _, stamp, kind, key, value = events[idx]
            block.append(Event(stamp - pos, kind, key, value))
            idx += 1
        engine.process_into(out[pos-base:stop-base], block)
        pos = stop
        edge += 1
    return out, idx


def nonfinite(audio):
    count = int(audio.size - np.count_nonzero(np.isfinite(audio)))
    if count:
        raise ValueError(f'{count} nonfinite samples')
    return count


def db(x):
    return 20 * math.log10(x) if x else None


def rms(x):
    return math.sqrt(np.mean(x*x))


def compare(reference, candidate, ms):
    n = ms * RATE // 1000
    a, b = reference[:n].astype(np.float64), candidate[:n].astype(np.float64)
    ref, test, err = rms(a), rms(b), rms(b-a)
    rel = err / ref if ref else None
    return dict(ref_rms=ref, ref_dbfs=db(ref), test_rms=test, test_dbfs=db(test),
                error_rms=err, error_dbfs=db(err), relative=rel, relative_db=db(rel),
                exact=bool(np.array_equal(a, b)), silent=not test)


def measure(engine, events, cases, meta):
    total = frame(meta['duration_s'] + 4)
    width = WINDOWS[-1] * RATE // 1000
    cuts = {frame(max(0., t - w)) for _, t in cases for w in LOOKBACKS}
    grid = sorted(set(range(0, total, 480)) | cuts | {frame(t) + width for _, t in cases} | {total})
    start = perf_counter()
    engine.reset()
    reference, consumed = render(engine, events, 0, 0, total, grid)
    meta.update(reference_s=perf_counter() - start, reference_frames=total,
                reference_nonfinite=nonfinite(reference), reference_sha256=sha256(reference).hexdigest())
    if consumed != len(events) or engine.state()['frames'] != total:
        raise RuntimeError('incomplete reference')
    print(f"reference {total} frames in {meta['reference_s']:.3f} s", flush=True)
    for label, t in cases:
        target = frame(t)
        ref = reference[target:target+width]
        if len(ref) != width:
            raise ValueError('insufficient reference')
        for lookback in LOOKBACKS:
            cut = max(0., t - lookback)
            origin = frame(cut)
            start = perf_counter()
            idx, restored = begin(engine, events, cut)
            warm, idx = render(engine, events, idx, origin, target, grid)
            prep_ms = (perf_counter() - start) * 1000
            state = engine.state()
            if state['frames'] != target - origin:
                raise RuntimeError('preparation frame count')
            candidate, _ = render(engine, events, idx, target, target + width, grid)
            row = dict(label=label, target_s=t, target_frame=target, lookback_s=lookback,
                       origin_frame=origin, restored=restored, pre_target=state, prep_ms=prep_ms,
                       warm_nonfinite=nonfinite(warm), candidate_nonfinite=nonfinite(candidate))
            for ms in WINDOWS:
                row[str(ms)] = compare(ref, candidate, ms)
            if not origin and not row['500']['exact']:
                raise RuntimeError('render from frame zero differs')
            yield row


def summarize(rows):
    # Exclude the opening and the six purposefully selected diagnostic points.
    sections = [r for r in rows if ':' in r['label'] and r['target_frame']]
    result = []
    for ms in map(str, WINDOWS):
        cold = {r['label']: r[ms]['error_rms'] for r in sections if not r['lookback_s']}
        for lookback in LOOKBACKS:
            part = [r for r in sections if r['lookback_s'] == lookback]
            if len(part) != 26 or len(cold) != 26:
                raise ValueError('missing section')
            errors = [r[ms]['error_rms'] for r in part]
            relative = [r[ms]['relative'] for r in part]
            result.append(dict(ms=int(ms), lookback_s=lookback, n=len(part),
                               error_median_dbfs=db(median(errors)), error_max_dbfs=db(max(errors)),
                               relative_median_db=db(median(relative)), relative_max_db=db(max(relative)),
                               worse_than_cold=sum(r[ms]['error_rms'] > cold[r['label']] for r in part),
                               exact=sum(r[ms]['exact'] for r in part),
                               prep_median_ms=median(r['prep_ms'] for r in part),
                               prep_max_ms=max(r['prep_ms'] for r in part)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('cli', 'dll', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    args = parser.parse_args()
    if digest(args.cli) != CLI_HASH or digest(args.dll) != DLL_HASH:
        raise ValueError('unexpected binaries')
    args.out.mkdir(exist_ok=False)
    library = Library(args.dll)
    meta = dict(cli_sha256=CLI_HASH, dll_sha256=DLL_HASH, script_sha256=digest(Path(__file__)),
                plan_sha256=digest(Path(__file__).with_name('plan.md')), version=library.version_text,
                python=sys.version, numpy=np.__version__, rate=RATE, channels=2, block=480, scores={})
    rows = []
    with Engine(library, RATE) as engine, (args.out / 'rows.jsonl').open('x', encoding='utf-8') as stream:
        meta.update(params=engine.parameters(), backend=engine.state()['backend'])
        for name in (MOON, 'inside'):
            events, cases, score_meta = load(args.cli.resolve(strict=True), name)
            meta['scores'][name] = score_meta
            for row in measure(engine, events, cases, score_meta):
                row['score'] = name
                rows.append(row)
                print(json.dumps(row, allow_nan=False), file=stream, flush=True)
            print(f'{name}: {len(cases)} targets complete', flush=True)
    meta['summary'] = summarize(rows)
    (args.out / 'summary.json').write_text(json.dumps(meta, indent=2, allow_nan=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
