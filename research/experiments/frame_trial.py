"""R33b. Fixed-input factorial check of frame weights and damping."""
import argparse
from collections import defaultdict
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
from scipy.signal import butter, sosfiltfilt

from research import compare, verify
from research.experiments import frame, structure
from research.framework import provenance as ledger, variant
from research.framework.render import Batch
from research.reproduce import canonical

import low_modes
import field_study as fs
import maps_study as ms

BASIS = structure.REVISIONS["R32"]
TREATMENTS = ("base", "weight", "loss", "even", "bottom", "flash")
PAIRS = (("base", "weight"), ("base", "loss"), ("base", "even"), ("weight", "even"), ("loss", "even"),
         ("even", "bottom"), ("even", "flash"))
METHODS = ("main", "p06", "p12", "harmonic", "command", "mono", "num-10", "num+10", "den-10", "den+10")


def edits(name):
    if name in structure.CHOICES:
        return structure.edits(name)
    if name == "rest":
        a = "path.pressure, path.railSide, path.caseMid, path.caseSide"
        return [variant.Edit("piano.cpp", a, "path.pressure, path.railSide, 0.f, 0.f")]
    old, new = {"loss": ("std::sqrt(factor)", "1"), "weight": ("loss * factor", "loss")}[name]
    edit, = structure.edits("even")
    compare.check(edit.after.count(old) == 1, "Unknown frame formula")
    return [replace(edit, after=edit.after.replace(old, new))]


def renderer(folder, name):
    identity = variant.identity(folder)
    compare.check(identity["changes"] == list(map(asdict, edits(name))) and
                  identity["source"]["commit"] == ledger.git("rev-parse", BASIS), "Unexpected variant")
    library = variant.verify(folder)
    batch = Batch(library)
    return batch, dict(source=identity, binary=ledger.digest(library), render=batch.descriptor)


def port(root):
    """Accept the R26 port only if the original pedal reports are reproduced."""
    reference = json.loads(frame.ORIGINAL.read_bytes())
    revision = ledger.git("rev-parse", structure.REVISIONS["R22"])
    results = {}
    for name in ("base", *frame.r26.LOCKED):
        label = "treble22" if name == "base" else name+"full"
        for split in ("dev", "check"):
            path = frame.r26.FOLDER/f"{split}-{label}"/"paired.json"
            original = reference["inputs"][path.relative_to(ledger.ROOT).as_posix()]
            run = f"R26-port-{name}-{split}"
            _, info = compare.load_trial(run, root)
            directory = ledger.location(run, root)
            start = json.loads((directory/"start.json").read_bytes())
            settings = start["settings"]
            compare.check(info["method"] == "memory" and info["revision"] == revision and
                          info["split"] == split and info["study"] == "paired" and
                          settings["variant"]["changes"] == list(map(asdict, structure.edits(name))),
                          "Wrong treatment or revision")
            result = verify.compare(path, directory/ledger.verify(directory)["output"])
            compare.check(result["input_reports"] == [original, info["report"]] and
                          result["engines"] == [reference["stages"][split][name]["engine"], info["engine"]],
                          "Different reference or engine")
            results[run] = dict(**result, trace=info["trace"], patch=info["variant"],
                                metric=info["metric"], seconds=ledger.verify(directory)["wall_seconds"])
    return dict(schema=1, experiment="R26-port", records=results, revision=revision,
                original=ledger.digest(frame.ORIGINAL), script=ledger.digest(__file__),
                outputs=sum(r["outputs"] for r in results.values()))


def local_onsets(audio, rate, origin, key):
    """Short-onset sensitivity only. Never use the result to change eligibility."""
    first = max(0, round((origin-.040)*rate))
    final = min(len(audio), round((origin+.200)*rate))
    block = audio[first:final]
    peak = np.max(abs(block), axis=1)

    def cross(x, frac, offset=0):
        if len(x) == 0 or np.max(x) <= 1.e-12:
            return None
        return (first + offset + int(np.argmax(x >= frac*np.max(x)))) / rate

    f = 440*2**((key-69)/12)
    half = round(2*rate/f)
    carrier = np.exp(-2j*np.pi*f*np.arange(len(block))/rate)
    win = np.hanning(2*half+1)
    if len(win) > len(block):
        raise ValueError("Insufficient material to observe the nominal fundamental")
    y = np.column_stack([np.convolve(s*carrier, win, "valid") for s in block.T])
    return dict(p06=cross(peak, .06), p12=cross(peak, .12),
                harmonic=cross(np.linalg.norm(y, axis=1), .12, half))


