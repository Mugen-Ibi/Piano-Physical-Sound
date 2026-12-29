"""Compare, exchange and audit the initial modal tables of key 53."""
from __future__ import annotations

import argparse
import numpy as np

from . import seeds as s
from .study import WIDTHS, N, c, check, first, pcm, row, signal

FIELDS = "c0 c1 c2 s0 s1 s2 hc hs commonLoss shape hProjection impulse felt contactBand basePickup baseHPickup baseSide bridgeRatio".split()
GROUPS = dict(rotation=FIELDS[:9], projection=FIELDS[9:13], output=FIELDS[13:])
require = c.require


def array(folder, width):
    lanes = 4 if width == "sse2" else 8
    z = np.fromfile(folder / (width + ".out"), dtype="<f4")
    require(np.isfinite(z).all(), "seed nonfinite")
    return z.reshape(-1, len(FIELDS), lanes)


def delta(x, y):
    return [(int(g), int(j), int(l)) for g, j, l in zip(*np.where(x.view("<u4") != y.view("<u4")))]


def name(i, lanes):
    g, j, l = i
    return FIELDS[j] + "-" + str(g * lanes + l + 1)


def verify_run(folder, mode):
    run = folder / mode
    require(s.evidence(folder, mode) == c.load(run / "done.json"), "seed run")
    data = np.fromfile(run / "observed.bin", dtype="<f4").reshape(2, N, 14)
    require(np.isfinite(data).all(), "trace")
    return data


def controls(root):
    seeds, traces = {}, {}
    for osname in c.PRIOR:
        folder = root / "seed" / osname
        s.check(folder)
        check(root, osname, "control")
        ref = np.memmap(root / osname / "control/observed.bin", mode="r", dtype="<f4",
                        shape=(2, N, 88, 14))[:, :, 32]
        traces[osname] = verify_run(folder, "base")
        require(traces[osname].tobytes() == ref.tobytes(), "seed changed observation")
        seeds[osname] = [array(folder / "base", w) for w in WIDTHS]
    return seeds, traces


def cases(seeds, individual):
    modes = ["self", "cross"]
    for x, y in zip(*seeds.values()):
        require(x.shape == y.shape, "layout")
        for i in delta(x, y):
            if individual:
                group = name(i, x.shape[-1])
            else:
                group, = [k for k, v in GROUPS.items() if FIELDS[i[1]] in v]
            if group not in modes:
                modes.append(group)
    return modes[2:] if individual else modes


def write_donors(root, seeds, modes, make):
    for osname, source in seeds.items():
        dest = seeds["linux" if osname == "win" else "win"]
        for mode in modes:
            folder = root / "seed" / osname / mode
            if make:
                folder.mkdir()
            for width, x, y in zip(WIDTHS, source, dest):
                z = x.copy()
                for i in delta(x, y):
                    if (mode == "cross" or FIELDS[i[1]] in GROUPS.get(mode, []) or
                            mode == name(i, x.shape[-1])):
                        z[i] = y[i]
                file = folder / (width + ".in")
                if make:
                    with file.open("xb") as f:
                        f.write(z.tobytes())
                require(file.read_bytes() == z.tobytes(), "seed donor")


def summarize(root, seeds, traces, modes):
    ref = c.prior("win")
    reference = {n: pcm(c.prior(n), ref) for n in c.PRIOR}
    result = dict(code=c.sha(__file__), base=c.sha(c.HERE / "study.py"), changes={}, evidence={}, runs={})
    for width, x, y in zip(WIDTHS, *seeds.values()):
        result["changes"][width] = {
            name(i, x.shape[-1]): [float(x[i]), float(y[i]), int(y.view("<u4")[i]) - int(x.view("<u4")[i])]
            for i in delta(x, y)}
    for osname in c.PRIOR:
        other = "linux" if osname == "win" else "win"
        folder = root / "seed" / osname
        result["evidence"][osname] = {mode: c.sha(folder / mode / "done.json") for mode in ["base"] + modes}
        run = result["runs"][osname] = {}
        for mode in modes:
            x = verify_run(folder, mode)
            if mode == "self":
                require(x.tobytes() == traces[osname].tobytes(), "self changed observation")
            observed = pcm((folder / mode / "abi.bin").read_bytes(), ref)
            run[mode] = {}
            for i, width in enumerate(WIDTHS):
                data = {}
                for target in (osname, other):
                    y = traces[target][i]
                    d = row(x[i], y, 53)
                    d["first_input_bits"] = first((x[i, :, :7].view("<u4") != y[:, :7].view("<u4")).any(axis=1))
                    d["pcm"] = signal(observed[i], reference[target][i])
                    data[target] = d
                run[mode][width] = data
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("mode", choices=("prepare", "report", "verify"))
    parser.add_argument("--individual", action="store_true")
    args = parser.parse_args()
    root = c.ledger.location(args.name, c.ROOT)
    seeds, traces = controls(root)
    modes = cases(seeds, args.individual)
    for x, y in zip(*seeds.values()):
        print("changed", [name(i, x.shape[-1]) for i in delta(x, y)])
    print("modes", " ".join(modes))
    write_donors(root, seeds, modes, args.mode == "prepare")
    if args.mode != "prepare":
        result = summarize(root, seeds, traces, modes)
        path = root / "seed" / ("individual.json" if args.individual else "summary.json")
        if args.mode == "report":
            c.write(path, result)
        require(result == c.load(path), "seed summary")
        print(c.sha(path))


if __name__ == "__main__":
    main()
