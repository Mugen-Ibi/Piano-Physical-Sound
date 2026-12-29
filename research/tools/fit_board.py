"""Reproduce the off-line mobility proposal from short partial-power tables.

Only the two development sets enter the fit. No waveforms, keys or velocity
layers are stored in the instrument. Inspect the regularized curve before
choosing how much of it to apply, then re-render and measure the instrument.
"""
import numpy as np
from scipy.optimize import least_squares

from acoustics import read_results


def basis(hz):
    index = np.clip(6 * np.log2(hz / 32.703), 0, 44)
    i = min(int(index), 43)
    row = np.zeros(45)
    row[i:i+2] = 1 - (index-i), index-i
    return row


def observations():
    for suffix in ("", "-validation"):
        for ref, sim in zip(read_results("iowa" + suffix), read_results("frame" + suffix),
                            strict=True):
            if (ref["key"], ref["dynamic"]) != (sim["key"], sim["dynamic"]):
                raise ValueError("mismatched observations")
            if (ref["midi"] > 91 or not sim["B"] or not ref["B"] or
                    ref["cents"] is None or abs(ref["cents"]) > 55):
                continue
            orders = np.arange(1, 9)
            def power(row):
                return np.array([row[f"h{i}_db"] for i in orders], dtype=float)

            recorded, predicted = power(ref), power(sim)
            weights = 10**(.1*predicted)
            weights /= weights.sum()
            hz = sim["f1_hz"] * orders * np.sqrt(1 + sim["B"]*(orders**2 - 1))
            modes = np.stack([basis(f) for f in hz])
            # First-order change in relative dB = local gain minus change
            # in total power. A common microphone gain cancels here.
            for row, a, b in zip(modes, recorded, predicted, strict=True):
                if max(a, b) >= -34 and min(a, b) >= -53:
                    yield row - weights @ modes, a-b, .3 + 10**(.032 * max(a, b))


def main():
    matrix, delta, confidence = map(np.array, zip(*observations()))
    def residual(db):
        return np.r_[(matrix @ db - delta) * confidence, .72*db, .39*np.diff(db)]

    fit = least_squares(residual, np.zeros(45), loss="soft_l1", f_scale=3)
    if not fit.success:
        raise RuntimeError(fit.message)
    print("Proposed unattenuated dB correction at 1/6 octave spacing from C1")
    print(fit.x.round(2))
    print("Linearized development MAE (dB), before and after the full proposal")
    print(len(delta), np.mean(abs(delta)), np.mean(abs(matrix @ fit.x - delta)))


if __name__ == "__main__":
    main()
