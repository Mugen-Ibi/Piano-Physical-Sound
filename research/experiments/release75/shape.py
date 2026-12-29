"""R75. Offline measurement of J and two previously exposed development panels."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from research.experiments.strike48 import cohort
from research.framework.render import Batch, schedule
from research.tools import dampers

MS = np.arange(-60, 401, 10)


def db(power):
    return 10 * np.log10(np.maximum(power, 1e-32))


def shape(rate, signal, stop, key, short=False):
    """Compare power near nominal partials. No onset tracking or tuning on the tail."""
    f = 440 * 2 ** ((key - 69) / 12)
    half = round(.04 * rate)
    starts = np.rint(rate * (stop + MS / 1000)).astype(int) - half
    if starts.min() < 0 or starts.max() + 2 * half > len(signal):
        raise ValueError("Short source")
    frames = signal[starts[:, None] + np.arange(2 * half)]
    nfft = 4 * half
    hz = np.fft.rfftfreq(nfft, 1 / rate)
    fft = np.fft.rfft(frames * np.hanning(2 * half)[None, :, None], nfft, axis=1)
    power = (np.abs(fft) ** 2).mean(axis=2)
    partials = np.array([power[:, abs(hz - n * f) <= min(.42 * f, max(21., .012 * n * f))].sum(axis=1)
                         for n in range(1, 7)])
    start = 50 if short else 0
    base = 50 if short else -60
    span = np.flatnonzero((MS >= start) & (MS <= 200))
    tone = partials.sum(axis=0)
    broad = power[:, (hz >= 20) & (hz <= 5000)].sum(axis=1)

    def relative(x):
        levels = db(x)
        return np.maximum(-32., levels - levels[MS == base])

    def steepest(level):
        drops = level[span] - level[span + 5]
        i = np.argmax(drops)
        return drops[i], span[i]

    level = relative(tone)
    fall, i = steepest(level)
    total = relative(broad)
    tilt = db(partials[2:].sum(axis=0)) - db(partials[:2].sum(axis=0))
    return dict(drop=fall, begin_ms=MS[i], tilt=tilt[i + 5] - tilt[i],
                at150=level[MS == 150].item(), at400=level[-1],
                broad_drop=steepest(total)[0], broad_peak=total[(MS >= start) & (MS <= 160)].max())


def pair(name, key, style, mode, ref, model, shift=0):
    return dict(id=name, key=key, register='low' if key <= 45 else 'middle',
                style=style, mode=mode, shift_ms=shift,
                **{f'{prefix}_{quantity}': round(float(value), 4)
                   for prefix, side in [('real', ref), ('J', model)] for quantity, value in side.items()})


def aalto(root, folder):
    for name, (key, stop, _) in dampers.NOTES.items():
        for mode, (rate, x) in zip(dampers.TIMES, dampers.takes(root / 'build-grand/damp1', name), strict=True):
            f = 440 * 2 ** ((key - 69) / 12)
            filtered = sosfilt(butter(5, [.75 * f, 5000], fs=rate, btype='bandpass', output='sos'), x.astype(float))
            onset = np.flatnonzero(abs(filtered) > .06 * abs(filtered).max())[0] / rate
            sr, pcm = wavfile.read(folder / f'{name}-{mode}.wav')
            model = shape(sr, pcm.mean(axis=1, keepdims=True), .1 + stop, key)
            for shift in (0, -40, 40):
                ref = shape(rate, x.astype(float)[:, None], onset + stop + shift / 1000, key)
                yield pair(name, key, 'C', mode, ref, model, shift)


def maps(root, library):
    m, c = cohort.m, cohort.c
    m.maps.ROOT = root / 'build-rd-ref/maps'
    panel = (root / 'out/rd07/mapsdevr32/results.json').read_bytes()
    if sha256(panel).hexdigest() != cohort.PINS['r32']:
        raise ValueError("Expected R32 panel")
    batch = Batch(library, backend='avx2')
    print(batch.descriptor)
    for row in json.loads(panel)['rows']:
        if row['style'] not in ('NO', 'ST') or row['keys'][0] > 69 or row['flags']:
            continue
        perf, wav, (_, events) = cohort.performance(row)
        (on, _, key, _), = perf.notes
        engine = batch.instance()
        engine.reset()
        rate = batch.descriptor['rate']
        n = round((perf.stop + .65) * rate)
        y = schedule(engine, n, [e for e in events if e.frame < n])
        short = perf.style == 'ST' and not perf.pressed

        def measure(fs, signal):
            offset = c.first_offset(c.highpass(fs, signal), fs, on, background_end=.32)
            if abs(offset) > .055:
                raise ValueError(f'Unexpected alignment for {perf.id}')
            return shape(fs, signal, perf.stop + offset, key, short)

        yield pair(perf.id, key, perf.style, 'pedal_up' if perf.pressed else 'dry',
                   measure(*m.fs.read(wav, seconds=4)), measure(rate, y.astype(float)))


def report(rows):
    values = {}
    for r in rows:
        group = (r['style'], r['mode'], r['register'], r['shift_ms'])
        d = [r['J_' + k] - r['real_' + k] for k in ('drop', 'tilt', 'at150', 'at400', 'broad_drop', 'broad_peak')]
        values.setdefault(group, {}).setdefault(r['key'], []).append(d)
    print("style mode register shift keys takes >=2dB | drop tilt at150 at400 broad_drop broad_peak")
    for group, keys in sorted(values.items()):
        per_key = np.array([np.median(v, axis=0) for v in keys.values()])
        print(*group, len(keys), sum(map(len, keys.values())), sum(per_key[:, 0] >= 2),
              '|', *np.round(np.median(per_key, axis=0), 2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('panel', choices=['C', 'maps'])
    parser.add_argument('root', type=Path)
    parser.add_argument('source', type=Path, help="dampers.py --keep folder for C or J library for MAPS")
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    rows = list((aalto if args.panel == 'C' else maps)(args.root, args.source))
    report(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
