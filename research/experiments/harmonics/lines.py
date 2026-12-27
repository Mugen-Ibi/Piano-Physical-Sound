"""Stereo spectral line probes. No filesystem, devices or tuning."""

import numpy as np
from scipy.signal import find_peaks


def spectrum(z, r):
    w = np.hanning(len(z))
    # One-sided stereo mean power per Hz (DC and Nyquist unused).
    return np.fft.rfft(z * w[:, None], n=r, axis=0)[:16100] / np.sqrt(r * (w @ w))


def power(c):
    return (abs(c) ** 2).sum(-1)


def density(p, f):
    # Center and predicted neighboring continuum in the same bandwidth.
    s = np.r_[0, p.cumsum()]
    return s[f + 6] - s[f - 5], (s[f + 17] - s[f + 11] + s[f - 10] - s[f - 16]) * (11 / 12)


def detection(p, f):
    a, b = density(p, f)
    return (a > 0) & (a > 10**0.6 * np.maximum(b, 0))


def persistent(p):
    f = find_peaks(p[0], distance=24)[0]
    f = f[(f >= 20) & (f < 16000)]
    return f[detection(p[0], f) & detection(p[1], f)]


def template(f, p, f0):
    # Anchor to the prominent first partial. Allow a missing fundamental
    # within the frequency grid by using the nominal pitch in that case.
    possible = f[abs(f - f0) <= max(5, 0.04 * f0)]
    f1 = possible[p[possible].argmax()] if len(possible) else f0
    ns = np.arange(1, 17)
    stretch = np.r_[0, np.geomspace(1.0e-6, 0.04, 140)][:, None]
    # ±4% tuning grid avoids quantizing bass f1 to a full Hz.
    tune = f0 * np.linspace(0.96, 1.04, 101)
    if len(possible):
        tune = tune[abs(tune - f1) <= 2]
    if not len(tune):
        tune = np.array([f1])
    if len(f) < 2:
        return np.zeros(len(f), int)
    grid = (ns * np.sqrt((1 + stretch * ns**2) / (1 + stretch)))[:, None, :] * tune[None, :, None]

    def nearest(freq):
        j = f.searchsorted(freq)
        return np.minimum(abs(f[np.maximum(j - 1, 0)] - freq), abs(f[np.minimum(j, len(f) - 1)] - freq))

    dist = nearest(grid)
    score = np.maximum(0, 1 - dist / 6).sum(-1)
    best = np.unravel_index(score.argmax(), score.shape)
    if (dist[best] <= 5).sum() < 2:
        return np.zeros(len(f), int)
    n = np.arange(1, int(16000 / f0) + 3)
    targets = n * tune[best[1]] * np.sqrt((1 + stretch[best[0], 0] * n * n) / (1 + stretch[best[0], 0]))
    j = np.minimum(len(targets) - 1, targets.searchsorted(f))
    j = np.where(abs(targets[j] - f) > abs(targets[np.maximum(0, j - 1)] - f), np.maximum(0, j - 1), j)
    return np.where(abs(targets[j] - f) <= 6, j + 1, 0)


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-18))


def components(p, f, ref):
    a, b = density(p, f)
    line = np.maximum(0, a - np.maximum(0, b)) / ref
    keep = detection(p, f)
    return line, keep


def band(c, p, short, f, order, blind, low, ref):
    take = (f >= low + 6) & (f < 15994)
    f, order = f[take], order[take]
    blind = blind[(blind >= low + 6) & (blind < 15994)]
    ctl = f[f + 37 < 15994] + 37
    y = p[:, low:16000]
    total = y.sum(1) / ref
    pred = np.array([components(z, f, ref)[0] for z in p])
    mask = np.array([detection(z, f) for z in p])
    selected = pred * mask

    # Per-line phase change after accounting for the FFT window separation.
    def phase(freq):
        a, b = c[0, freq], c[1, freq]
        dot = (b * a.conj()).sum(1) * np.exp(-2j * np.pi * 0.2 * freq)
        return abs(np.angle(dot)) <= np.pi / 3

    both = mask[0] & mask[1]
    coherent = both & phase(f)
    matched = (order >= 2) & (order <= 8)
    own = components(p[0], blind, ref)[0]
    ctrl = detection(p[0], ctl) & detection(p[1], ctl)
    return {
        "total": total,
        "early": short[low:16000].sum() / ref,
        "diffuse": np.median(y, axis=1) * y.shape[1] / ref,
        "selected": selected.sum(1),
        "allExcess": pred.sum(1),
        "residual": np.maximum(0, total - selected.sum(1)),
        "persistent": pred[0, both].sum(),
        "phase": pred[0, coherent].sum(),
        "harmonic": pred[0, both & (order > 0)].sum(),
        "partial": pred[0, both & matched].sum(),
        "blind": own.sum(),
        "blindPhase": own[phase(blind)].sum(),
        "counts": [
            len(f),
            both.sum(),
            coherent.sum(),
            len(ctl),
            ctrl.sum(),
            len(blind),
            matched.sum(),
            (both & matched).sum(),
        ],
    }


def prepare(x, r, t):
    def frame(a, d=0.18):
        k = round((t + a) * r)
        n = round(r * d)
        assert k >= 0 and k + n <= len(x)
        return x[k : k + n]

    c = np.array([spectrum(frame(a), r) for a in [0.02, 0.22, 0.42]])
    return c, power(c), power(spectrum(frame(0, 0.04), r))


def injection(c, r, ref, key):
    # Six fixed probes spaced over 2..8 kHz, independent of the template.
    f = np.array([2317, 3299, 4153, 5209, 6401, 7517])
    n = round(0.18 * r)
    t = np.arange(n) / r
    # Fourier response of a normalized exponential, exact periodic
    # translation on the zero-padded 1 Hz grid for integer frequencies.
    h = np.hanning(n)
    env = np.exp(-t / 0.3)
    env /= np.sqrt((h * h * env**2).sum() / (h @ h))
    z = np.fft.fft(h * env, n=r) / np.sqrt(r * (h @ h))
    out = []
    for delta in [0, 8]:
        bins = f[:, None] + np.arange(-16, 17)
        freq = f[:, None] + delta
        angle = 0.071 * key + f[:, None] * 0.31
        response = []
        for i in (0, 1):
            q = np.exp(1j * (angle + 2 * np.pi * freq * 0.2 * i))
            response.append(
                (z[bins - freq] * q - z[bins + freq] * q.conj()) / (1j * np.sqrt(2)) * np.exp(-0.2 * i / 0.3)
            )
        for level in [None, -40, -60, -80]:
            v = c[:2, bins] + np.array(response)[..., None] * (
                np.sqrt(ref * 10 ** (level / 10)) if level is not None else 0
            )
            a = power(v)
            x = a[:, :, 11:22].sum(2)
            y = (a[:, :, :6].sum(2) + a[:, :, -6:].sum(2)) * 11 / 12
            out.append(int((x > 10**0.6 * y).all(0).sum()))
    return out
