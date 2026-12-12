"""Compare stereo images in the matching grand.py and ensemble.py --keep folders."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

import ensemble


EDGES = (25, 125, 250, 500, 1000, 2000, 4000, 8000)
BANDS = tuple(zip(EDGES, EDGES[1:]))
WINDOWS = ((20, 200), (400, 600))
NOTE_GATE_DB = -25.
METRICS = ("power_db", "side_db", "mono_db", "balance_db", "correlation", "quadrature")


def spectrum(x, rate, *, music=False, active=None):
    """Accumulate L, R and L*conj(R) before forming ratios. Never downmix first."""
    if music:
        frames = np.lib.stride_tricks.sliding_window_view(x, ensemble.WINDOW, axis=0)[::ensemble.HOP]
        upper = ensemble.EDGES[-1]
    else:
        frames = x.T[None, :, :]
        upper = 13000
    n = frames.shape[2]
    hz = np.fft.rfftfreq(n, 1 / rate)
    left, right = np.fft.rfft(frames * np.hanning(n)).transpose(1, 0, 2)
    l, r = abs(left)**2, abs(right)**2
    if music:
        # Only the recording selects 100 ms frames, as in ensemble.py.
        if active is None:
            level = (l + r)[:, (hz >= 25) & (hz < upper)].sum(axis=1)
            active = level > np.percentile(level, 95) * 10**(ensemble.GATE_DB / 10)
        left, right, l, r = left[active], right[active], l[active], r[active]
    cross = (left * right.conj()).sum(axis=0)
    l, r = l.sum(axis=0), r.sum(axis=0)
    total = (l + r).sum()
    if total <= 0 or not np.isfinite(total):
        raise ValueError("Silent or non-finite stereo window")
    rows = []
    for low, high in ((25, upper), *BANDS):
        band = (hz >= low) & (hz < high)
        c = cross[band].sum()
        rows.append((l[band].sum(), r[band].sum(), c.real, c.imag))
    return np.asarray(rows) / total, active


def tones(path):
    fs, x = wavfile.read(path)
    if (x.ndim != 2 or x.shape[1] != 2 or x.dtype.kind not in "if"
            or not 32000 <= fs <= 192000 or len(x) < .6 * fs or not np.isfinite(x).all()):
        raise ValueError(f"Expected a stereo piano recording in {path}")
    x = sosfiltfilt(butter(3, 20, btype="highpass", fs=fs, output="sos"), x.astype(float), axis=0)
    peak = abs(x).max(axis=1)
    x = x[np.argmax(peak >= .12 * peak.max()):]
    if peak.max() < 1e-9 or len(x) < .6 * fs:
        raise ValueError(f"Missing or short piano tone in {path}")
    return [spectrum(x[round(a * fs / 1000):round(b * fs / 1000)], fs)[0] for a, b in WINDOWS]


def ratios(rows):
    l, r, real, imag = rows.T
    if np.any(l <= 0) or np.any(r <= 0):
        raise ValueError("Missing channel energy in a selected band")
    total = l + r
    scale = np.sqrt(l) * np.sqrt(r)

    # Exact mono and antiphase synthetic signals have zero side or mid power.
    def db(x):
        return 10 * np.log10(np.maximum(x, 1.e-12))

    return (db(total), db(.5 - real / total), db(.5 + real / total),
            10 * (np.log10(r) - np.log10(l)), real / scale, imag / scale)


def stats(ref, model):
    result = {"count": len(ref)}
    if not len(ref):
        return result
    for name, a, b in zip(METRICS, ratios(ref), ratios(model)):
        values = dict(reference_mean=a.mean(), model_mean=b.mean(), mae=abs(b - a).mean())
        if name == "balance_db":
            values.update(reference_sd=a.std(), model_sd=b.std())
        result[name] = {k: round(float(v), 5) for k, v in values.items()}
    return result


def summarize(pairs, *, music=False):
    ref, model = map(np.stack, zip(*pairs))
    # One observation per eligible note-band or excerpt-band, equally weighted.
    eligible = np.ones(ref.shape[:2], dtype=bool)
    if not music:
        eligible = ref[:, :, :2].sum(axis=2) > 10**(NOTE_GATE_DB / 10)
    eligible[:, 0] = False
    bands = {}
    for i, (low, high) in enumerate(BANDS, 1):
        keep = eligible[:, i]
        bands[f"{low}-{high}"] = stats(ref[keep, i], model[keep, i])
    return dict(summary=stats(ref[eligible], model[eligible]),
                broadband=stats(ref[:, 0], model[:, 0]), bands=bands)


def measure(split, reference, tones_dir, music_dir):
    ids = ensemble.SPLITS[split]
    keys = [k for k in range(21, 109) if (k % 3 == 1) == (split == "holdout")]
    pieces = []
    for i in ids:
        real = ensemble.read_audio(reference / "pcd" / f"{i}.wav", reference=True)
        synth = ensemble.read_audio(music_dir / f"{i}-candidate.wav")
        ref, gate = spectrum(real, ensemble.RATE, music=True)
        model, _ = spectrum(synth, ensemble.RATE, music=True, active=gate)
        pieces.append((ref, model))
    notes = [[] for _ in WINDOWS]
    for k in keys:
        real = tones(reference / "plath" / f"{k}-f.wav")
        synth = tones(tones_dir / f"{k}-102.wav")
        for pairs, a, b in zip(notes, real, synth):
            pairs.append((a, b))
    report = dict(split=split, pcd_ids=ids, plath_keys=keys, band_edges_hz=EDGES,
                  plath_band_gate_db=NOTE_GATE_DB, pcd_frame_gate_db=ensemble.GATE_DB,
                  pcd=summarize(pieces, music=True))
    for (a, b), pairs in zip(WINDOWS, notes):
        report[f"plath_{a}_{b}_ms"] = summarize(pairs)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=ensemble.SPLITS, required=True)
    parser.add_argument("--reference", type=Path, required=True, help="parent of plath and pcd")
    parser.add_argument("--tones", type=Path, required=True, help="grand.py --keep for f=102")
    parser.add_argument("--music", type=Path, required=True, help="ensemble.py --keep")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} already exists")
    report = measure(args.split, args.reference, args.tones, args.music)
    text = json.dumps(report, indent=2, allow_nan=False)
    with args.out.open("x", encoding="utf-8") as dest:
        dest.write(text + "\n")
    for key in ("pcd", "plath_20_200_ms", "plath_400_600_ms"):
        row = report[key]["summary"]
        print(key, "MAE", " ".join(f"{k}={row[k]['mae']}" for k in METRICS if k in row))


if __name__ == "__main__":
    main()