def values(rate, audio, origin, key, command=None):
    """Common 20 Hz high-pass, 40..159 Hz detector power, and recorded denominator."""
    if (not 32000 <= rate <= 192000 or audio.ndim != 2 or audio.shape[1] != 2 or
            not np.isfinite(audio).all() or not 57 <= key <= 108 or not 0 <= origin < len(audio)/rate):
        raise ValueError("Invalid instrument signal")
    filtered = sosfiltfilt(butter(3, 20, fs=rate, btype="highpass", output="sos"), audio, axis=0)
    origins = dict(main=origin, command=origin if command is None else command,
                   **local_onsets(filtered, rate, origin, key))
    mono = np.repeat(np.mean(filtered, axis=1, keepdims=True), 2, axis=1)
    levels, cache = {}, {}
    for method in METHODS:
        at = origins.get(method, origin)
        if at is None:
            continue
        n = at + {"num-10": -.01, "num+10": .01}.get(method, 0.)
        d = at + {"den-10": -.01, "den+10": .01}.get(method, 0.)
        if round(n*rate) < 0 or round((n+.26)*rate) > len(filtered):
            continue
        source = mono if method == "mono" else filtered
        scale = np.mean(ms.slices(rate, source, d+.020, d+.160)**2)
        if scale < 1.e-15:
            continue
        token = (method == "mono", n)
        if token not in cache:
            cache[token] = np.array([low_modes.pressure(ms.slices(rate, source, n+a/1000, n+b/1000),
                                                       rate)[1][-1] for a, b in frame.WINDOWS])
        levels[method] = fs.db(cache[token]/scale).round(5).tolist()
    compare.check("main" in levels, "Unavailable primary measurement")
    return dict(levels=levels, origins=origins)


def stimulus(row, split, real_paths, maps_rows):
    if row["group"].startswith("MAPS-"):
        info = maps_rows[row["source"]]
        name = info["id"]
        verify_file = ms.maps.ROOT/"key"/(name+".mid")
        raw = verify_file.read_bytes()
        compare.check(sha256(raw).hexdigest() == info["midi"], "MIDI changed")
        notes, controls = ms.parse(raw)
        perf = ms.Performance("key", name, "NO", split, notes, controls, {})
        compare.check(ms.partition([row["key"]]) == split and info["style"] == "NO" and len(notes) == 1 and
                      notes[0][2:] == (row["key"], row["velocity"]) and row["pedal"] == perf.pressed,
                      "Mismatched held strike")
        return verify_file.with_suffix(".wav"), perf, ms.parse(raw, timeline=True)
    return real_paths[row["group"], row["key"], row["velocity"]], None, None


def measure(row, split, paths, maps, renderers):
    path, perf, sequence = stimulus(row, split, paths, maps)
    compare.check(fs.sha(path) == row["source"], "Changed recording")
    key = row["key"]
    reference = values(*fs.read(path, seconds=9 if perf else 5), row["onset"], key)
    compare.check(reference["levels"]["main"] == row["real"], "Reference feature drift")
    signals = {}
    for name, batch in renderers.items():
        rate = batch.descriptor["rate"]
        if perf:
            digest, data = batch.performance(*sequence)
            data = data[:9*rate]
            command = perf.notes[0][0]
            detection = ms.analyze_samples(rate, data, perf)
            origin = command + round(detection["offset"]*1000, 5)/1000
        else:
            digest, data = batch.tone(key, row["velocity"])
            command = 0.
            origin = fs.align(rate, data)[1]
        signals[name] = dict(wav=digest, **values(rate, data, origin, key, command))
    return dict(source=row["source"], group=row["group"], key=key, velocity=row["velocity"],
                measured=reference, model=signals)


