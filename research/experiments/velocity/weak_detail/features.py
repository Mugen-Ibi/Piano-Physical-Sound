"""Matched partial, upper-band and onset diagnostics. The input at native rate is never resampled."""

import numpy as np

from research.experiments.harmonics import lines

from .. import compare
from ..observations import common, fs
from ..onset import sensitivity

require = compare.require
WINDOWS = {"b1": sensitivity.NAMES, "maps": ("fixed", "midi", "q06", "q12", "q24", "peak")}
RATIOS = (0.01, 0.04)
BAND = ("total", "selected", "persistent", "residual", "harmonic", "blind", "counts")


def nominal(key):
    return 440 * 2 ** ((key - 69) / 12)


def peak(signal, rate, time, key):
    # Preserve the exact R37-based implementation at 48 kHz. At the native
    # recording rate use the same duration, zero padding and acceptance test.
    if rate == compare.RATE:
        return compare.spectral_peak(signal, time, key)
    center = nominal(key)
    start = round(rate * (time + 0.04))
    length = round(rate * 0.40)
    n = 131072
    require(0 <= start and length <= n and start + length <= len(signal), "Pitch window unavailable")
    sample = signal[start : start + length] * np.hanning(length)[:, None]
    p = np.sum(abs(np.fft.rfft(sample, n=n, axis=0)) ** 2, axis=1)
    w = 2 ** (70 / 1200)
    low, high = int(np.ceil(n * center / rate / w)), int(np.floor(n * center / rate * w))
    i = low + int(p[low : high + 1].argmax())
    a, b, c = np.log(np.maximum(p[i - 1 : i + 2], 1e-100))
    curvature = 2 * b - a - c
    if not (low < i < high and curvature > 0 and p[i] > p.sum() * 1e-6):
        return None
    return float(1200 * np.log2((i + 0.5 * (c - a) / curvature) * rate / n / center))


def bounds(rate, cue):
    begin = round((cue - 0.1) * rate) if cue else 0
    return begin, round((cue + 0.24) * rate)


def pitched(y, rate, cue, hz):
    """Time of a persistent fundamental-like component, not a hammer-contact estimator."""
    begin, stop = bounds(rate, cue)
    n = round(rate * 0.008)
    require(0 <= begin < stop <= len(y) and stop - begin >= n, "Missing pitched interval")
    idx = np.rint(np.arange(400) * (rate / 1000)).astype(int) + begin
    idx = idx[idx + n <= stop]
    w = np.hanning(n)
    w /= w.sum()
    frames = y[idx[:, None] + np.arange(n)]
    mode = w * np.exp(-2j * np.pi * hz / rate * np.arange(n))
    component = 2 * (abs(np.einsum("ntc,t->nc", frames, mode)) ** 2).mean(1)
    energy = np.einsum("nt,t->n", (frames * frames).mean(-1), w)
    out = []
    for q in RATIOS:
        found = (component >= q * component.max()) & (component >= 0.1 * energy) & (component > 0)
        hits = np.flatnonzero(found[:-2] & found[1:-1] & found[2:])
        out.append(float((idx[hits[0]] + (n - 1) / 2) / rate) if hits.size else None)
    return out


def positions(y, rate, cue, fixed):
    envelope = abs(y).max(axis=1)
    pressure = (y * y).mean(axis=1)
    if not cue:
        return sensitivity.intervals(envelope, pressure, rate, fixed)
    begin, stop = bounds(rate, cue)
    n = round(rate * 0.02)
    require(0 <= begin < stop <= len(y) and stop - begin >= n, "Missing timing search")
    local = envelope[begin:stop]
    require(local.max() > 0, "Silent onset interval")
    partial = np.r_[0.0, np.cumsum(pressure[begin:stop])]
    onset = [round(fixed * rate), round(cue * rate)]
    onset.extend(begin + int(np.argmax(local >= q * local.max())) for q in (0.06, 0.12, 0.24))
    onset.append(begin + int(np.argmax(partial[n:] - partial[:-n])))
    return [(i, i + n) for i in onset]


def windows(y, rate, cue, fixed):
    pos = positions(y, rate, cue, fixed)
    attacks, bodies = {}, {}
    n, m = round(rate * 0.02), round(rate * 0.18)
    rows = {}
    names = WINDOWS["maps" if cue else "b1"]
    for name, (a, b) in zip(names, pos, strict=True):
        require(0 <= a and a + n <= len(y) and 0 <= b and b + m <= len(y), "Missing window")
        if a not in attacks:
            attacks[a] = fs.db((y[a : a + n] ** 2).mean())
        if b not in bodies:
            z = y[b : b + m]
            _, parts, _ = fs.frame(z, rate)
            bodies[b] = fs.db((z * z).mean()), fs.db(parts[5:, :2].sum())
        rows[name] = [attacks[a], *bodies[b]]
    return rows, {name: i / rate for name, (i, _) in zip(names, pos, strict=True)}


def early_level(y, r, onset, tone):
    if tone is None or tone - onset < 0.020:
        return None
    segment = y[round(onset * r) : round(tone * r)]
    body = y[round(tone * r) : round(tone * r) + round(0.02 * r)]
    require(len(segment) > 0 and len(body) == round(0.02 * r), "Interior of onset only")
    return fs.db((segment**2).mean()) - fs.db((body**2).mean())


def assess(signal, rate, cue, k, prior, family, templates, *, create=False):
    fixed = prior["start"]
    shift = peak(signal, rate, fixed, k)
    y = common.highpass(rate, signal)
    levels, times = windows(y, rate, cue, fixed)
    np.testing.assert_allclose(
        levels["fixed"], [prior["level"] + prior["attack"], prior["level"], prior["bright"]], atol=1e-9, rtol=0
    )
    c, p, short = lines.prepare(y, rate, fixed)
    blind = lines.persistent(p)
    reference = p[0, 20:16000].sum()
    require(reference > 0 and np.isfinite(p).all(), "Silent or nonfinite spectrum")
    if create:
        require(family not in templates, "Anchor already assigned")
        templates[family] = (blind, lines.template(blind, p[0], nominal(k)), shift)
    freq, order, center = templates[family]
    all_bands = lines.band(c, p, short, freq, order, blind, 2000, reference)
    record = {
        "level": levels,
        "time": times,
        "pitch": shift,
        "decline": prior["late"] - prior["level"],
        "band": {b: all_bands[b] for b in BAND},
    }
    if k >= 76:
        hz = nominal(k) * 2 ** ((center or 0) / 1200)
        found = pitched(y, rate, cue, hz)
        record["tone"] = {
            "onsets": found,
            "hz": hz,
            "fallback": center is None,
            "early": [early_level(y, rate, fixed, t) for t in found],
        }
    return record
