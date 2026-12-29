"""Independent checks of the unbaked plate impulses and their first modes.

The optional sparse eigensolve is only a check. No eigenvectors or impulses
from these tests are read by the CUDA generator or by the instrument.
"""
import argparse
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import eigsh


def smooth(x):
    a = np.clip(x, 0, 1)
    return a*a*(3 - 2*a)


def modes(h, rib_stiffness=21600., bridge_stiffness=33800.):
    """Assemble K = sum D^T W D explicitly, independently of the GPU stencil."""
    nx, ny = int(1.47/h) + 6, int(2.08/h) + 6
    iy, ix = np.indices((ny, nx)).reshape(2, -1)
    x, y = (ix - 2)*h, (iy - 2)*h

    def gap(x, y):
        left = .23*smooth((y - 1.80)/.28)
        right = 1.47 - .40*smooth(y - .55) - .43*smooth((y - 1.48)/.60)
        return np.minimum.reduce([x - left, right - x, y, 2.08 - y])

    def thickness(x, y):
        return .006 + .003*smooth(gap(x, y)/.54)

    active = gap(x, y) > 0
    ribs = sum(np.exp(-((y - .114 - .133*n - .008*np.sin(1.94*n))/.014)**2)
               for n in range(15))
    bass = np.exp(-((x - .405 - .18*(y - 1.35))/.026)**2)
    bass *= smooth((y - 1.08)/.09)*smooth((1.84 - y)/.09)
    treble = np.exp(-((x - 1.10 + .36*(y - .51) + .11*(y - .51)**2)/.032)**2)
    treble *= smooth((y - .20)/.12)*smooth((1.61 - y)/.12)
    bridges = bass + treble
    z = thickness(x, y)
    size = len(active)

    def bending(weights, offsets, stiffness):
        # Zero extension through two inactive guard layers on all four sides.
        d = sp.diags(weights, offsets, (size, size), format="csr")[:, active]/h**2
        return d.T @ sp.diags(stiffness) @ d

    k = bending([1., -2., 1.], [-1, 0, 1], 32*(z/.008)**3 + rib_stiffness*ribs)
    k += bending([1., -2., 1.], [-nx, 0, nx], 505*(z/.008)**3 + bridge_stiffness*bridges)
    k += bending([1., -1., -1., 1.], [0, 1, nx, nx + 1],
                 98*(thickness(x + .5*h, y + .5*h)/.008)**3)
    m = sp.diags((450*z + 10.6*ribs + 14.4*bridges)[active], format="csc")
    omega2 = eigsh(k, k=5, M=m, sigma=0., v0=np.ones(m.shape[0]), return_eigenvectors=False)
    f = np.sqrt(omega2)/(2*np.pi)
    print(f"{h*1000:g} mm, {m.shape[0]} points, modes Hz {f.round(2)}")
    return f


def check_ir(path, modal):
    raw = np.fromfile(path, dtype="<f4").reshape(-1, 4).astype(float)
    rate = round(len(raw)/.60)
    assert rate >= 32000 and int(rate*.60) == len(raw)
    assert np.isfinite(raw).all()
    assert np.max(abs(raw.sum(axis=0))) < 1e-5
    assert np.max(abs(raw[[0, -1]])) < 1e-10
    energy = (raw*raw).sum(axis=0)
    assert np.allclose(energy.reshape(2, 2).sum(axis=1), 2, atol=1e-5)
    tail = 10*np.log10((raw[-rate//10:]**2).sum(axis=0)/energy)
    assert min(energy) > .4 and max(tail) < -42
    assert max(abs(np.corrcoef(raw.T) - np.eye(4)).flat) < .96

    # Directly check the three separated low modes. The 4th and 5th overlap.
    # The bin width here is 0.1 Hz, the time aperture is still only 600 ms.
    y = np.fft.rfft(raw, axis=0, n=10*rate)
    s = np.linalg.norm(y[:1300], axis=1)
    peaks = []
    for mode in modal[:3]:
        lo, hi = round((mode - 6)*10), round((mode + 6)*10)
        peaks.append((lo + np.argmax(s[lo:hi]))/10)
    assert np.max(abs(peaks - modal[:3])) < 2.
    assert np.sum(abs(y[140000:])**2)/np.sum(abs(y)**2) < 1e-7

    left, right = (y[1500:5501, :2] + y[1500:5501, 2:]).T
    balance = 10*np.log10(np.sum(abs(left)**2)/np.sum(abs(right)**2))
    assert abs(balance) < 1
    print(f"{path.name} rate={rate} Hz, peaks Hz {np.array(peaks)}, "
          f"energy {energy.round(3)}, tail dB {tail.round(1)}, "
          f"150-550 Hz equal-drive L/R {balance:.2f} dB")
    return rate, y[:80001]/np.sqrt(rate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*")
    parser.add_argument("--mesh", action="store_true", help="compare 14, 10 and 8 mm")
    args = parser.parse_args()
    baseline = modes(.014, 10700., 13000.)
    modal = modes(.010)
    d274 = np.array([49, 67, 90, 114])
    for f in [baseline, modal]:
        print(f"first four vs. CIM D-274 model, MAE {np.mean(abs(f[:4] - d274)):.2f} Hz")
    assert np.max(abs(modal[:4] - d274)) < 5
    if args.mesh:
        modes(.014)
        finer = modes(.008)
        assert max(abs((finer[:4] - modal[:4])/finer[:4])) < .02
    ref = None
    for path in args.files:
        rate, result = check_ir(path, modal)
        if ref is not None:
            delta = np.linalg.norm(result - ref)/np.linalg.norm(ref)
            print(f"{rate} Hz normalized complex error below 8 kHz {delta:.4g}")
            assert delta < .001
        else:
            ref = result