def report(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(row)
    results = {}
    for group, subset in groups.items():
        tables = results[group] = {}
        for method in METHODS:
            kept = [r for r in subset if method in r["measured"]["levels"] and
                    all(method in v["levels"] for v in r["model"].values())]

            def readout(tag):
                return [dict(key=r["key"], velocity=r["velocity"], real=r["measured"]["levels"][tag],
                        model={n: q["levels"][tag] for n, q in r["model"].items()}) for r in kept]

            pairs = readout(method)
            primary = readout("main")
            stats = {}
            for a, b in PAIRS:
                result = frame.stats(pairs, a, b, compare.field_compare.DRAW_COUNT if method == "main" else 0)
                if len(kept) != len(subset):
                    result["main_same_rows"] = frame.stats(primary, a, b, 0)
                stats[f"{a}-{b}"] = result
            tables[method] = dict(**frame.support(kept), selected=canonical(sorted(r["source"] for r in kept)),
                                  results=stats)
    return results


def run(folder, frozen, split):
    started, start = ledger.timestamp(), time.perf_counter()
    design = json.loads(frozen.read_bytes())
    compare.check(split in ("dev", "check") and design["experiment"] == "R33a" and
                  design["source"] == ledger.digest(frame.__file__) and design["plan"] == ledger.digest(frame.PLAN)
                  and design["original"] == ledger.digest(frame.ORIGINAL), "Unexpected cohort record")
    stage = design["stages"][split]
    # Derive eligibility again from the original report, never from the synthesized signals.
    compare.check(stage == frame.observations(split, json.loads(frame.ORIGINAL.read_bytes())), "Cohort changed")
    paths = {(i, k, v): p for i, k, v, p, _ in fs.entries(split)}
    maps_file = frame.r26.OUTPUT/f"maps{split}treble22/results.json"
    check_id = json.loads(frame.ORIGINAL.read_bytes())["inputs"][maps_file.relative_to(ledger.ROOT).as_posix()]
    compare.check(ledger.digest(maps_file) == check_id, "Missing original MIDI identities")
    maps = {r["real"]: r for r in json.loads(maps_file.read_bytes())["rows"] if r["style"] == "NO"}
    renderers, engines = {}, {}
    for name in TREATMENTS:
        renderers[name], engines[name] = renderer(folder/name, name)
        compare.check(engines[name]["render"] == engines["base"]["render"], "Changed parameters")
    rows = [measure(r, split, paths, maps, renderers) for r in stage["observations"] if r["mask"]["both"]]
    for name in engines:
        compare.check(ledger.digest(variant.verify(folder/name)) == engines[name]["binary"], "Changed engine")
    groups = report(rows)
    for group, original in stage["groups"].items():
        if original["counts"]["both"]["notes"]:
            compare.check(groups[group]["main"]["selected"] == original["selected"], "Excluded eligible notes")
    return dict(schema=1, experiment="R33b", basis=BASIS, split=split, started=started,
                elapsed=time.perf_counter()-start, machines=engines, host=ledger.environment(),
                cohort=ledger.digest(frozen), script=ledger.digest(__file__),
                metrics={Path(m.__file__).name: ledger.digest(m.__file__) for m in
                         (fs, ms, low_modes, compare.field_compare)}, groups=groups, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="task", required=True)
    setup = commands.add_parser("build")
    setup.add_argument("variants", type=Path)
    setup.add_argument("--names", nargs="+", choices=(*TREATMENTS, "rest"), default=(*TREATMENTS, "rest"))
    audit = commands.add_parser("port")
    audit.add_argument("out", type=Path)
    audit.add_argument("--root", type=Path, default=ledger.RUNS)
    trial = commands.add_parser("measure")
    trial.add_argument("variants", type=Path)
    trial.add_argument("cohort", type=Path)
    trial.add_argument("split", choices=("dev", "check"))
    trial.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.task == "build":
        for n in args.names:
            print(n, variant.build(args.variants/n, BASIS, edits(n)), flush=True)
    elif args.task == "port":
        result = port(args.root)
        ledger.write_new(args.out, result)
        print("Reports matched", len(result["records"]), "including", result["outputs"], "renders")
    else:
        result = run(args.variants, args.cohort, args.split)
        ledger.write_new(args.out, result)
        for g, group in result["groups"].items():
            print(g, group["main"]["results"]["base-even"]["decay"])
