"""R29 summaries using the same recording-only selectors for every engine."""
import argparse
from pathlib import Path
import json

import numpy as np

import held_floor as hf


def values(x, eligible):
    """Paired signed and absolute errors. First axis is the strike."""
    z = np.asarray(x)[eligible]
    if not len(z):
        return dict(n=0)
    return dict(n=len(z), bias=z.mean(axis=0).round(5).tolist(), mae=np.mean(abs(z), axis=0).round(5).tolist())


def gated_erb(errors, reference, mask):
    """Average within each strike before averaging strikes."""
    n = mask.sum(axis=1)
    keep = n > 0
    if not np.any(keep):
        return dict(n=0)
    total = np.sum(reference, axis=1)
    share = np.sum(reference*mask, axis=1)/np.maximum(total, 1.e-30)
    def mean(data):
        masked = np.where(mask[:, None, :], data, 0.).sum(axis=-1)
        return np.mean(masked[keep]/n[keep, None], axis=0).round(5).tolist()
    return dict(n=int(keep.sum()), n_bins=int(n.sum()), mean_bins=round(float(n[keep].mean()), 3),
                mean_share=round(float(share[keep].mean()), 6), bias=mean(errors), mae=mean(abs(errors)))


def stratum(ref, model, er, em, margins):
    if ref.shape[0] == 0:
        raise ValueError('Missing group')
    # All broadband errors in dB relative to the same 20–200 ms reference per strike.
    target = ref[:, :, 0, :]
    base = target[:, 1:2, :1]
    synth = model[:, :, 1:2, :1]
    delta = (model-synth)-(target-base)[:, None]
    erb_delta = (em-synth)-(er[:, :, 0, :]-base)[:, None]
    result = {}
    for j, name in enumerate(hf.STAGES):
        erb = er[:, j, 0]
        power = 10**(erb/10)
        counts = {}
        for q in margins:
            mask = target[:, j, :] >= ref[:, j, 3]+q
            audible = (erb >= er[:, j, 3]+q) & (erb >= base[:, 0]-55)
            group = {k: values(delta[:, :, j, i], mask[:, i]) for i, k in enumerate(hf.MASKS)}
            group['erb'] = gated_erb(erb_delta[:, :, j], power, audible)
            counts[str(q)] = group
        keep = np.ones(len(ref), bool)
        counts['all'] = {k: values(delta[:, :, j, i], keep) for i, k in enumerate(hf.MASKS)}
        result[name] = counts
    return result


def low_field(units, low):
    records = []
    for v in hf.cr.VELOCITIES:
        g = low[(units[:, 0] >= 57) & (units[:, 1] == v)]
        # Each velocity has the same set of 52 struck keys.
        records.append(dict(velocity=v, n=len(g), median=np.median(g, axis=0).round(5).tolist(),
                            above_10=(g[:, :, 0] >= g[:, :, 3]+10).sum(axis=0).tolist()))
    return records


def cluster(rows, mask, keys, group, draws=4096, seed=290310):
    """Resample keys from the group, retaining every eligible velocity."""
    strike = np.abs(rows)
    if strike.shape[1] < 2:
        return None
    keys, index = np.unique(keys[group], return_inverse=True)
    keep = mask[group]
    count = np.bincount(index, weights=keep, minlength=len(keys))
    values = np.stack([np.bincount(index, weights=d*keep, minlength=len(keys))
                       for d in strike[group].T], axis=1)
    if not count.sum():
        return dict(keys=[], strikes=0)
    selection = np.random.default_rng(seed).integers(0, len(keys), (draws, len(keys)))
    total = count[selection].sum(axis=1)
    valid = total > 0
    mean = values[selection[valid]].sum(axis=1)/total[valid, None]
    interval = np.quantile(mean[:, 1:]-mean[:, :1], [.025, .975], axis=0)
    return dict(keys=keys[count > 0].tolist(), strikes=int(count.sum()), seed=seed,
                draws=draws, valid=int(valid.sum()), change_95=interval.T.round(5).tolist())


def report(arrays):
    raw = arrays
    units = raw['units']
    expected = np.array([(k, v) for k in hf.cr.KEYS for v in hf.cr.VELOCITIES])
    if (int(raw['version']) != hf.VERSION or not np.array_equal(units, expected)
            or not len(raw['engines']) == len(raw['reports'])):
        raise ValueError('Incomplete or changed B1 inventory')
    n, m, w, d = len(units), len(raw['engines']), len(hf.STAGES), hf.fs.N_ERB
    layout = dict(seconds=(n,), reference=(n, w, 4, 3), model=(n, m, w, 3), low=(n, len(hf.LOW), 4),
                  ref_erb=(n, w, 4, d), model_erb=(n, m, w, d))
    a = {k: raw[k] for k in layout}
    if any(a[k].shape != dims or not np.isfinite(a[k]).all() for k, dims in layout.items()):
        raise ValueError('Incomplete power tables')
    for k in ('reference', 'ref_erb', 'low'):
        if np.any(np.diff(a[k][:, :, 1:], axis=2) < 0):
            raise ValueError('Inconsistent quartiles')
    k, v = units.T
    groups = dict(all=k >= 21, low=k <= 44, mid=(k >= 45) & (k < 76), high=k >= 76,
                  weak=v <= 34, strong=v >= 89, top=k >= 93)
    groups.update({str(vel): v == vel for vel in hf.cr.VELOCITIES})
    result = {}
    for name, ix in groups.items():
        columns = [a[t][ix] for t in ('reference', 'model', 'ref_erb', 'model_erb')]
        result[name] = dict(n=int(ix.sum()), stages=stratum(*columns, hf.MARGINS if name in
                                                          ('all', 'low', 'mid', 'high') else (10,)))
        if name in ('all', 'low', 'mid', 'high'):
            r, m = a['reference'][:, :, 0, 0], a['model'][:, :, :, 0]
            err = (m-m[:, :, 1:2])-(r-r[:, 1:2])[:, None, :]
            result[name]['paired_10'] = {
                hf.STAGES[j]: cluster(err[:, :, j], r[:, j] >= a['reference'][:, j, 3, 0]+10, k, ix)
                for j in (0, 2, 4, 6)}
    return dict(version=hf.VERSION, split='b1', units=len(units), engines=list(raw['engines']),
                reports=list(raw['reports']), sources=str(raw['sources']), windows_ms=hf.fs.WINDOWS,
                seconds=np.quantile(a['seconds'], [0, .5, 1]).round(6).tolist(),
                stages=hf.STAGES, margins_db=hf.MARGINS, proxy_start_ms=hf.ENDS.tolist(),
                low_windows_ms=hf.LOW, low_median_order=['measured', 'p25', 'p50', 'p75'],
                low_57_up=low_field(units, a['low']), groups=result)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('features', type=Path)
    p.add_argument('out', type=Path)
    args = p.parse_args()
    with np.load(args.features, allow_pickle=False) as tables:
        data = report(tables)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(data, stream, allow_nan=False, separators=(',', ':'))
        stream.write('\n')
    for name, wait in data['groups'].items():
        s = wait['stages']['end']['10']['full']
        print(name, s)
