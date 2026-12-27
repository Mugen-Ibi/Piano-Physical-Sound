"""R57a. Stereo narrowband envelopes of held development notes."""

import numpy as np

CENTERS = np.arange(180, 1821, 20)


def _bins(x, fs, onset, hz, width, centers):
    n = round(width * fs / 1000)
    w = np.hanning(n)
    phase = np.outer(hz, np.arange(n) / fs)
    kernel = np.ascontiguousarray((w / w.sum()) * np.exp(-2j * np.pi * phase))
    starts = round(onset * fs) + np.rint((centers - width / 2) * fs / 1000).astype(int)
    if starts[0] < 0:
        raise ValueError("Need 400 ms before the onset")
    if starts[-1] + n > len(x):
        return None
    return np.array([kernel @ x[i : i + n] for i in starts])


def _summary(z):
    # Local Fourier coefficients, without doubling positive frequencies.
    db = 10 * np.log10(np.mean(abs(z) ** 2, axis=2) + 1e-24)
    bg, y = db[0], db[1:]
    rise = y - np.minimum.accumulate(y, axis=0)
    peak = rise.argmax(axis=0)
    valley = np.array([np.argmin(y[: i + 1, j]) for j, i in enumerate(peak)])
    # Include the zero-rise case. Its selected valley is the initial frame.
    recovery = rise.max(axis=0)
    snr = y[valley, np.arange(len(peak))] - bg
    t = CENTERS - CENTERS.mean()
    residual = y - y.mean(axis=0) - np.outer(t, t @ y / (t @ t))
    return {
        "initial_db": y[0].tolist(),
        "final_change_db": (y[-1] - y[0]).tolist(),
        "ripple_db": np.sqrt(np.mean(residual**2, axis=0)).tolist(),
        "recovery_db": recovery.tolist(),
        "valley_ms": CENTERS[valley].tolist(),
        "peak_ms": CENTERS[peak].tolist(),
        "background_db": bg.tolist(),
        "initial_snr_db": (y[0] - bg).tolist(),
        "valley_snr_db": snr.tolist(),
        "minimum_snr_db": (y.min(axis=0) - bg).tolist(),
        "clean": ((y[0] - bg >= 20) & (snr >= 10)).tolist(),
        "recovery_median_db": float(np.median(recovery[4:])),
    }


def frequencies(key):
    n = np.arange(1, 13)
    return 440 * 2 ** ((key - 69) / 12) * n * np.sqrt((1 + 61e-6 * n * n) / (1 + 61e-6))


def measure(x, fs, onset, key):
    """High-passed stereo up to note-off. Onset in seconds. Arrays index H1..H12."""
    if x.ndim != 2 or x.shape[1] != 2 or not np.isfinite(x).all() or fs not in (44100, 48000):
        raise ValueError("Expected finite stereo at 44.1 or 48 kHz")
    hz = frequencies(key)
    out = {"hz": hz.tolist()}
    for width in (160, 240, 320):
        z = _bins(x, fs, onset, hz, width, np.r_[-240, CENTERS])
        out[str(width)] = None if z is None else _summary(z)
    return out


def modes36(x, fs, onset):
    """Exploratory rank-3 ESPRIT. Frequencies relative to the nearest demodulation center."""
    hz = frequencies(36)[4:]
    z = _bins(x, fs, onset, hz, 240, CENTERS)
    result = {}
    for skip in (0, 5):
        entries = []
        for f, pair in zip(hz, z[skip:].transpose(1, 0, 2), strict=True):
            blocks = [np.lib.stride_tricks.sliding_window_view(c, 30).T for c in pair.T]
            u = np.linalg.svd(np.hstack(blocks), full_matrices=False)[0][:, :3]
            poles = np.linalg.eigvals(np.linalg.lstsq(u[:-1], u[1:], rcond=None)[0])
            basis = poles ** np.arange(len(pair))[:, None]
            coeff = np.linalg.lstsq(basis, pair, rcond=None)[0]
            amp = np.linalg.norm(coeff, axis=1)
            order = np.argsort(-amp)
            offset = (np.angle(poles) / (2 * np.pi * 0.02) - f + 25) % 50 - 25
            entries.append(
                {
                    "offset_hz": offset[order].tolist(),
                    "relative_amp": (amp[order] / amp.max()).tolist(),
                    "modulus": abs(poles[order]).tolist(),
                    "relative_error": float(np.linalg.norm(pair - basis @ coeff) / np.linalg.norm(pair)),
                }
            )
        result[str(CENTERS[skip])] = entries
    return result


def original36(x, fs, onset):
    """The first 36P probe ended 60 ms later than the common panel."""
    z = _bins(x, fs, onset, frequencies(36), 240, np.arange(180, 1881, 20))
    db = 10 * np.log10(np.mean(abs(z) ** 2, axis=2) + 1e-24)
    return (db - np.minimum.accumulate(db, axis=0)).max(axis=0).tolist()
