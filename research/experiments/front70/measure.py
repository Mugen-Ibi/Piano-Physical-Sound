"""R70 shared plate study. Read familiar single strikes only, write numbers only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, find_peaks, sosfiltfilt

from research.experiments.voicing07.collect import field
from research.framework.native import Engine


def axes():
    data = Path('engine/acoustics/board.inc').read_text().splitlines()[2:]
    impulse = np.fromstring(''.join(data).rstrip(','), sep=',').reshape(-1, 4) / 8388608
    z = np.fft.rfft(impulse, 48000, axis=0).reshape(-1, 2, 2)
    ms = np.stack([z.mean(axis=2), (z[:, :, 0] - z[:, :, 1]) / 2], axis=2)
    power = np.sum(abs(ms)**2, axis=(1, 2))
    for i in find_peaks(power[:3001], distance=25, prominence=.5)[0]:
        if 150 <= i <= 2000:
            _, v = np.linalg.eigh((ms[i].conj().T @ ms[i]).real)
            yield [int(i), *np.round(v[:, 1] * np.sign(v[0, 1]), 7)]


def describe(rate, y, k):
    def window(a, b):
        return y[round(rate * a / 1000):round(rate * b / 1000)]

    def level(z):
        return field.db(np.mean(z*z))

    f = 440 * 2**((k-69)/12)

    def partials(a, ms, count):
        n = round(rate * ms / 1000)
        i = round(rate * a / 1000)
        w = np.hanning(n)
        z = np.fft.rfft(y[i:i+n] * w[:, None], axis=0) / w.sum()
        freq = np.fft.rfftfreq(n, 1/rate)
        return np.array([np.sum(abs(z[abs(freq-f*h) < .38*f])**2, axis=0) for h in range(1, count+1)])

    trajectory = np.array([field.db(partials(t, 45, 4).sum(axis=1)) for t in range(0, 80, 10)])
    left, right = field.db(partials(20, 100, 8)).T
    ref = level(window(40, 140))
    body = window(20, 200)
    channels = field.db(np.mean(body**2, axis=0))
    return dict(motion=np.mean(abs(np.diff(trajectory, axis=0))), spread=np.std(left-right),
                balance=channels[1]-channels[0], mono=level(body.mean(axis=1))-level(body),
                attack=level(window(0, 20))-ref, hold=level(window(850, 1050))-ref,
                side=level((body[:, 0]-body[:, 1])*.5)-level(body))


def summarize(rows):
    def values(name):
        return np.array([[a[name] for a in r['stats']] for r in rows])

    def error(name):
        v = values(name)
        return np.mean(abs(v[:, 1:]-v[:, :1]), axis=0).round(5).tolist()

    p = np.array([r['onset'] for r in rows])
    return dict(n=len(rows), max_shift_samples=int(np.max(abs(p[:, 1]-p[:, 0]))),
                means={k: values(k)[:, :3].mean(axis=0).round(5).tolist() for k in ('motion', 'spread')},
                mae={k: error(k) for k in rows[0]['stats'][0]})


def study(data, j, f, version):
    rows, probe = [], []
    for key in range(36, 78):
        for v in (102, 100, 67, 34):
            if v == 102 and key % 3 == 1:
                continue
            path = (data/f'build-grand/ref/plath/{key}-f.wav' if v == 102 else
                    data/f'build-rd-ref/bivib/open/{key}-{v}.wav')
            rate, x = field.read(path)
            stats = [describe(rate, field.align(rate, x)[0], key)]
            digest, onset = [field.sha(path)], []
            for model in (j, f):
                raw = model.tone(key, v)
                digest.append(sha256(raw.tobytes()).hexdigest())
                y, t, _ = field.align(48000, raw)
                onset.append(round(t*48000))
                stats.append(describe(48000, y, key))
            if onset[0] == onset[1]:
                stats.append(stats[2])
            else:
                z = sosfiltfilt(butter(3, 20, 'highpass', fs=48000, output='sos'), raw, axis=0)
                stats.append(describe(48000, z[onset[0]:], key))
            rows.append(dict(key=key, velocity=v, stats=stats, sha=digest, onset=onset))
            if v == 102 and key <= 74:
                views = [stats[1]]
                for plate in (1, 0):
                    j.set_parameters(room=0, plate=plate)
                    views.append(describe(48000, field.align(48000, j.tone(key, 102))[0], key))
                j.set_parameters(room=1, plate=1)
                probe.append([[a['motion'], a['spread']] for a in views])
    detail = json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()
    Path(f'artifacts/{version}/details.json').write_bytes(detail)
    out = dict(axes=list(axes()), sha=sha256(detail).hexdigest(), n=len(rows),
               probe=np.mean(probe, axis=0).round(5).tolist(), order=['J', version, version+'_fixed'])
    for v in (102, 100, 67, 34):
        for tag, low, high in [('lower', 36, 45), ('main', 46, 72), ('upper', 73, 77)]:
            group = [r for r in rows if r['velocity'] == v and low <= r['key'] <= high]
            out[f'{tag}_{v}'] = summarize(group)
            if tag == 'main' and v == 100:
                out['other_100'] = summarize([r for r in group if r['key'] % 3 == 1])
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', choices=('F', 'G'))
    parser.add_argument('data', type=Path)
    args = parser.parse_args()
    version = args.version
    with Engine('artifacts/J/v.dll') as before, Engine(f'artifacts/{version}/v.dll') as after:
        print(json.dumps(study(args.data, before, after, version), allow_nan=False))
