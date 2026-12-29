"""Paired errors (R126, R137) and unnormalised synthesis levels (R139)."""
from collections import defaultdict
import csv

import numpy as np
from scipy.signal import detrend

from research.experiments.voicing07.collect import field
import bass_detail as r23


def low_motion(rate, x, key):
    # Integrated local power around nominal partials. 200 ms windows, 50 ms hop.
    n = round(.2*rate)
    f = np.fft.rfftfreq(n, 1/rate)
    centers = 440*2**((key-69)/12)*np.arange(1, 9)
    bands = [abs(f-fc) <= 20 for fc in centers]
    w = np.hanning(n)
    trajectory = []
    for start in range(100, 2101, 50):
        i = round(start*rate/1000)
        p = np.sum(abs(np.fft.rfft(x[i:i+n].T*w))**2, axis=0)
        if start == 100:
            total = p[(f >= 20) & (f < 16000)].sum()
        trajectory.append([p[band].sum() for band in bands])
    levels = field.db(np.array(trajectory)/total)
    return levels[0], detrend(levels, axis=0).std(axis=0)


def measure(rate, raw, x, key):
    a = field.analyze(rate, raw)
    b = r23.measure(rate, raw, a['onset'], key)
    strength, beat = low_motion(rate, x, key)
    return a, b, strength, beat


def compare(triple):
    # Rows = reference, J, trial. Masks depend exclusively on the recording.
    a, b, strength, beat = zip(*triple)
    def metric(name, z, mask=None):
        z = np.asarray(z).reshape(3, -1)
        if mask is not None:
            z = z[:, mask.ravel()]
        if z.size:
            if not np.isfinite(z).all():
                raise ValueError(name)
            d = z[1:]-z[0]
            yield (name, z.shape[1], *z.mean(1), *abs(d).mean(1))

    for i, name in enumerate(('attack', 'body', 'early', 'fall', 'late', 'tail', 'end')):
        if i != 1:
            yield from metric(name, [t['envelope'][i] for t in a])
        if i in (0, 1, 4):
            erb = [np.maximum(-55., field.db(t['fine'][i])) for t in a]
            yield from metric(name+'_ERB', erb)
    yield from metric('beat', [t['motion'][0] for t in a])
    yield from metric('low_beat', beat, strength[0] > -35)

    high = np.array([t['level'] for t in b])[:, :, 1:]
    conc = np.array([t['concentration'] for t in b])[:, :, 1:]
    motion = detrend(high, axis=1).std(axis=1)
    dip = high[:, 2] - .5*(high[:, 0]+high[:, 4])
    decay = high[:, 1:]-high[:, :1]
    for gate in ('all', 10, 20):
        valid = np.ones_like(high[0], dtype=bool)
        if gate != 'all':
            if b[0]['background'] is None:
                continue
            valid = high[0] > np.array(b[0]['background'])[1:]+gate
            valid &= valid[0].copy()
        prefix = str(gate)+'_'
        yield from metric(prefix+'initial', high[:, 0], valid[0])
        yield from metric(prefix+'later', high[:, 1:], valid[1:])
        yield from metric(prefix+'decay', decay, valid[1:])
        yield from metric(prefix+'early_decay', decay[:, :3], valid[1:4])
        yield from metric(prefix+'late_decay', decay[:, 3:], valid[4:])
        yield from metric(prefix+'concentration', conc, valid)
        yield from metric(prefix+'dip', dip, valid[2] & valid[4])
        yield from metric(prefix+'high_beat', motion, valid.all(0))
        for j, band in enumerate(('2-3', '3-4', '4-6', '6-8')):
            yield from metric(prefix+'decay_'+band, decay[:, :, j], valid[1:, j])


def save(name, header, data):
    name.parent.mkdir(exist_ok=True)
    with name.open('x', newline='', encoding='utf-8') as f:
        out = csv.writer(f)
        out.writerow(header.split())
        out.writerows(data)


def summarize(rows):
    groups = defaultdict(lambda: defaultdict(list))
    for src, k, v, name, n, *z in rows:
        for selector in ('group', 'key='+str(k), 'velocity='+str(v)):
            groups[src, selector, name][k].append([n, *z])
    for (src, sel, metric), by_key in groups.items():
        x = np.array([np.mean(arr, axis=0) for arr in by_key.values()])
        cells = sum(int(r[0]) for arr in by_key.values() for r in arr)
        delta = x[:, -1]-x[:, -2]
        yield (src, sel, metric, len(x), sum(map(len, by_key.values())), cells,
               *x[:, 1:].mean(0), delta.mean(), sum(delta < 0), delta.min(), delta.max())


def absolute(x, key):
    rate = 48000
    metrics = {}
    for window, (a, b) in zip(('on', 'body', 'end'), [field.WINDOWS[j] for j in (0,1,6)], strict=True):
        y = x[48*a:48*b]
        metrics[window] = float(field.db(np.mean(y*y)))
        w = np.hanning(len(y))
        f = np.fft.rfftfreq(len(y), 1/rate)
        pw = np.sum(abs(np.fft.rfft(y.T*w))**2, axis=0) / (len(y)*np.dot(w,w))
        fundamental = 440*2**((key-69)/12)
        keep = (f>=20)&(f<fundamental*8.5)
        for name, mask in [('low', keep), ('high', f>=fundamental*8.5)]:
            metrics[f'{window}_{name}'] = float(field.db(pw[mask].sum()))
        for i in range(1,9):
            mask = abs(f-i*fundamental) <= 20
            metrics[f'{window}_p{i}'] = float(field.db(pw[mask].sum()))
    metrics['ratio'] = metrics['end'] - metrics['body']
    metrics['low_ratio'] = metrics['end_low'] - metrics['body_low']
    metrics['high_ratio'] = metrics['end_high'] - metrics['body_high']
    return metrics


def report(out, label, rows):
    fields = f'ref_mean J_mean {label}_mean J_mae {label}_mae'
    save(out/'notes.csv', 'group key velocity metric cells '+fields, rows)
    save(out/'summary.csv', 'group subset metric keys notes cells '+fields+
         ' change keys_better key_min key_max', summarize(rows))


def report_absolute(out, rows):
    columns = list(rows[0][-1])
    save(out/'levels.csv', 'source key velocity engine '+' '.join(columns),
         ((*tag, *values.values()) for *tag, values in rows))
    grouped = defaultdict(lambda: defaultdict(list))
    for src, key, velocity, label, values in rows:
        grouped[src, label][key].append(list(values.values()))
    means = {pair: np.mean([np.mean(v, axis=0) for v in keys.values()], axis=0)
             for pair, keys in grouped.items()}
    save(out/'summary.csv', 'group contrast '+' '.join(columns),
         ((src, label+'-J', *(avg-means[src, 'J']))
          for (src, label), avg in means.items() if label != 'J'))
