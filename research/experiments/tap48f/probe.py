"""R48f. One-frame note-off perturbations, fixed second attack, no playback."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.experiments.strike48 import cohort
from research.framework import native, pcm, render
from research.framework import provenance as p

PARENT = "343395634626770e59993156249754617a36f763"
KEYS = (60, 70, 71, 80, 88, 89, 90, 96)
GAPS = (1727, 1728, 1729, 1730)
FIRST, SECOND, END = 4800, 12000, 21600
V = 80


def rms(x):
    return np.sqrt(np.mean(x**2))


def db(x):
    return float(20 * np.log10(x)) if x else None


def measure(a, b):
    delta = b - a
    post = delta[SECOND:]
    window = np.hanning(len(post))[:, None]
    freq = np.fft.rfftfreq(len(post), 1 / pcm.RATE)

    def energy(samples):
        power = np.abs(np.fft.rfft(samples * window, axis=0)) ** 2
        power[[0, -1]] *= 0.5
        return power.sum(), power[(40 <= freq) & (freq <= 500)].sum()

    total, band = energy(post)
    total_a, band_a = energy(a[SECOND:])
    total_b, band_b = energy(b[SECOND:])
    return dict(
        pre=db(rms(delta[SECOND - 1920 : SECOND])),
        post=db(rms(post)),
        early=db(rms(post[:960])),
        late=db(rms(post[4800:])),
        peak=db(np.max(np.abs(post))),
        relative=db(rms(post) / rms(a[SECOND:])),
        band_pct=float(100 * band / total) if total else None,
        band_change=db(np.sqrt(band_b / band_a)),
        full_change=db(np.sqrt(total_b / total_a)),
    )


def run(out):
    out.mkdir(parents=True)
    path, identity = cohort.SUITE.inspect(cohort.DEFAULT, "control")
    if identity["model"]["source"] != PARENT or pcm.RATE != 48000:
        raise ValueError("Unexpected control or rate")
    batch = render.Batch(path, backend="avx2")
    engine = batch.instance()
    sources = (__file__, cohort.__file__, render.__file__, native.__file__, pcm.__file__, p.__file__)
    start = dict(
        id="R48f",
        time=p.timestamp(),
        host=p.environment(),
        engine=identity,
        checkout=p.git("rev-parse", "HEAD"),
        render=batch.descriptor | {"encoding": "raw-f32le"},
        code={Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in sources},
        first=FIRST,
        second=SECOND,
        end=END,
        velocity=V,
        keys=KEYS,
        gaps=GAPS,
    )
    p.write_new(out / "start.json", start)

    def synth(key, cc, step, gap, chunk=native.MAX_FRAMES):
        events = [
            native.Event.cc(0, 64, cc),
            native.Event.on(FIRST, key, V),
            native.Event.off(SECOND - gap, key),
            native.Event.on(SECOND, key + step, V),
        ]
        engine.reset()
        signal = render.schedule(engine, END, events, chunk=chunk)
        if not np.isfinite(signal).all():
            raise ValueError("Non-finite samples")
        return signal

    hashes, rows = {}, []
    for key in KEYS:
        for cc in (0, 127):
            for step in (0, 1):
                signals = []
                for gap in GAPS:
                    x = synth(key, cc, step, gap)
                    if key == 90 and not np.array_equal(x, synth(key, cc, step, gap, chunk=257)):
                        raise ValueError("Block-sensitive rendering")
                    hashes[f"{key}/{cc}/{step}/{gap}"] = sha256(x.astype("<f4").tobytes()).hexdigest()
                    signals.append(x.astype(np.float64))
                for gap, a, b in zip(GAPS[:-1], signals[:-1], signals[1:], strict=True):
                    if not np.array_equal(a[: SECOND - gap - 1], b[: SECOND - gap - 1]):
                        raise ValueError("Changed before release")
                    rows.append(dict(key=key, cc=cc, step=step, gap=gap, **measure(a, b)))
    if cohort.SUITE.inspect(cohort.DEFAULT, "control")[1] != identity:
        raise ValueError("Changed build")
    p.write_new(out / "rows.json", dict(hashes=hashes, rows=rows))
    done = {name: p.digest(out / name) for name in ("start.json", "rows.json")}
    p.write_new(out / "done.json", done)
    print(done)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    name = parser.parse_args().run
    if not name.isalnum():
        parser.error("Expected an alphanumeric run ID")
    run(p.ROOT / "artifacts/rd07/tap48f" / name)
