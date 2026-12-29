"""R141. Development trajectories, background gates and centre sensitivity."""
from collections import defaultdict

import numpy as np
from scipy.fft import rfft
from scipy.signal import butter, sosfiltfilt

from .metrics import field, r23, save

WINDOWS = [(20, 200), (300, 500), (600, 800), (850, 1050), (1100, 1300),
           (1350, 1550), (1600, 1800), (1850, 2050), (2100, 2450)]
LABELS = ['ref', 'J', 'W', 'K']
SHIFTS = ['nominal', 'minus8', 'plus8', 'refpeak']
PARTIALS = ['H'+str(i) for i in range(9, 17)]
SETS = {'whole': ['whole'], 'above8.5': ['above8.5'], 'H9-16': PARTIALS,
        'H13-15': PARTIALS[4:7], **{p: [p] for p in PARTIALS}}


def measure(rate, raw, x, start, k, label, background):
    # R130 stretched first partial and fixed-fundamental dispersion, MIDI 34–40.
    u = (k-33)/12
    B = 59e-6*np.exp(.47635*u*u)
    f1 = 55*2**(u + (5*u - 8)/1200)
    n = np.arange(9, 17)
    centers = f1*n*np.sqrt((1+B*n**2)/(1+B))
    segments = [x[round(a*rate/1000):round(b*rate/1000)] for a, b in WINDOWS]
    if background:
        i = round(start*rate)
        a, b = (max(0, i+round(ms*rate/1000)) for ms in r23.NOISE)
        hp = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
        segments.append(hp[a:b])
    # Shape (4 shifts, 8 partials). The peak sensitivity moves reference bands only.
    fc = centers[None, :]+np.array([[0], [-8], [8], [0]])
    levels = []
    for t, y in enumerate(segments):
        w = np.hanning(len(y))
        p = np.sum(abs(rfft(y.T*w, n=rate))**2, axis=0)/(rate*(w@w))
        if t == 0:
            if label == 'ref':
                for n, c in enumerate(centers):
                    lo, hi = int(np.ceil(c-20)), int(np.floor(c+20))+1
                    fc[-1, n] = lo+np.argmax(p[lo:hi])
            # Exactly 40 bins for all centers within [center-20,center+20).
            left = np.ceil(fc-20).astype(int)
            indices = left[:, :, None]+np.arange(40)
        broad = np.sum(abs(np.fft.rfft(y.T*w))**2, axis=0)/(len(y)*(w@w))
        f = np.fft.rfftfreq(len(y), 1/rate)
        above = broad[f >= 8.5*440*2**((k-69)/12)].sum()
        levels.append(field.db(np.r_[np.mean(y*y), above, p[indices].sum(axis=2).ravel()]))
    return np.asarray(levels), fc


def rows(tag, trajectories, fc):
    ref = trajectories[0]
    z = np.array([x[:len(WINDOWS)] for x in trajectories])
    if not np.isfinite(z).all():
        raise ValueError(tag)
    names = [('whole', 'full', ''), ('above8.5', 'full', '')]
    names += [(line, shift, fc[j, n]) for j, shift in enumerate(SHIFTS)
              for n, line in enumerate(PARTIALS)]
    for m, (line, shift, hz) in enumerate(names):
        bg = ref[-1, m] if len(ref) > len(WINDOWS) else ''
        for t, (a, b) in enumerate(WINDOWS):
            yield (*tag, line, shift, hz, a, b, bg, *z[:, t, m])


def scores(db, valid, pooled):
    # note x partial x time x source. Only the recording selects lines.
    if pooled:
        energy = (10**(db/10)*valid[:, :, None, None]).sum(axis=1)
        db = 10*np.log10(np.maximum(energy, 1.e-100))[:, None, :, :]
    values = db[:, :, 1:]-db[:, :, :1]
    z = np.concatenate([values, abs(values[..., 1:]-values[..., :1])], axis=3)
    if pooled:
        return z[:, 0]
    count = np.maximum(valid.sum(axis=1), 1)
    return (z*valid[:, :, None, None]).sum(axis=1)/count[:, None, None]


def epochs(data, gates):
    windows = [str(a) for a, b in WINDOWS[1:]]
    db = data[..., :4]
    above = db[..., 0]-data[..., 4]
    for gate in gates:
        ok = np.ones_like(above, dtype=bool) if gate == 'all' else above > int(gate)
        ok &= ok[:, :, :1].copy()
        for cohort in (['fixed'] if gate == 'all' else ['fixed', 'single']):
            for method in (['line', 'power'] if db.shape[1] > 1 else ['line']):
                prefix = [gate, cohort, method]
                if cohort == 'fixed':
                    valid = ok.all(axis=2)
                    z = scores(db, valid, method == 'power')
                    for t, name in enumerate(windows):
                        yield [*prefix, name], valid, z[:, t]
                    yield [*prefix, 'before_end'], valid, z[:, :-1].mean(axis=1)
                    yield [*prefix, 'all8'], valid, z.mean(axis=1)
                else:
                    for t, name in enumerate(windows):
                        valid = ok[:, :, 1+t]
                        yield [*prefix, name], valid, scores(db, valid, method == 'power')[:, t]


def report(out, levels):
    save(out/'levels.csv', 'group key velocity band center ref_Hz start_ms stop_ms bg_dB ref J W K', levels)
    table = defaultdict(list)
    for src, k, v, band, center, hz, a, b, bg, *db in levels:
        table[src, center, band, k, v].append([*db, np.nan if bg == '' else bg])
    summary, detail = [], []
    for src in ('Plath', 'Iowa', 'BiVib'):
        notes = sorted({(k, v) for s, c, b, k, v in table if s == src})
        keys = np.array([k for k, v in notes])
        gates = ['all'] if src == 'BiVib' else ['all', '10', '20']
        for band, lines in SETS.items():
            for center in (['full'] if band in ['whole', 'above8.5'] else SHIFTS):
                data = np.array([[table[src, center, p, k, v] for p in lines] for k, v in notes])
                for settings, valid, z in epochs(data, gates):
                    prefix = [src, band, center, *settings]
                    keep = valid.any(axis=1)
                    by_key = []
                    for k in np.unique(keys[keep]):
                        mask = keep & (keys == k)
                        avg = z[mask].mean(axis=0)
                        by_key.append(avg)
                        if center in ['nominal', 'full'] and settings[1:3] == ['fixed', 'line']:
                            detail.append([*prefix, k, mask.sum(), valid[mask].sum(), *avg])
                    counts = [len(by_key), keep.sum(), valid.sum(), valid.size]
                    if by_key:
                        avg = np.mean(by_key, axis=0)
                        wins = np.bincount(np.argmin(np.array(by_key)[:, 4:], axis=1), minlength=3)
                        summary.append([*prefix, *counts, *avg, LABELS[1+np.argmin(avg[4:])], *wins])
                    else:
                        summary.append([*prefix, *counts, *(['']*11)])
    prefix = 'group band center gate cohort method window'
    suffix = 'ref J W K J_mae W_mae K_mae'
    save(out/'summary.csv', f'{prefix} keys notes lines possible {suffix} best J_keys W_keys K_keys', summary)
    save(out/'keys.csv', f'{prefix} key notes lines {suffix}', detail)
