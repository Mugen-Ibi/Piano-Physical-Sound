import os

for k in ["OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"]:
    os.environ[k] = "1"
import json
from hashlib import sha256
from pathlib import Path
from models import v, here, work, common
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from scipy.signal import butter, sosfiltfilt
from research.framework.render import Batch
from research.experiments.release.common import m
import keyoff, articulation as art

source = common.REFERENCE


def measure(rate, x, p, real):
    start, off, key, _ = p.notes[0]

    def filt(x, cut, kind):
        return sosfiltfilt(butter(3, cut, kind, fs=rate, output="sos"), x, axis=0)

    y = common.highpass(rate, x)

    def power(t, d, z=y):
        return m.power(m.slices(rate, z, t, t + d))

    shift = common.first_offset(y, rate, start, background_end=0.21)
    r = keyoff.measure(rate, x, p, shift * 1000, reference=real)
    a = {
        k: r[k]
        for k in ["early", "key_curve", "low", "rail", "frame", "low_peak_ms", "pre", "rise", "post"]
        if k in r
    }
    a["shift"] = 1000 * shift
    if key >= 72:
        low = filt(y, [60, 350], "bandpass")
        for label, offset in [("", shift), ("Midi", 0)]:
            c = np.mean(
                [
                    [power(t + offset + j / 1000, 0.02, low) for j in range(0, 141, 10)]
                    for _, t, *_ in p.notes[:2]
                ],
                0,
            )
            a["abs" + label] = m.fs.db(c.max())
            a["rel" + label] = a["abs" + label] - r["early"]
            a["ms" + label] = 10 + 10 * int(c.argmax())
    if p.style == "RE":
        n = round(0.08 * rate)
        f = np.fft.rfftfreq(n, 1 / rate)
        window = np.hanning(n)

        def band(t):
            j = round(t * rate)
            z = np.fft.rfft(y[j : j + n] * window[:, None], axis=0)
            return (abs(z[(f >= 40) & (f <= 10000)]) ** 2).sum() / (n * (window**2).sum())

        a["gap"] = m.fs.db(np.mean([band(t + shift + 0.16) for _, t, *_ in p.notes[:2]])) - r["early"]
        events = art.extract(rate, x, p, shift)["events"]
        for name in ("low", "frame", "air"):
            levels = np.array([event["attack"][name]["level"] for event in events])
            for group, indices in [("first", slice(1, 3)), ("last", slice(-5, None))]:
                a[name + group] = abs(levels[indices] - levels[0]).mean()
    return a


def one(path):
    match, key, midi, p = common.event(path)
    notes = p.notes
    duration, events = m.parse(midi, timeline=True)
    rate, x = m.fs.read(source / path.name, seconds=9)
    result = dict(
        id=p.id,
        key=key,
        dyn=match[2],
        style=p.style,
        ped=p.pressed,
        velocity=notes[0][3],
        real=measure(rate, x, p, True),
        mid=sha256(midi).hexdigest(),
        wav=m.fs.sha(source / path.name),
    )
    strikes = [e.frame for e in events if e.kind == 1]
    offs = [e.frame for e in events if e.kind == 2]
    result["hold"] = list((np.array(offs) - strikes) / 48)
    result["catch"] = []
    for tag in "BWF":
        depth = 0.0
        times = []
        for i, (on, off) in enumerate(zip(strikes, offs)):
            depth = 1 - (1 - depth) * np.exp(-(off - on) / 1728) if tag == "W" else 1.0
            time = round(1728 * np.sqrt(depth))
            gap = strikes[i + 1] - off if i + 1 < len(strikes) else 999999
            times.append(time)
            if gap <= time:
                depth = max(0, depth - (gap / 1728) ** 2)
            else:
                depth = 0.0
        result["catch"].append(
            sum(b - a <= t for a, b, t in zip(offs, strikes[1:], times)) if key >= 71 else 0
        )
        if tag == "W":
            result["travel"] = [t / 48 for t in times]
        digest, y = batches[tag].performance(duration, events)
        result["hash" + tag] = digest
        if tag == "B":
            assert digest == m.fs.sha(path), path
            baseline = y
        assert np.array_equal(y[: offs[0]], baseline[: offs[0]])
        same = np.array_equal(y, baseline)
        assert same or key >= 71
        result[tag] = dict(result["B"]) if tag != "B" and same else measure(48000, y[: 9 * 48000], p, False)
        result[tag].update(
            peak=np.max(abs(y)),
            jump=np.max(abs(np.diff(y, axis=0))),
            same=same,
            over=int((abs(y) > 0.68).sum()),
        )
    return result


def encode(a):
    if isinstance(a, np.ndarray):
        return a.tolist()
    return float(a)


if __name__ == "__main__":
    freeze = json.loads((work / "freeze.json").read_bytes())
    for name in ["plan.md", "models.py", "study.py", "summary.py"]:
        assert m.fs.sha(here / name) == freeze[name]
    assert m.fs.sha(Path(common.__file__)) == freeze["common.py"]
    batches = {t: Batch(v.verify(work / t)) for t in "BWF"}
    for tag in batches:
        assert v.identity(work / tag)["patch_sha256"] == freeze[tag]["patch"]
    paths = common.cohort()
    print(batches["B"].descriptor, flush=True)
    with ThreadPoolExecutor(2) as pool, (work / "rows.jsonl").open("x") as stream:
        for i, a in enumerate(pool.map(one, paths)):
            print(json.dumps(a, default=encode, allow_nan=False), file=stream, flush=True)
            if i % 20 == 0:
                print(i + 1, flush=True)
