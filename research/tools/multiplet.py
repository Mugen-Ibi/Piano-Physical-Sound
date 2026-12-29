"""Stereo sub-band analysis of held piano notes. No synthesis or downloads."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

import field_study as fs
from acoustics import estimate_partials

TIME = .16 + np.arange(81) / 50


def demod(rate, x, centers, f1):
    """Heterodyne partials with a centred 160 ms sin^4 window or six cycles."""
    half = round(rate * max(.08, 3/f1))
    n = np.arange(-half, half+1)
    window = np.cos(.5*np.pi*n/half)**4
    window *= 2/window.sum()
    carrier = np.exp((-2j*np.pi/rate)*centers[:, None]*n)*window
    starts = np.rint(rate*TIME).astype(int)
    z = np.stack([carrier @ x[i-half:i+half+1] for i in starts], axis=1)
    return z * np.exp((-2j*np.pi/rate)*centers[:, None]*starts)[:, :, None]


def extract(rate, raw, key):
    x, onset, _ = fs.align(rate, raw)
    nominal = 440*2**((key-69)/12)
    f1, b, _ = estimate_partials(x, rate, nominal)
    if not f1 or abs(1200*np.log2(f1/nominal)) > 55:
        return None
    n = np.arange(1, 17 if b else 2)
    freq = f1*n*np.sqrt((1+(b or 0)*n*n)/(1+(b or 0)))
    freq = freq[freq < 7500]
    z = demod(rate, x, freq, f1)
    noise = np.full(len(freq), np.nan)
    if onset >= .08:
        end = round((onset-.02)*rate)
        pre = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
        pre = pre[max(0, end-round(rate*.16)):end]
        w = np.hanning(len(pre))
        c = np.exp((-2j*np.pi/rate)*freq[:, None]*np.arange(len(w))) * w*2/w.sum()
        noise = fs.db((abs(c @ pre)**2).sum(axis=1))
    return freq, z, noise


def poles(z):
    """Two damped complex exponentials via a shared stereo signal subspace."""
    h = np.lib.stride_tricks.sliding_window_view(z.T, len(z)//3, axis=1)
    h = h.reshape(-1, h.shape[-1]).T
    _, u = np.linalg.eigh(h @ h.conj().T)
    u = u[:, -2:]
    p = np.linalg.eigvals(np.linalg.lstsq(u[:-1], u[1:], rcond=None)[0])
    basis = p[None, :] ** np.arange(len(z))[:, None]
    a = np.linalg.lstsq(basis, z, rcond=None)[0]
    power = np.sum(abs(a)**2, axis=1)*np.sum(abs(basis)**2, axis=0)
    residue = np.sum(abs(z-basis @ a)**2)/max(1e-24, np.sum(abs(z)**2))
    return 50*np.log(p + 1e-30), power.min()/max(power.sum(), 1e-24), residue


def doublet(z):
    """Conservative two-line proxy. Require the same spacing on shorter records."""
    p, share, err = poles(z)
    gap = abs(p[0].imag-p[1].imag)/(2*np.pi)
    if not (.55 <= gap <= 6 and share >= .025 and err < .025
            and p.real.max() < .4 and p.real.min() > -10):
        return 0.
    for part in (z[10:], z[:-10]):
        q, _, _ = poles(part)
        if np.max(abs(np.sort(q.imag)-np.sort(p.imag))) > 2*np.pi*.20:
            return 0.
    # A changing instantaneous frequency can also produce a rank-two fit.
    # Only retain pairs clearly better than smooth one-component alternatives.
    if chirp_error(z) <= max(2*err, 1e-10):
        return 0.
    return gap


def chirp_error(z):
    """Weighted fit of log envelope and unwrapped phase to smooth drift models."""
    t = np.arange(len(z))/50
    s = z[:, np.argmax(np.sum(abs(z)**2, axis=0))]
    w = abs(s)
    y = np.log(np.maximum(1e-16, w)) + 1j*np.unwrap(np.angle(s))
    result = 1.
    for bend in (t*t, np.exp(-2*t), np.exp(-5*t)):
        a = np.column_stack((np.ones(len(s)), t, bend))
        trend = a @ np.linalg.lstsq(w[:, None]*a, w*y, rcond=None)[0]
        q = np.exp(np.clip(trend.real, -60, 10) + 1j*trend.imag)
        fit = q[:, None]*(q.conj() @ z)/np.vdot(q, q).real
        result = min(result, np.sum(abs(z-fit)**2)/max(1e-24, np.sum(abs(z)**2)))
    return result


def descriptors(z, freq):
    power = (abs(z)**2).sum(axis=1)
    db = fs.db(power)
    db = np.maximum(db, db[:5].mean()-55)
    # A constant per-channel phase offset cancels in each phase difference.
    shift = np.angle((z[1:]*z[:-1].conj()).sum(axis=1))*50/(2*np.pi)
    cents = 1200*np.log2(1+shift/freq)
    drift = cents[-10:].mean()-cents[:10].mean()
    fluct = np.median(abs(cents[10:]-cents[:-10]))
    # 200 ms amplitude curvature suppresses a constant exponential envelope.
    amp = np.mean(abs(db[:-20]-2*db[10:-10]+db[20:]))
    bal = fs.db(abs(z[:, 1])**2)-fs.db(abs(z[:, 0])**2)
    gap = doublet(z)
    return np.array([amp, drift, fluct, db[20:30].mean()-db[:5].mean(),
                     db[-10:].mean()-db[:5].mean(), np.mean(abs(bal[10:]-bal[:-10])),
                     gap > 0, gap])


METRICS = ('curvature_db', 'drift_cent', 'movement_cent', 'middle_db', 'tail_db',
           'balance_motion_db', 'doublet_rate', 'share_motion_pp')


def analyze_entry(entry, folders):
    """Verify paths through field_study and locally saved waveform digests."""
    src, k, v, path, expected = entry
    data = []
    for folder, lookup in folders:
        row = lookup[src, k, v]
        synth = folder/f'{k}-{v}.wav'
        if not data:
            digest = fs.sha(path)
            if (expected and digest != expected) or digest != row['source']:
                raise ValueError(f'Changed recording: {path}')
            data.append(extract(*fs.read(path), k))
        if row['source'] != digest or row['synth'] != fs.sha(synth):
            raise ValueError(f'Mismatched field data: {synth}')
        data.append(extract(*fs.read(synth), k))
    return data


def compare(data, channels=False):
    """Per-note estimates for fixed reference orders and stricter subsets."""
    if any(t is None for t in data):
        return {}
    n = min(len(t[0]) for t in data)
    if not n:
        return {}
    z = np.array([t[1][:n] for t in data])
    power = (abs(z)**2).sum(axis=3)
    db = fs.db(power)
    noise = data[0][2][:n]
    relative = db.min(axis=2)-db.max(axis=(1, 2))[:, None]
    margin = db[0].min(axis=1)-noise
    keep = (relative[0] > -42) & ((margin >= 10) | np.isnan(noise))
    good = (np.arange(n) > 0) & keep
    result = {}
    if not keep.any():
        return result
    measures = np.zeros((len(data), n, 8))
    for j in np.flatnonzero(keep):
        for i, (freq, signal, _) in enumerate(data):
            measures[i, j] = descriptors(signal[j], freq[j])
    selections = [('partials', good),
                  ('snr20', good & (margin >= 20)),
                  ('common', good & (relative.min(axis=0) > -36)),
                  ('fundamental', keep & (np.arange(n)==0))]
    if channels:
        selections.extend((label, good) for label in ('left', 'right', 'mono'))
    for label, mask in selections:
        if not mask.any():
            continue
        a = measures[:, mask]
        selected = power
        if label in ('left', 'right', 'mono'):
            sig = z.mean(axis=-1) if label == 'mono' else z[..., int(label=='right')]
            selected = abs(sig)**2
            # Fix the stereo-selected orders for all channel probes.
            for i, (freq, _, _) in enumerate(data):
                for index, j in enumerate(np.flatnonzero(mask)):
                    a[i, index] = descriptors(np.repeat(sig[i, j, :, None], 2, axis=1), freq[j])
        estimate = a[:, :, :7].mean(axis=1)
        # Retain distributional error for doublet prevalence. No assertion
        # that the same order must have the same two poles on another piano.
        err = abs(a[1:, :, :6]-a[:1, :, :6]).mean(axis=1)
        err = np.column_stack((err, abs(estimate[1:, 6]-estimate[0, 6])))
        # Half L1 distance between power shares at 200 ms lag.
        # Include eligible F1 for context when measuring upper-partial motion.
        use = mask | (keep & (np.arange(n)==0))
        if use.sum() >= 2 and label != 'fundamental':
            p = selected[:, use]
            p = p/np.maximum(1e-30, p.sum(axis=1, keepdims=True))
            motion = 50*abs(p[:, :, 10:]-p[:, :, :-10]).sum(axis=1).mean(axis=1)
            estimate = np.column_stack((estimate, motion))
            err = np.column_stack((err, abs(motion[1:]-motion[0])))
        result[label] = (estimate, err, a[:, :, 7])
    return result


def rounded(a):
    return np.round(a, 6).tolist()


def describe(items):
    """Equal weight per eligible note. Resample whole keys with all velocities."""
    if not items:
        return {}
    records = [x for k, v, x in items]
    gaps = np.concatenate([x[2] for x in records], axis=1)
    report = dict(notes=len(items), orders=gaps.shape[1],
                  doublets=(gaps>0).sum(axis=1).tolist(),
                  median_gap_hz=[rounded(np.median(g[g>0])) if (g>0).any() else None for g in gaps])
    for idx, label in enumerate(METRICS):
        rows = [(k, x[0][:, idx], x[1][:, idx]) for k, _, x in items if idx < x[0].shape[1]]
        if not rows:
            continue
        keys, groups = np.unique([r[0] for r in rows], return_inverse=True)
        estimate = np.array([r[1] for r in rows])
        errors = np.array([r[2] for r in rows])
        diff = errors[:, -1]-errors[:, 0]
        # Repeating the random seed gives identical key draws for every metric
        # with the same set of keys.
        ci = None
        if len(keys)>1:
            counts = np.bincount(groups)
            total = np.bincount(groups, weights=diff)
            draws = np.random.default_rng(7319).integers(len(keys), size=(5000, len(keys)))
            delta = total[draws].sum(axis=1)/counts[draws].sum(axis=1)
            ci = rounded(np.quantile(delta, [.025, .975]))
        report[label] = dict(notes=len(rows), keys=len(keys), mean=rounded(estimate.mean(axis=0)),
                             mae=rounded(errors.mean(axis=0)), change=rounded(diff.mean()),
                             interval=ci, improved=int((diff<0).sum()))
    return report


def controls():
    """Challenge the separation test with two poles or one sliding pole."""
    rng = np.random.default_rng(1919)
    t = TIME
    y = np.exp(-1.5*t)
    models = dict(single=y, chirp=y*np.exp(1j*np.pi*t**2),
                  glide=y*np.exp(3j*np.exp(-2*t)),
                  close=y+.4*np.exp((-.8+2j*np.pi*.35)*t),
                  pair=y+.4*np.exp((-.8+2j*np.pi*.85)*t))
    counts = {}
    for name, signal in models.items():
        z = signal[:, None]*np.array([1., .75j])
        counts[name] = []
        for snr in (20, 30, 40):
            sigma = np.sqrt(np.mean(abs(z)**2)/2)*10**(-snr/20)
            hits = 0
            for _ in range(100):
                noisy = z + sigma*(rng.normal(size=z.shape)+1j*rng.normal(size=z.shape))
                hits += int(doublet(noisy)>0.)
            counts[name].append(hits)
    return counts


def run(paths):
    if len(paths) != 2:
        raise ValueError('Provide baseline and candidate folders')
    reports = [json.loads((p/'field.json').read_text(encoding='utf-8')) for p in paths]
    split = reports[0]['split']
    if split not in ('dev', 'check') or any(
            r['split'] != split or r['options'] != reports[0]['options'] for r in reports):
        raise ValueError('Expected two matched dev or check reports')
    folders = [(p, {(t['instrument'], t['key'], t['velocity']): t for t in r['rows']})
               for p, r in zip(paths, reports)]
    output = dict(split=split, controls=controls(), engine=[r['engine'] for r in reports],
                  options=reports[0]['options'], skipped=[], sources={})
    records = {}
    for entry in fs.entries(split):
        src, key, v, *_ = entry
        if not 41 <= key <= 79:
            continue
        data = analyze_entry(entry, folders)
        if any(t is None for t in data):
            output['skipped'].append([src, key, v])
            continue
        records.setdefault(src, []).append((key, v, compare(data, channels=True)))
    for src, rows in records.items():
        summary = {}
        for label in ('partials', 'common', 'snr20', 'fundamental', 'left', 'right', 'mono'):
            summary[label] = describe([(k, v, r[label]) for k, v, r in rows if label in r])
            if label in ('left', 'right', 'mono'):
                summary[label].pop('balance_motion_db', None)
        for name, low, high in [('pp', 1, 45), ('mf', 46, 89), ('ff', 90, 127)]:
            subset = [(k, v, r['partials']) for k, v, r in rows if 'partials' in r and low<=v<=high]
            if subset and len(subset) < summary['partials'].get('notes', 0):
                summary[name] = describe(subset)
        output['sources'][src] = summary
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', nargs=2, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    result = run(args.reports)
    with args.out.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
