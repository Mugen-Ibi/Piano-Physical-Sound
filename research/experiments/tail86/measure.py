"""R86. Compare low-order partial recovery with matched local SNR checks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.collect import field, sources
from research.framework.render import Batch

CENTERS = np.arange(120, 1201, 20)
WINDOWS = (100, 140)


def trace(rate, raw, key, width, *, times=CENTERS):
    x, onset, _ = field.align(rate, raw)
    f = 440 * 2**((key - 69) / 12)
    # Use one centre per partial for the entire note. Allow stretch,
    # temperament and stiffness without following later noise peaks.
    attack = x[round(.080 * rate):round(.360 * rate)]
    power = np.sum(abs(np.fft.rfft(attack * np.hanning(len(attack))[:, None], axis=0))**2, axis=1)
    hz = np.fft.rfftfreq(len(attack), 1 / rate)
    mask = np.abs(hz[None] - f * np.arange(1, 5)[:, None]) <= f * .28
    peaks = hz[np.argmax(power * mask, axis=1)]

    n = round(width * rate / 1000)
    w = np.hanning(n)
    starts = np.rint((times - width / 2) * rate / 1000).astype(int)
    samples = x[starts[:, None] + np.arange(n)]
    # If there is no full pre-onset window also 25 ms clear of the
    # trigger, use only the two adjacent bands as the floor.
    end = round(rate * (onset - .025))
    if end >= n:
        samples = np.concatenate((samples, raw[None, end - n:end]), axis=0)
    nfft = 1 << (n * 2 - 1).bit_length()
    half = int(np.rint(23 * nfft / rate))
    centers = np.rint(peaks * nfft / rate).astype(int)
    guards = round(83 * nfft / rate) * np.array([0, -1, 1])
    indices = centers[:, None, None] + guards[:, None] + np.arange(-half, half + 1)
    lr = np.fft.rfft(samples * w[None, :, None], nfft, axis=1)[:, indices] / w.sum()
    middle = (lr[..., 0] + lr[..., 1]) * .5
    side = (lr[..., 0] - lr[..., 1]) * .5
    stereo = (abs(lr[..., 0])**2 + abs(lr[..., 1])**2) * .5
    levels = np.stack([stereo, abs(middle)**2, abs(lr[..., 0])**2, abs(lr[..., 1])**2,
                       abs(side)**2], axis=-1).sum(axis=-2)
    db = 10 * np.log10(np.maximum(1.e-24, levels))
    signal = db[:len(times), :, 0, :]
    floor = db[:len(times), :, 1:, :].max(axis=2)
    if end >= n:
        floor = np.maximum(floor, db[-1, :, 0, :])
    return signal, signal - floor, peaks, end >= n


def detail(signal, snr, late):
    keep = CENTERS >= 400 if late else CENTERS <= 400
    times = CENTERS[keep]
    y = signal[keep]
    recovery = y - np.minimum.accumulate(y, axis=0)
    peak = recovery.argmax(axis=0)
    valley = np.argmin(np.where(np.arange(len(y))[:, None, None] <= peak, y, np.inf), axis=0)
    at_valley = np.take_along_axis(snr[keep], valley[None], axis=0)[0]
    clean = (snr[keep][0] >= 20) & (at_valley >= 10)
    clean &= y[0] >= np.max(y[0, :, 0]) - 40
    centered = times - times.mean()
    residual = y - y.mean(axis=0) - np.einsum('i,j,jhk->ihk', centered, centered, y) / (centered @ centered)
    return clean, np.stack([recovery.max(axis=0), residual.std(axis=0), times[valley], times[peak],
                            y[0], y[-1]-y[0], at_valley], axis=-1)


def study(entry, engines):
    source, key, v, path, pin = entry
    raw_id = field.sha(path)
    if pin and raw_id != pin:
        raise ValueError('Unexpected reference file')
    rate, x = field.read(path)
    if np.array_equal(x[:, 0], x[:, 1]):
        return None
    signals = [(rate, x)]
    hashes = [raw_id]
    for model in engines:
        digest, y = model.tone(key, v)
        signals.append((model.descriptor['rate'], y))
        hashes.append(digest)
    panel = []
    for width in WINDOWS:
        tracks = [trace(r, y, key, width) for r, y in signals]
        for late in (True, False):
            valid, measures = zip(*(detail(s, q, late) for s, q, *_ in tracks))
            panel.append(dict(width=width, late=late, pre=tracks[0][3],
                              hz=np.stack([p for _, _, p, _ in tracks]).round(2).tolist(),
                              keep=np.stack(valid).tolist(),
                              measures=np.stack(measures).round(6).tolist()))
    return dict(source=source, key=key, v=v, hashes=hashes, panel=panel)


def summarize(rows):
    # Count keys only after intersecting valid orders across all three signals.
    for low, high in [(75, 88), (70, 74), (58, 69)]:
        for name in sorted({r['source'] for r in rows}):
            for strong in (True, False):
                batch = [r for r in rows if low <= r['key'] <= high and r['source'] == name
                         and (r['v'] >= 91) == strong]
                if not batch:
                    continue
                keys = sorted({r['key'] for r in batch})
                for index in range(4):
                    p = batch[0]['panel'][index]
                    for h1 in (False, True):
                        band = slice(0, 1) if h1 else slice(1, 4)
                        channels = []
                        for ch in (0, 1):
                            groups = {}
                            for r in batch:
                                panel = r['panel'][index]
                                valid = np.all(np.array(panel['keep'])[:, band, ch], axis=0)
                                if valid.sum() < (1 if h1 else 2):
                                    continue
                                a = np.array(panel['measures'])[:, band, ch, :][:, valid, :]
                                groups.setdefault(r['key'], []).append(np.median(a, axis=1))
                            if not groups:
                                channels.append(None)
                                continue
                            x = np.stack([np.median(q, axis=0) for q in groups.values()])
                            delta = x[:, 1:] - x[:, 0:1]
                            channels.append(dict(keys=sorted(groups), takes=sum(map(len, groups.values())),
                                                 median=np.median(x, axis=0)[:, :4].round(4).tolist(),
                                                 delta=np.median(delta, axis=0)[:, :2].round(4).tolist(),
                                                 below=(delta[:, 0, :2] < 0).sum(axis=0).tolist()))
                        yield dict(keys=[low, high], total=len(keys), name=name, strong=strong,
                                   width=p['width'], late=p['late'], h1=h1, stereo=channels[0], mono=channels[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('sources', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--details', type=Path)
    args = parser.parse_args()
    sources(args.sources)
    engines = [Batch(args.library), Batch(args.library, controls={'room': 0.})]
    entries = [e for split in ('dev', 'b1') for e in field.entries(split) if 58 <= e[1] <= 88
               and (e[2] in (56, 78) or e[2] >= 91 or e[0] == 'Iowa')]
    with ThreadPoolExecutor(2) as pool:
        rows = [row for row in pool.map(lambda e: study(e, engines), entries) if row]
    data = json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()
    if args.details:
        with args.details.open('xb') as stream:
            stream.write(data)
    result = dict(library=field.sha(args.library), n=len(rows),
                  pre=sum(r['panel'][0]['pre'] for r in rows),
                  sha=sha256(data).hexdigest(), groups=list(summarize(rows)))
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')
    print(result['n'], result['pre'], result['sha'])


if __name__ == '__main__':
    main()
