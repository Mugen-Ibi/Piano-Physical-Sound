"""R144: compare stereo output against the original release and support gates."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "framework"))
from native import Engine, Event, Library


def inputs(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--j", type=Path, required=True, help="baseline ABI 1 engine (firstOpen=89)")
    parser.add_argument("--f", type=Path, required=True, help="trial ABI 1 engine (firstOpen=92)")
    parser.add_argument("--out", type=Path, required=True, help="new directory for this stage's CSV tables")
    args = parser.parse_args()
    if not args.j.is_file() or not args.f.is_file() or args.j.samefile(args.f):
        parser.error("provide two distinct engine library files")
    try:
        args.out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(str(error))
    return args.out, (Library(args.j), Library(args.f))


TARGET = (89, 90, 91)
BOUNDARY = tuple(range(88, 94))
KEYS = (21, 33, 45, 48, 58, 59, 60, 61, 72, 84, *BOUNDARY, 96, 108)


@dataclass(frozen=True)
class Trial:
    keys: tuple
    mode: str = "single"
    pedal: int = 0
    soft: int = 0
    velocity: int = 80
    hold: int = 200
    gap: int = 0
    resonance: int = 1

    def events(self, sample):
        cc, on, off = Event.cc, Event.on, Event.off
        seq = [cc(0, 64, self.pedal), cc(0, 67, self.soft)]
        start = 100
        if self.mode == "early":
            seq.append(cc(0, 66, 127))
        for velocity in ((72, 100, 56, 80) if self.mode == "repeat" else (self.velocity,)):
            stop = start + self.hold
            for k in self.keys:
                t = start + (65 if self.mode == "select" and k == 91 else 0)
                seq.extend([on(sample(t), k, velocity), off(sample(stop), k)])
            if self.mode in ("select", "sost"):
                seq.append(cc(sample(start + 40), 66, 127))
            start = stop + self.gap
        up = stop + 400
        seq.extend(cc(sample(up), c, 0) for c in (64, 66, 67))
        return sorted(seq, key=lambda e: e.frame), stop, up


def trials(full):
    for k in (KEYS if full else BOUNDARY):
        for pedal in ((0, 32, 48, 64, 80, 127) if full and k in BOUNDARY else (0, 64, 127)):
            yield Trial((k,), pedal=pedal)
        if full:
            yield Trial((k,), resonance=0)
        if k in BOUNDARY:
            for mode in ("early", "sost"):
                yield Trial((k,), mode=mode)
            if full:
                for pedal in (0, 127):
                    yield Trial((k,), pedal=pedal, soft=127)
                for vel in (32, 80, 120):
                    for hold in (30, 200, 650):
                        if (vel, hold) != (80, 200):
                            yield Trial((k,), velocity=vel, hold=hold)
                for gap in (7, 18, 85):
                    yield Trial((k,), "repeat", hold=95, gap=gap)
    yield Trial((89, 92, 91), "select")
    for chord in (TARGET, BOUNDARY, (36, 48, 55, 60), (36, 60, 89, 92)):
        for pedal in ((0, 64, 127) if full else (0, 127)):
            yield Trial(chord, "chord", pedal=pedal)


def rms(x):
    return float(np.sqrt(np.mean(x*x)))


def peak(x):
    return float(np.max(np.abs(x)))


def db(a, b=1.):
    return float(20 * np.log10(max(a, 1e-15) / max(b, 1e-15)))


def band(x, rate, key):
    """Hann, +/-2.35% around equal temperament, same window and scale for A/B."""
    f0 = 440 * 2**((key-69)/12)
    hz = np.fft.rfftfreq(len(x), 1/rate)
    mask = np.abs(hz/f0 - 1) < .0235
    fft = np.fft.rfft(x*np.hanning(len(x))[:, None], axis=0)
    return float(np.linalg.norm(fft[mask]))


def compare(engines, rate, backend, trial):
    t = trial
    sample = lambda ms: round(ms * rate / 1000)
    events, stop, up = t.events(sample)
    split = sample(up)
    failures = []
    bands = []

    def check(test, label):
        if not test:
            failures.append(label)

    def render(engine):
        engine.set_parameters(resonance=t.resonance)
        engine.reset()
        head = engine.render(split, [e for e in events if e.frame < split])
        state = engine.state()
        latch = {"sost": 1, "select": 2}.get(t.mode, 0)
        check(state["held_keys"] == 0 and state["latched_keys"] == latch, "counts")
        for field, expected in (("sustain", t.pedal), ("rail", t.pedal), ("soft", t.soft),
                                ("sostenuto", 127 if t.mode in ("sost","early","select") else 0)):
            check(abs(state[field] - expected/127) < .0001, field)
        tail = engine.render(sample(600), [Event.cc(0, e.number, e.value) for e in events if e.frame == split])
        state = engine.state()
        check(all(state[k] == 0 for k in ("held_keys","latched_keys","sustain","rail","soft","sostenuto")), "clear")
        out = np.concatenate((head, tail)).astype(float)
        if not np.isfinite(out).all():
            raise ArithmeticError(f"Nonfinite: {t}")
        check(peak(out) <= 1.0001, "peak")
        return out

    a, b = map(render, engines)
    def window(lo, hi):
        sl = slice(sample(stop+lo), sample(stop+hi))
        return a[sl], b[sl]

    def delta(lo, hi):
        j, f = window(lo, hi)
        return db(rms(f), rms(j))

    note = t.keys[0]
    onset = delta(100-stop, 140-stop)
    tail, clear = delta(120,300), delta(520,700)
    residual = db(rms(b-a), rms(a))
    # Include the sample straddling note-off.
    def slope(x, lo, hi):
        return peak(np.diff(x[sample(stop+lo)-1:sample(stop+hi)], axis=0))
    slope_change = db(slope(b,0,45), max(slope(a,0,45), slope(b,-25,0)))
    if len(t.keys) == 1 and t.mode != "repeat":
        check(abs(onset) <= .5, "onset")
        if t.pedal == 0 and t.mode == "single":
            check(slope_change <= 6, "slope")
            if note not in TARGET:
                check(residual <= -30, "control")
        if note in TARGET and t.hold == 200 and t.velocity == 80:
            if t.mode == "sost" or t.pedal == 127:
                check(abs(tail) <= 1, "support")
                check(clear <= -6, "end")
            elif t.pedal == 0:
                check(tail <= -6, "release")
    if t.pedal == 0 and (t.keys == TARGET or (t.mode == "repeat" and note in TARGET)):
        check(tail <= 0, "chord/repeat")
    if t.pedal == 127 and t.mode == "chord":
        check(abs(tail) <= 1, "chord-pedal")
    if t.mode == "select":
        for key in t.keys:
            def change(ms):
                aa, bb = window(ms, ms+180)
                return db(band(bb, rate, key), band(aa, rate, key))
            held, freed = change(120), change(520)
            check(held <= -6 if key == 91 else abs(held) <= 1, f"select-{key}")
            check(freed <= -6 if key != 92 else abs(freed) <= 1, f"freed-{key}")
            bands.append(dict(rate=rate, backend=backend, key=key, held_db=held, freed_db=freed))
    y0, y1 = window(120,300)
    row = dict(rate=rate, backend=backend, mode=t.mode, keys="+".join(map(str,t.keys)),
               velocity=t.velocity, hold_ms=t.hold, gap_ms=t.gap, cc64=t.pedal, cc67=t.soft,
               resonance=t.resonance, attack_db=onset, first15_db=delta(0,15),
               next30_db=delta(15,45), mid_db=delta(45,120),
               tail_db=tail, cleared_db=clear, tail_J_dbfs=db(rms(y0)),
               tail_F_dbfs=db(rms(y1)), diff_tail_dbfs=db(rms(y1-y0)),
               diff_all_db=residual, diff_all_dbfs=db(rms(b-a)), peak_J=peak(a), peak_F=peak(b),
               slope_db=slope_change, exact=np.array_equal(a,b),
               fail=",".join(failures))
    if failures:
        print(rate, backend, t, failures, flush=True)
    return row, bands


def save(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 7) if isinstance(v, float) else v for k, v in row.items()})


def main():
    out, libs = inputs(__doc__)
    rows, bands = [], []
    print([lib.backends() for lib in libs], flush=True)
    for rate, backend, full in ((48000, "avx2", True), (44100, "sse2", False), (96000, "avx2", False)):
        if not all(backend in lib.backends() for lib in libs):
            backend = "sse2"
        with Engine(libs[0], rate, backend) as a, Engine(libs[1], rate, backend) as b:
            print(rate, backend, a.parameters(), flush=True)
            if a.parameters() != b.parameters():
                raise ValueError("Different defaults")
            for trial in trials(full):
                row, selected = compare((a, b), rate, backend, trial)
                rows.append(row)
                bands.extend(selected)
            print(len(rows), "pairs so far", flush=True)
    save(out / "pairs.csv", rows)
    save(out / "select.csv", bands)
    rejected = sum(bool(row["fail"]) for row in rows)
    print(rejected, "rejected pairs")
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
