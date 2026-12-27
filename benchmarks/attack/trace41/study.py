"""R41k. Check raw measurements, derive donors, compare force and PCM."""
from __future__ import annotations

import argparse
import struct

import numpy as np

from . import collect as c

N = c.STEPS
END = 127 * 257
FIELDS = "free compression compliance dt stiffness power hysteresis F xh vh tone side drive".split()
WIDTHS = ["sse2", "avx2"]
LEVELS = (0, .001, .1, 1, 10)
require = c.require


def check(root, osname, mode):
    """Use the actual ELF file on Windows where WSL symlinks may not work."""
    folder = root / osname
    run = folder / mode
    s, b, d = [c.load(f) for f in (folder / "start.json", folder / "compiled.json", run / "done.json")]
    require(s["inputs"] == c.sources() and s["origin"]["commit"] == c.REV and
            s["engine"] == c.variant.files(folder / "source/engine") and
            s["patch"] == c.sha(folder / "model.patch") and b["start"] == c.sha(folder / "start.json") and
            d["compiled"] == c.sha(folder / "compiled.json"), "invalid build metadata")
    for which, sub in (("host", "host"), ("lib", "build")):
        stamp = b[which]
        file = folder / sub / stamp["binary_subdirectory"] / stamp["file"]
        require(stamp["sha256"] == c.sha(file), "wrong binary")
    names = {"abi.bin", "stderr.log", "observed.bin" if mode == "control" else "donor.bin"}
    require(d["files"] == {n: c.sha(run / n) for n in names}, "run changed")
    baseline = c.prior(osname)
    require((folder / "baseline.bin").read_bytes() == baseline, "prior")
    raw = (run / "abi.bin").read_bytes()
    if mode != "cross":
        require(raw == baseline, "observation or self-copy differs from R41d")
    if mode == "control":
        require((run / "observed.bin").stat().st_size == 2 * N * 88 * 56 and
                not (run / "stderr.log").stat().st_size, "observer")
    return raw


def read(root):
    traces = {}
    for osname in c.PRIOR:
        check(root, osname, "control")
        path = root / osname / "control/observed.bin"
        data = np.memmap(path, dtype="<f4", mode="r", shape=(2, N, 88, 14))
        live = data[..., 3] > 0
        require(np.isfinite(data).all() and np.all((data[..., 7] >= 0) & (data[..., 7] <= 950)) and
                (data[:, :END:257, :, 3] == np.float32(1 / 48000)).all() and
                (data[:, :END, :, 13].view("<u4") == 1).all() and
                (data[..., 3][live] == np.float32(1 / 48000)).all() and
                (data[..., :10][~live] == 0).all(), "bad contact record")
        traces[osname] = data
    return traces


def ranking(x, y):
    return np.sum((x[..., 7].astype(float) - y[..., 7]) ** 2, axis=0)


def donors(root, traces, make):
    keys = [int(ranking(x, y).argmax()) for x, y in zip(*traces.values())]
    for osname in c.PRIOR:
        for other, data in traces.items():
            blob = b"".join(struct.pack("<I", k + 21) + a[:, k, 7].tobytes() for a, k in zip(data, keys))
            folder = root / osname / ("self" if osname == other else "cross")
            if make:
                folder.mkdir()
                with (folder / "donor.bin").open("xb") as f:
                    f.write(blob)
            require((folder / "donor.bin").read_bytes() == blob, "donor mismatch")
    return [k + 21 for k in keys]


def first(mask):
    return int(mask.argmax()) if mask.any() else None


