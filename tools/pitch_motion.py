"""Paired partial-frequency diagnostics for development recordings and rendered tones."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

from acoustics import collection, estimate_partials, iowa
from grand import features, summary


PERIODS = ((0, 10), (10, 25), (25, 45))
METRICS = ("drift_cent", "movement_cent", "local_delta_cent", "decay_db")


def read(path):
    rate, x = wavfile.read(path)
    if x.dtype.kind not in "if":
        raise ValueError(f"Expected signed or float samples in {path}")
    return rate, x.astype(float)


def track(rate, x, centers, length):
    """Reassign each stereo spectral line using the derivative of sin^4."""
    u = np.arange(length)/(length-1)
    window = np.sin(np.pi*u)**4
    slope = -4*np.pi*np.sin(np.pi*u)**3*np.cos(np.pi*u)*rate/(length-1)
    oscillator = np.exp(-2j*np.pi*centers[:, None]*np.arange(length)/rate)
    c, d = oscillator*window, oscillator*slope
    frames = []
    for i in range(45):
        start = round(rate*(.02+.04*i))
        y = x[start:start+length]
        if len(y) != length:
            raise ValueError("Incomplete sustain")
        a, b = c @ y, d @ y
        energy = (abs(a)**2).sum(axis=1)
        shift = (b*a.conj()).imag.sum(axis=1)/(energy+1e-30)/(2*np.pi)
        frames.append((centers+shift, 10*np.log10(energy+1e-30)))
    hz, level = np.array(frames).transpose(1, 2, 0)
    level -= level.max()
    if np.any((hz <= 0) & (level >= -45)):
        raise ValueError("Invalid frequency estimate")
    return np.array([1200*np.log2(np.maximum(hz, 1e-9)/centers[:, None]), level])


def analyze(rate, x, key):
    if x.ndim != 2 or x.shape[1] != 2 or rate < 32000 or not np.isfinite(x).all():
        raise ValueError("Expected finite stereo at >= 32 kHz")
    x = sosfiltfilt(butter(3, 20, "highpass", output="sos", fs=rate), x, axis=0)
    if abs(x).max() < 1e-8:
        raise ValueError("Silent recording")
    x = x[np.argmax(abs(x).max(axis=1) >= .12*abs(x).max()):]
    nominal = 440*2**((key-69)/12)
    f, b, _ = estimate_partials(x, rate, nominal)
    if not f or abs(1200*np.log2(f/nominal)) > 55:
        return None
    n = np.arange(1, min(16 if b else 1, int(7500/f))+1)
    centers = n*f*np.sqrt((1+(b or 0)*n*n)/(1+(b or 0)))
    return track(rate, x, centers, round(rate*max(.12, 6/nominal)))


def measure(takes, low=1, cutoff=-40):
    """Compare only orders that are stable enough in *every* version."""
    orders = min(t.shape[1] for t in takes)
    cents, level = np.array([t[:, low-1:orders] for t in takes]).transpose(1, 0, 2, 3)
    initial = level[:, :, :3].mean(axis=2)
    result = []
    for start, end in PERIODS:
        valid = (level[:, :, start:end] > cutoff).all(axis=(0, 2))
        if not valid.any():
            result.append(None)
            continue
        c = cents[:, valid, start:end]
        delta = c[:, :, 5:] - c[:, :, :-5]
        drift = c[:, :, -2:].mean(axis=2) - c[:, :, :2].mean(axis=2)
        decay = level[:, valid, start:end].mean(axis=2) - initial[:, valid]
        values = np.stack((np.median(drift, axis=1), np.median(abs(delta), axis=(1, 2)),
                           np.median(abs(delta-delta[0]), axis=(1, 2)),
                           np.mean(abs(decay-decay[0]), axis=1)), axis=1)
        result.append((int(valid.sum()), values))
    return result


def rounded(values):
    return np.round(values, 5).tolist()


def report(rows, labels, lo, hi, order=1, cutoff=-40, detail=False):
    per_note = []
    for (key, velocity), takes in rows.items():
        if lo <= key <= hi and all(t is not None for t in takes):
            per_note.append((key, velocity, measure(takes, order, cutoff)))
    stats = {}
    collected = {}
    for i, period in enumerate(("early", "body", "tail")):
        items = [(k, v, periods[i]) for k, v, periods in per_note if periods[i]]
        if not items:
            continue
        values = np.stack([t[1] for _, _, t in items])
        error = abs(values[:, 1:]-values[:, :1])
        for (k, v, _), e in zip(items, error, strict=True):
            collected.setdefault((k, v), []).append(e)
        if detail:
            stats[period] = dict(notes=len(items), orders=sum(t[0] for _, _, t in items),
                                 median=dict(zip(["recording"]+labels, rounded(np.median(values, axis=0)))),
                                 mae=dict(zip(labels, rounded(error.mean(axis=0)))))
    if not collected:
        return None
    means = np.array([np.mean(e, axis=0) for e in collected.values()])
    stats["notes"] = len(means)
    stats["mae"] = dict(zip(labels, rounded(means.mean(axis=0))))
    if detail:
        notes = np.array([k for k, _ in collected])
        unique = np.unique(notes)
        groups = np.array([means[notes == k].mean(axis=0) for k in unique])
        delta = groups[:, -1]-groups[:, 0]
        indices = np.random.default_rng(7307).integers(len(groups), size=(5000, len(groups)))
        boot = delta[indices].mean(axis=1)
        stats["keys"] = len(groups)
        stats["delta_last_vs_first_per_key"] = dict(mean=rounded(delta.mean(axis=0)),
                                                    ci95=rounded(np.quantile(boot, [.025, .975], axis=0)),
                                                    better=(delta < 0).sum(axis=0).tolist())
    return stats


def run(plath, folders):
    labels = list(folders)
    result = dict(metrics=METRICS, variants=labels)
    for source in ("plath", "iowa"):
        rows, skipped = {}, []
        grand_rows = {name: [] for name in labels}
        pairs = ([(k, None, None, 102) for k in range(21, 109) if k % 3 != 1]
                 if source == "plath" else list(collection()))
        for k, note, dyn, v in pairs:
            path = plath/f"{k}-f.wav"
            audio = read(path) if source == "plath" else iowa(note, dyn, False)[:2]
            ref = analyze(*audio, k)
            if ref is None:
                skipped.append([k, v])
                continue
            if source == "plath" and 42 <= k <= 80:
                ref_features = features(path, k)
            takes = [ref]
            for name, folder in folders.items():
                tone = folder/f"{k}-{v}.wav"
                model = analyze(*read(tone), k)
                if model is None:
                    raise ValueError(f"Unresolved rendered pitch: {tone}")
                takes.append(model)
                if source == "plath" and 42 <= k <= 80:
                    grand_rows[name].append(dict(key=k, velocity=v, ref=ref_features, test=features(tone, k)))
            rows[k, v] = takes
        result[source] = dict(excluded=skipped, piano=report(rows, labels, 21, 108),
                              bass=report(rows, labels, 21, 41), treble=report(rows, labels, 81, 108),
                              changed=report(rows, labels, 42, 80, detail=True),
                              upper_partials=report(rows, labels, 42, 80, order=2, detail=True),
                              stronger=report(rows, labels, 42, 80, cutoff=-30))
        if source == "plath":
            result[source]["grand_mae_42_80"] = {
                name: {metric: record["mae"] for metric, record in summary(r)["all"].items()}
                for name, r in grand_rows.items()}
        else:
            result[source]["dynamics"] = {
                str(v): report({pair: takes for pair, takes in rows.items() if pair[1] == v}, labels, 42, 80)
                for v in (32, 76, 116)}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plath", type=Path, required=True)
    parser.add_argument("--tones", nargs="+", type=Path, required=True, help="first baseline, last candidate")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    folders = {p.name: p for p in args.tones}
    if len(folders) != len(args.tones) or len(folders) < 2 or "recording" in folders:
        parser.error("Specify at least two uniquely named tone directories")
    results = run(args.plath, folders)
    with args.out.open("x", encoding="utf-8") as dest:
        json.dump(results, dest, indent=2, allow_nan=False)
        dest.write("\n")
