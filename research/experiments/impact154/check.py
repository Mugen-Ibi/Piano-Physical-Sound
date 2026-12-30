"""R154 two-mode impulse only. Standard library, no files or engine calls."""

import math
import struct


def f(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def rotation(hz, loss, angle, dt, drive):
    decay = f(math.exp(f(-dt * loss)))
    theta = f(f(2 * f(math.pi) * hz) * dt)
    c, s = f(decay * f(math.cos(theta))), f(decay * f(math.sin(theta)))
    x, v = f(drive * f(math.sin(angle))), f(drive * f(math.cos(angle)))
    while True:
        x, v = f(f(c * x) + f(s * v)), f(f(c * v) - f(s * x))
        yield v


def mode(rate, key, shift, drive, j):
    ref = (941, 997)[j - 1]
    weight = f(f((0.83, 0.71)[j - 1]) * f(1.10))
    side = f(f(-0.47) * f(math.sin(f(f(0.014) * ref))))
    angle = f(f(f(0.087) * j * (key - 74)) + f(f(1.31) * j * j))
    ring, rise = (rotation(ref + shift, loss, angle, f(1 / rate), drive)
                  for loss in (85, 191.25))
    for a, b in zip(ring, rise):
        mid = f(f(a * weight) - f(b * weight))
        yield mid, f(mid * side)


def energy(rate, key, shift, drive=1.0):
    a, b = (mode(rate, key, shift, drive, j) for j in (1, 2))
    total = 0.0
    for _ in range((3 * rate + 25) // 50):
        x, s = next(a)
        y, t = next(b)
        mid, side = f(x + y), f(s + t)
        total += f(mid + side) ** 2 + f(mid - side) ** 2
    return total


def main():
    keys = tuple(12 * (octave + 1) + pitch for octave, pitch in
                 ((6, 7), (7, 2), (7, 9), (7, 7), (7, 2), (6, 10)))
    assert keys == (91, 98, 105, 103, 98, 94)
    mixed = {91: 1, 105: 1, 103: 1, 98: -1, 94: -1}
    assert tuple(mixed[k] for k in keys) == (1, -1, 1, 1, -1, -1)
    print("rate key gain(-60) gain(+60) max_abs_error_dB")
    for rate in (44100, 48000, 88200, 96000):
        for key in sorted(mixed):
            ref = energy(rate, key, 0)
            gains, errors = [], []
            for shift in (-60, 60):
                gain = f(math.sqrt(ref / energy(rate, key, shift)))
                result = energy(rate, key, shift, gain)
                gains.append(gain)
                errors.append(abs(10 * math.log10(result / ref)))
            print(rate, key, *(f"{g:.8f}" for g in gains), f"{max(errors):.8f}")
            assert max(errors) < 0.0001


if __name__ == "__main__":
    main()