def position(i):
    if i is None:
        return None
    return [i, 1 + i // 257, i % 257] if i < END else [i, None, i - END]


def measure(x, y, both=None):
    d = np.abs(x.astype(float) - y)
    if both is not None:
        d[~both] = 0.
    return dict(first=first(d > 0), maximum=float(d.max()), at=int(d.argmax()) if d.any() else None,
                squared=float(d @ d))


def row(x, y, key):
    a, b = x[:, 3] > 0, y[:, 3] > 0
    d = np.abs(x[:, 7].astype(float) - y[:, 7])
    positive = (x[:, 7] > 0) != (y[:, 7] > 0)
    same = (x[:, :7].view("<u4") == y[:, :7].view("<u4")).all(axis=1)
    return dict(midi=key, first_over_N={str(z): first(d > z) for z in LEVELS},
                active_first=first(a != b), active_different=int((a != b).sum()),
                same_input_diff_force=measure(x[:, 7], y[:, 7], a & b & same),
                positive_first=first(positive), positive_different=int(positive.sum()),
                fields={k: measure(x[:, j], y[:, j], a & b if j < 10 and j != 7 else None)
                        for j, k in enumerate(FIELDS)})


def detail(x, y, offset, count):
    sl = slice(offset, offset + count)
    d = np.abs(x[sl, 7].astype(float) - y[sl, 7])
    i = offset + int(d.argmax())
    return dict(start=offset, n=count, xh=[float(x[offset, 8]), float(y[offset, 8])],
                max_N=float(d.max()), peak=i, squared=float(d @ d),
                positive=[int((z[sl, 7] > 0).sum()) for z in (x, y)],
                peak_input=[z[i, :10].tolist() for z in (x, y)])


def summary(x, y):
    rows = [row(x[:, k], y[:, k], 21 + k) for k in range(88)]
    score = ranking(x, y)
    require(np.allclose([r["fields"]["F"]["squared"] for r in rows], score, rtol=1.e-11, atol=0), "rank")
    k = int(score.argmax())
    stages = [detail(x[:, k], y[:, k], offset, 257) for offset in range(0, END, 257)]
    stages.append(detail(x[:, k], y[:, k], END, N - END))
    share = {}
    for field in ("F", "tone", "side", "drive"):
        values = [r["fields"][field]["squared"] for r in rows]
        share[field] = dict(total=sum(values), fraction=values[k] / sum(values) if sum(values) else None,
                            top5=[int(i) + 21 for i in np.argsort(values)[::-1][:5]])
    firsts = {}
    for level in LEVELS:
        v = [r["first_over_N"][str(level)] for r in rows]
        hit = [(i, j + 21) for j, i in enumerate(v) if i is not None]
        firsts[str(level)] = dict(keys=len(hit), first=list(min(hit)) if hit else None)
    return dict(leader=k + 21, first_over_N=firsts, share=share, rows=rows, stages=stages)


def signal(x, y):
    d = x - y
    squared = float(np.sum(d ** 2))
    power = float(np.sum(x ** 2 + y ** 2) / 2)
    return dict(squared=squared, reference=power, db=float(10 * np.log10(squared / power)) if squared else None,
                maximum=float(np.abs(d).max()), frame=int(np.abs(d).argmax()) // 2,
                first=first(np.any(d != 0, axis=1)))


def pcm(raw, baseline):
    require([s for _, s, _ in c.parts(raw)] == [s for _, s, _ in c.parts(baseline)], "ABI inputs/state differ")
    data = [np.frombuffer(b"".join(p for w, _, p in c.parts(raw) if w == width), "<f4").astype(float).reshape(-1, 2)
            for width in (1, 2)]
    require(np.isfinite(data).all() and all(len(x) == END + 144000 for x in data), "PCM")
    return data


def analyze(root, traces, keys):
    result = dict(code=c.sha(__file__), sources=c.sources(), runs={}, trace={}, pcm={})
    reference = c.prior("win")
    originals, cross = {}, {}
    for osname in c.PRIOR:
        originals[osname] = pcm(c.prior(osname), reference)
        result["runs"][osname] = {}
        for mode in ("control", "self", "cross"):
            if mode != "control":
                raw = check(root, osname, mode)
                if mode == "cross":
                    cross[osname] = pcm(raw, reference)
            folder = root / osname / mode
            skips = [list(map(int, line.split())) for line in (folder / "stderr.log").read_text().splitlines()]
            if mode != "control":
                require([i for i, _ in skips] == keys and (mode != "self" or not any(j for _, j in skips)), "skips")
            result["runs"][osname][mode] = dict(digest=c.sha(folder / "done.json"), skips=skips)
    for i, width in enumerate(WIDTHS):
        result["trace"][width] = summary(traces["win"][i], traces["linux"][i])
        pairs = dict(base=(originals["win"][i], originals["linux"][i]),
                     win_with_linux=(cross["win"][i], originals["linux"][i]),
                     linux_with_win=(cross["linux"][i], originals["win"][i]))
        result["pcm"][width] = {name: dict(all=signal(x, y), attacks=signal(x[:END], y[:END]),
                                                tail=signal(x[END:], y[END:])) for name, (x, y) in pairs.items()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("mode", choices=["prepare", "report", "verify"])
    args = parser.parse_args()
    root = c.ledger.location(args.name, c.ROOT)
    traces = read(root)
    keys = donors(root, traces, args.mode == "prepare")
    print("MIDI", keys)
    if args.mode != "prepare":
        result = analyze(root, traces, keys)
        path = root / "summary-v2.json"
        if args.mode == "report":
            c.write(path, result)
        require(c.load(path) == result, "summary")
        print(c.sha(path))


if __name__ == "__main__":
    main()
