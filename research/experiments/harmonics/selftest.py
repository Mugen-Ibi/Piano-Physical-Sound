"""Spectral detector unit checks on mathematical signals only."""

import numpy as np

from .lines import band, db, detection, injection, persistent, power, prepare, template


def check():
    if not __debug__:
        raise RuntimeError("Enable detector assertions")
    for r in [44100, 48000, 96000]:
        t = np.arange(r) / r
        k = 60
        u = np.sin(2 * np.pi * 3333 * t)
        x = np.stack([u, u], axis=1)
        c, p, short = prepare(x, r, 0)
        assert np.allclose(p.sum(1), 0.5, rtol=0.00001)
        f = persistent(p)
        assert 3333 in f
        assert not detection(p[0], np.array([3370]))[0]
        v = band(c, p, short, np.array([3333]), np.array([3]), np.array([3333]), 2000, 0.5)
        assert 0.7 < v["phase"] < 1.01
        assert injection(c * 0, r, 0.5, k) == [0, 6, 6, 6, 0, 0, 0, 0]
        assert injection(c * 0, r, 0.5, k) == injection(c * 0, r, 0.001, k)
        f = np.array([220, 440, 661, 882])
        energy = np.zeros(16000)
        energy[f] = 1
        assert np.array_equal(template(f, energy, 220), np.arange(1, 5))
        assert np.allclose(db(power(c * 3).sum(1) / 4.5), 0, atol=0.001)
        print(r, "passed")


if __name__ == "__main__":
    check()
