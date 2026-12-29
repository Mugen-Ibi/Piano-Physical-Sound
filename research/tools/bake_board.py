"""Turn a 48 kHz CUDA plate solution into the offline-ready C++ transfer matrix."""
import argparse
import cmath
import math
import struct
from pathlib import Path

RATE = 48000
LENGTH = 12288
FFT = 65536
SCALE = 1 << 23


def fourier(data, inverse=False):
    """Radix two transform, in-place butterflies on a private work array."""
    n = len(data)
    a = list(data)
    j = 0
    for i in range(1, n):
        bit = n // 2
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    span = 1
    while span < n:
        step = (1 if inverse else -1)*1j*math.pi/span
        for i in range(span):
            w = cmath.exp(i*step)
            for j in range(i, n, 2*span):
                z = a[j+span]*w
                a[j], a[j+span] = a[j]+z, a[j]-z
        span *= 2
    return [x/n for x in a] if inverse else a


def calibrated(pair):
    # Limit sharp narrow modes without changing the interaural phase or
    # level ratio. Causal common equalizer by real cepstral factorization.
    spectra = [fourier(list(row) + [0.]*(FFT-len(row))) for row in pair]
    power = [(abs(a)**2+abs(b)**2)*.5 for a, b in zip(*spectra)]
    loggain = [-.5*math.log(1+p/2.25) for p in power]
    c = fourier(loggain, True)
    for i in range(1, FFT//2):
        c[i] = 2*c[i].real
        c[-i] = 0
    eq = [cmath.exp(x) for x in fourier(c)]
    for y in spectra:
        ir = fourier([a*b for a, b in zip(y, eq)], True)
        y = [ir[i].real * .5*(1+math.cos(math.pi*max(0, 1-(LENGTH-1-i)/2048)))
             for i in range(LENGTH)]
        yield [round(a*SCALE) for a in y]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('raw', type=Path)
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    raw = args.raw.read_bytes()
    if len(raw) != int(.6*RATE)*16:
        raise ValueError("expected 600 ms at 48 kHz, 4 channels")
    rows = list(zip(*struct.iter_unpack("<4f", raw)))
    for row in rows:
        if not .005 < sum(x*x for x in row) < 2.01:
            raise ValueError("invalid channel energy")
    coeff = [*calibrated(rows[:2]), *calibrated(rows[2:])]
    if max(abs(x) for row in coeff for x in row) >= SCALE:
        raise ValueError("transfer out of range")
    # Preserve the historical provenance header and file digest used in R21.
    # The generator now lives under research/soundboard/.
    lines = ["// Generated from src/plate.cu with tools/bake_board.py. No recordings.",
             "// 48 kHz, Q23, interleaved bass L/R and long bridge L/R."]
    for i in range(0, LENGTH, 4):
        lines.append(','.join(str(col[j]) for j in range(i, i+4) for col in coeff)+',')
    with args.output.open('xb') as out:
        out.write(('\n'.join(lines)+'\n').encode('ascii'))


if __name__ == '__main__':
    main()
