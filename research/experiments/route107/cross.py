"""R107, simulated isolated notes only. Pass the directory of existing captures."""
from itertools import combinations
from pathlib import Path
import argparse

import numpy as np
from scipy.signal import butter, fftconvolve, sosfiltfilt

RATE = 48000
FILTER = butter(3, 20, "highpass", fs=RATE, output="sos")
BITS = (1, 2, 4, 8, 16, 32)
NAMES = ("D", "P", "S", "N8", "N16", "N32", "R")
MASKS = (0, *BITS, 6, 7, 56, 63)
WINDOWS = ((0, 8), (8, 25))


def load(folder):
    # 64 bypasses the limiter. Compare with the actual outputs for 0 and 6.
    bank = {}
    for m in MASKS:
        with np.load(folder / f"{64+m}.npz", allow_pickle=False) as d:
            if m == 0:
                pairs, sha, backend = d["pairs"], d["sha"], d["backend"]
                assert len(set(map(tuple, pairs))) == len(pairs)
            assert np.array_equal(d["pairs"], pairs)
            assert sha == d["sha"] and backend == d["backend"]
            bank[m] = d["tones"]
            assert bank[m].shape == (len(pairs), RATE//2, 2)
            assert np.max(np.abs(bank[m])) < .68
        if m in (0, 6):
            with np.load(folder / f"{m}.npz", allow_pickle=False) as d:
                assert np.array_equal(d["pairs"], pairs)
                assert np.array_equal(d["tones"], bank[m])
            print("exact pre/post", m, "peak", np.max(np.abs(bank[m])))
    print("probe", sha, backend, "unique k,v", len(pairs))
    return pairs, bank


def measure(key, bank, index):
    # Match initial.py, including padding and the common J onset for all masks.
    f = 440 * 2**((int(key)-69)/12)
    x = np.stack([bank[m][index] for m in MASKS]).astype(float)
    x = sosfiltfilt(FILTER, np.pad(x, ((0, 0), (480, 0), (0, 0))), axis=1)
    wave = np.hanning(192)*np.exp(-2j*np.pi*f*np.arange(192)/RATE)
    env = np.linalg.norm(fftconvolve(x[0], wave[:, None], "same", axes=0), axis=1)
    on = int(np.argmax(env >= .12*env.max()))
    for start, stop in WINDOWS:
        w = np.hanning((stop-start)*48)
        frame = x[:, on+48*start:on+48*stop, :]
        z = np.fft.rfft(frame*w[None, :, None], n=4096, axis=1)
        hz = np.fft.rfftfreq(4096, 1/RATE)
        for band, bins in (("H1", abs(hz-f) <= max(.12*f, 160)),
                           ("810-1120", (810 <= hz) & (hz <= 1120))):
            spectra = z[:, bins, :].reshape(len(x), -1)
            energy = np.sum(abs(spectra)**2, axis=1)
            assert np.min(energy) > 0
            omitted = spectra[0] - spectra[1:7]
            paths = np.vstack((omitted, spectra[-1]))
            # Normalization cancels the shared FFT and Hann factors.
            gram = (paths @ paths.conj().T).real * (100/energy[0])
            ratios = energy / energy[0]
            # Directly measured B = J - mask6. Check B = P+S independently.
            b = spectra[0] - spectra[7]
            b2 = 100*np.vdot(b, b).real/energy[0]
            cross = 200*np.vdot(spectra[7], b).real/energy[0]
            assert abs(b2 + cross + 100*(ratios[7]-1)) < 1e-9
            yield (band, start), (gram, ratios, b2, cross)


def report(title, rows, pairs, detail):
    g, q, b2, c = map(np.asarray, zip(*rows))
    print("\n", title, "n", len(q))
    print("mean %J, signs counted before rounding. R = mask63.")
    print("pair,2Re(mean),positive,negative")
    for i, j in combinations(range(7), 2):
        term = 2*g[:, i, j]
        print(f"{NAMES[i]}*{NAMES[j]},{term.mean():.7f},{sum(term>0)},{sum(term<0)}")
    print("mask,self,cross_with_retained,actual_removed,mean_delta_dB,min_dB,max_dB,"
          "louder,quieter,max_abs_residual_pp")
    for index, m in enumerate(MASKS[1:], start=1):
        sel = np.array([bool(m & bit) for bit in (*BITS, 0)])
        own = g[:, sel][:, :, sel].sum(axis=(1, 2))
        cross = 2*g[:, sel][:, :, ~sel].sum(axis=(1, 2))
        actual = 100*(1-q[:, index])
        db = 10*np.log10(q[:, index])
        residual = abs(actual-own-cross).max()
        if not residual < 1e-3:
            raise ArithmeticError(f"failed route reconstruction for mask {m}: {residual}")
        print(m, *(f"{v:.7f}" for v in (own.mean(), cross.mean(), actual.mean(),
                                         db.mean(), db.min(), db.max())),
              sum(db>0), sum(db<0), f"{residual:.8g}", sep=",")
    p = 2*g[:, 1, :]
    s = 2*g[:, 2, :]
    delta = 10*np.log10(q[:, 7])
    print("mask6 exact B=J-J6, splits from singles. Residuals in percentage points.")
    print("max |B2-(P2+S2+2PS)|, |2B*J6-sum|", abs(b2-(p[:, 1]+s[:, 2])/2-p[:, 2]).max(),
          abs(c-(p+s)[:, [0, 3, 4, 5, 6]].sum(axis=1)).max())
    print("key,v,delta6_dB,B2,2B*J6,P2,S2,2PS,2PD,2SD,2B*N8,2B*N16,2B*N32,2B*R,2P*R,2S*R")
    table = np.column_stack((delta, b2, c, p[:, 1]/2, s[:, 2]/2, p[:, 2],
                             p[:, 0], s[:, 0], (p+s)[:, 3:], p[:, 6], s[:, 6]))
    print("mean,-," + ",".join(f"{v:.7f}" for v in table.mean(axis=0)))
    if detail:
        for (k, v), row in zip(pairs, table):
            print(k, v, *(f"{value:.7f}" for value in row), sep=",")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path)
    args = parser.parse_args()
    pairs, bank = load(args.captures)
    rows = [dict(measure(k, bank, i)) for i, (k, _) in enumerate(pairs)]
    for lo, hi in ((89, 99), (100, 108)):
        for loud in (False, True):
            take = [i for i, (k, v) in enumerate(pairs) if lo <= k <= hi and (v >= 91) == loud]
            for band, start in rows[0]:
                group = f"{lo}-{hi} {'v>=91' if loud else 'v<91'} {band} {start}ms"
                report(group, [rows[i][band, start] for i in take], pairs[take], loud)


if __name__ == "__main__":
    main()
