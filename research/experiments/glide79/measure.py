"""R79. Paired early partial motion on exactly the existing R69 development set."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from research.experiments.voicing07.collect import field, sources


def nominal(key):
    return 440 * 2**((key - 69) / 12)


def track(rate, y, key):
    """R07 reassignment, with window-gain normalization across lengths."""
    f, b, _ = field.acoustics.estimate_partials(y, rate, nominal(key))
    if not f or abs(1200*np.log2(f/nominal(key))) > 55:
        return None
    n = np.arange(1, 5)
    centers = n*f*np.sqrt((1 + (b or 0)*n*n)/(1 + (b or 0)))
    freq, power = [], []
    for start, factor in ((.008, 1.), (.020, 1.5)):
        length = round(rate * factor * max(.036, 6/nominal(key)))
        t = np.arange(length)
        u = np.pi*t/(length-1)
        w = np.sin(u)**4
        slope = -4*np.pi*np.sin(u)**3*np.cos(u)*rate/(length-1)
        osc = np.exp(-2j*np.pi*centers[:, None]*t/rate)
        frames = np.stack([y[i:i+length] for i in np.rint(rate*np.array([start, .18, .65])).astype(int)])
        a, d = (osc*w) @ frames, (osc*slope) @ frames
        p = (abs(a)**2).sum(axis=2)
        shift = (d*a.conj()).imag.sum(axis=2)/(2*np.pi*np.maximum(p, 1e-30))
        freq.append(centers + shift)
        power.append(p / w.sum()**2)
    return np.array(freq), np.array(power)


def compare(*takes):
    """Return motion for each take, window, interval and partial group."""
    if any(t is None for t in takes):
        return None
    hz, p = map(np.stack, zip(*takes))
    valid = (p >= .001*p.max(axis=(1, 2, 3), keepdims=True)).all(axis=(0, 1, 2))
    if not valid[0] or valid.sum() < 3:
        return None
    h = hz[..., valid]
    if not np.all(h > 0):
        raise ValueError('Nonpositive partial frequency')
    fall = 1200*np.log2(h[:, :, :-1] / h[:, :, 1:])
    return np.stack([fall[..., 0], np.median(fall[..., 1:], axis=-1),
                     np.median(fall, axis=-1)], axis=-1)


def controls():
    """Fixed, known three-cent decay and two fixed frequencies per order."""
    rng = np.random.default_rng(79)
    trials = defaultdict(list)
    for key in range(45, 67):
        for rate in (44100, 48000):
            t = np.arange(round(1.21*rate))/rate
            n = np.arange(1, 5)[:, None]
            omega = 2*np.pi*nominal(key)*n*np.sqrt(1 + .0002*(n*n-1))
            phase = rng.uniform(-np.pi, np.pi, (4, 1))
            a = np.exp(-2.5*t)/n

            def test(name, signals, expected=0):
                stereo = np.repeat(signals.sum(axis=0)[:, None], 2, axis=1)
                m = compare(track(rate, stereo, key))
                if m is None and name == 'pair':
                    return  # A beat null can remove a line.
                if m is None:
                    raise ValueError((name, key, rate, 'partial mask'))
                trials[name].append(abs(m[0, :, 0, 2] - expected))

            base = omega*t + phase
            test('fixed', a*np.sin(base))
            # Frequency excess is constant to 105 ms, then decreases linearly to zero.
            r = np.clip(t - .105, 0, .015)
            displacement = (2**(3/1200)-1)*(np.minimum(t, .120) - r*r/.030)
            test('drop', a*np.sin(base + omega*displacement), 3)
            for _ in range(4):
                offset = rng.uniform(-np.pi, np.pi, (4, 1))
                other = .6*np.exp(-t)/n*np.sin(omega*t*2**(-3/1200) + offset)
                test('pair', a*np.sin(base) + other)
    result = {name: np.percentile(rows, 90 if name == 'pair' else 95, axis=0)
              for name, rows in trials.items()}
    if max(result['fixed'].max(), result['drop'].max()) > .1:
        raise ValueError(result)
    result['pairs_kept'] = len(trials['pair'])
    return result


def measure(entry, exe, workspace):
    source, key, velocity, path, expected = entry
    if expected and field.sha(path) != expected:
        raise ValueError(path.name)

    def analyze(wav):
        rate, raw = field.read(wav)
        y, _, _ = field.align(rate, raw)
        return track(rate, y, key)

    dest = workspace/f'{source}-{key}-{velocity}.wav'
    subprocess.run([str(exe), 'tone', str(key), str(velocity), '3', str(dest)],
                   check=True, stdout=subprocess.DEVNULL)
    return source, key, velocity, compare(analyze(path), analyze(dest))


def rounded(x):
    return np.round(x, 4).tolist()


def stats(rows, threshold):
    keys = defaultdict(list)
    for key, value in rows:
        if value is not None:
            ref, model = value
            keys[key].append(np.stack([ref, model, ref - model]))
    result = dict(n=len(rows), kept=sum(map(len, keys.values())),
                  keys=len(set(k for k, _ in rows)), used=len(keys))
    if not keys:
        return result
    data = np.stack([np.median(items, axis=0) for items in keys.values()])
    delta = data[:, 2, :, 0, :]
    joint = (delta[:, :, :2] > 0).all(axis=2).sum(axis=0)
    gap = np.median(delta, axis=0)
    sensitivity = np.median(abs(delta[:, 0, 2] - delta[:, 1, 2]))
    ok = (3*len(keys) >= 2*result['keys'] and (3*joint >= 2*len(keys)).all()
          and (gap[:, 2] > np.maximum(sensitivity, threshold)).all())
    result.update(both_positive=joint.tolist(), sensitivity=rounded(sensitivity), passes=bool(ok),
                  early=rounded(np.median(data[:, :2, :, 0, 2], axis=0)),
                  gap=rounded(gap), later_gap=rounded(np.median(data[:, 2, :, 1, :], axis=0)))
    return result


def main(args):
    control = controls()
    if args.root is None:
        print(control)
        return
    sources(args.root)
    exe = args.root.resolve() / 'artifacts/v70checked/Atelier/atelier.exe'
    checksum = field.sha(exe)
    if checksum != '031bcdb78561120eb84c3cfb51d39df87ad68c32fff59cd2d22c314f3af04d63':
        raise ValueError('Expected the checked J CLI')
    entries = [e for split in ('dev', 'b1') for e in field.entries(split) if 31 <= e[1] <= 76]
    if len(entries) != 514:
        raise ValueError('Unexpected development set')
    out = Path('artifacts/glide79')
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=out) as scratch, ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda e: measure(e, exe, Path(scratch)), entries))
    groups = {}
    for source in ('Plath', 'Iowa', 'BiVib'):
        for register, lo, hi in (('low', 31, 44), ('main', 45, 66), ('upper', 67, 76)):
            for level, a, b in [('p', 1, 45), ('m', 46, 90), ('f', 91, 127)]:
                items = [(k, value) for s, k, v, value in rows if s == source and lo <= k <= hi and a <= v <= b]
                if items:
                    groups[f'{source}-{register}-{level}'] = stats(items, control['pair'])
    meta = dict(n=len(entries), cli=checksum, controls={k: rounded(v) for k, v in control.items()})
    lines = [json.dumps(k)+': '+json.dumps(v, allow_nan=False) for k, v in groups.items()]
    report = json.dumps(meta, allow_nan=False)[:-1]+', "groups": {\n  '+',\n  '.join(lines)+'\n}}\n'
    (out/'summary.json').write_text(report, encoding='utf8')
    for name, group in groups.items():
        if name.endswith('main-f'):
            print(name, group)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, nargs='?', help='Existing data root. Omit for synthetic controls.')
    main(parser.parse_args())
