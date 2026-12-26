"""No file rendering, no device. Only MAPS ENSTDkCl isolated dev examples."""

import os

for k in ["OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"]:
    os.environ[k] = "1"
import ctypes as ct, math
from concurrent.futures import ThreadPoolExecutor
from models import check, work, common, frozen, sha256, json
from research.experiments.release.common import m
import numpy as np
from scipy.signal import sosfiltfilt, butter
from research.framework.render import Batch, schedule
from research.framework import pcm

source = common.REFERENCE
rate = 48000
axes = dict(
    origin=["strings", "passive", "fall", "landing", "kick", "other"],
    transfer=["room", "plate", "board", "direct"],
)


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-20))


def power(x):
    return (x * x).mean()


def band(x, r, cut, kind):
    return sosfiltfilt(butter(3, cut, fs=r, btype=kind, output="sos"), x, axis=0)


def window(x, r, t, d):
    return m.slices(r, x, t, t + d)


def extract(x, r, p, shift=None, extra=False):
    # Keep only 20..160 ms full-band and the specified low windows.
    y = common.highpass(r, x[: 9 * r])
    t = p.notes[0][0]
    if shift is None:
        shift = common.first_offset(y, r, t, background_end=0.21)
    z = band(y, r, [60, 350], "bandpass")
    offs = [n[1] for n in p.notes[:2]]

    def stack(at, lo, d):
        return np.concatenate([window(z, r, o + lo, d) for o in at])

    def curve(offset):
        # At 44.1 and 48 kHz all 10/20 ms steps have integer lengths.
        return np.stack([stack(offs, offset + i * 0.01, 0.02) for i in range(15)])

    a = dict(
        early=window(y, r, t + shift + 0.02, 0.14).copy(),
        peak=curve(shift),
        raw=curve(0.0),
        tail=stack([p.stop], shift + 0.8, 0.08),
    )
    if p.style == "RE":
        a["gap"] = stack(offs, shift + 0.16, 0.08)
    if extra:
        a.update(minus=curve(shift - 0.02), plus=curve(shift + 0.02), bg=window(z, r, 0.11, 0.10).copy())
    return shift, a


def levels(a):
    out = {}
    for k, x in a.items():
        if x.ndim == 2:
            out[k] = db(power(x))
        else:
            v = (x * x).mean((1, 2))
            out[k] = db(v.max())
            out[k + "Time"] = 10 + 10 * int(v.argmax())
    return out


def ratio(x, z):
    xx = power(x)
    if xx < 1e-12:
        return None
    return [float((z * x).mean() / xx), float(power(z) / xx), float(db(power(x - z)) - db(xx))]


def render(batch, duration, events):
    engine = batch.instance()
    engine.reset()
    x = schedule(engine, math.ceil((duration + 4) * rate), events)
    assert np.isfinite(x).all()
    return x


def bounds(x, z):
    rms = 0.0
    peak = 0.0
    denom = 0.0
    for j in range(0, len(x), 48000):
        a = x[j : j + 48000].astype(float)
        e = z[j : j + 48000] - a
        peak = max(peak, float(abs(e).max()))
        rms += (e * e).sum()
        denom += (a * a).sum()
    return [peak, float(np.sqrt(rms / denom))]


def limited(x):
    u = np.abs(x)
    return np.where(u < 0.68, x, np.copysign(0.68 + 0.31 * (u - 0.68) / (0.31 + u - 0.68), x))


def one(path):
    match, key, midi, p = common.event(path)
    notes = p.notes
    duration, events = m.parse(midi, timeline=True)
    row = dict(
        id=p.id,
        key=key,
        dyn=match[2],
        style=p.style,
        ped=p.pressed,
        velocity=notes[0][3],
        mid=sha256(midi).hexdigest(),
        wav=m.fs.sha(source / path.name),
        base=m.fs.sha(path),
    )

    def run(mode):
        select(mode)
        return render(probe, duration, events)

    b = render(base, duration, events)
    assert np.array_equal(b.view("u4"), run(0).view("u4")), path
    n = rate // 4
    faded = b.copy()
    faded[-n:] *= (np.arange(n - 1, -1, -1, dtype=np.float32) / np.float32(n))[:, None]
    assert pcm.digest(pcm.quantize(faded)) == row["base"], path
    del faded
    shift, obs = extract(b, rate, p, extra=True)
    row["output"] = levels(obs)
    row["shift"] = shift * 1000
    x = run(1)
    row["limit"] = bounds(x, b)
    row["relimit"] = float(abs(limited(x) - b).max())
    assert row["relimit"] <= 2.0e-7, path
    del b
    # Compare independent probe renders before any filtering or integration.
    stems = {}
    err = {}
    for axis, names in axes.items():
        if axis == "origin":
            main, sym, fall, mech, free, other = (run(i) for i in range(2, 8))
            parts = [main, sym, fall, mech - free, free - other, other]
            del main, sym, fall, mech, free, other
        else:
            dry, noplate, direct = (run(i) for i in range(8, 11))
            parts = [x - dry, dry - noplate, noplate - direct, direct]
            del dry, noplate, direct
        total = np.zeros_like(x, dtype=float)
        for z in parts:
            total += z
        err[axis] = bounds(x, total)
        assert err[axis][0] <= 2e-5 and err[axis][1] <= 1e-4, (path, axis, err[axis])
        del total
        for k, z in zip(names, parts):
            stems[k] = extract(z, rate, p, shift)[1]
        del parts, z
    select(0)
    row["bounds"] = err
    r, ref = m.fs.read(source / path.name, seconds=9)
    delta, y = extract(ref, r, p, extra=True)
    row["real"] = levels(y)
    row["shiftReal"] = delta * 1000
    full = extract(x, rate, p, shift)[1]
    row["full"] = levels(full)
    row["paths"] = {}
    for name, part in stems.items():
        ratios = {}
        for k, z in full.items():
            a = part[k]
            if z.ndim == 3:
                i = int(np.argmax((z * z).mean((1, 2))))
                a, z = a[i], z[i]
            ratios[k] = ratio(z, a)
        row["paths"][name] = dict(at=ratios, without=levels({k: v - part[k] for k, v in full.items()}))
    return row


if __name__ == "__main__":
    assert json.loads((work / "freeze.json").read_bytes()) == frozen()
    base = Batch(check("baseline"), backend="avx2")
    probe = Batch(check("probe"), backend="avx2")
    assert base.descriptor == probe.descriptor
    library = ct.CDLL(str(check("probe")))
    select = library.path37_select
    select.restype = None
    select.argtypes = [ct.c_int]
    paths = common.cohort()
    with (work / "rows.jsonl").open("x") as stream, ThreadPoolExecutor(2) as pool:
        for i, a in enumerate(pool.map(one, paths)):
            print(json.dumps(a, default=float, allow_nan=False), file=stream, flush=True)
            if i % 20 == 0:
                print(i + 1, flush=True)
