"""R38f grid, loads, energy accounting and matched D/H comparisons."""

import math
from itertools import product

from check import digest, e, json, np, read

report = json.loads((e / "repeat.json").read_bytes())
notes = (21, 33, 45, 50, 60, 69, 72, 76, 84, 96, 108)
pairs = ((127, 0, 1, 0), (127, 0, 1, 1), (127, 0, 8, 0.5), (127, 0, 127, 1), (127, 1, 1, 0), (1, 1, 127, 0))
grid = [
    (k, *pair, ms, rail) for k, ms, rail, pair in product(notes, (50, 73, 137, 311, 2, 13), (100, 45, 0), pairs)
]
for law in "13":
    for prefix in "DFMH":
        name = prefix + law
        path = e / "repeat" / name
        for suffix in (".csv", ".f64"):
            assert digest(path / ("sse2" + suffix)) == digest(path / ("avx2" + suffix))
        r = read(path / "sse2.csv")
        assert len(r) == len(grid) == 1188
        assert np.array_equal(
            np.array([r[k] for k in ["key", "v1", "s1", "vel", "soft", "ms", "rail"]]).T, grid
        )
        f = np.fromfile(path / "sse2.f64", "<f8").reshape(1188, 4410)
        assert np.isfinite(f).all() and f.min() >= 0 and f.max() < 950
        assert (f.max(axis=1) == r["force"]).all() and (r["frames"] == 4410).all()
        pos = f > 0
        assert pos.any(axis=1).all()
        assert (pos.argmax(axis=1) == r["first"]).all() and (
            4409 - pos[:, ::-1].argmax(axis=1) == r["last"]
        ).all()
        assert (r["contacts"] == pos[:, 0] + ((~pos[:, :-1]) & pos[:, 1:]).sum(axis=1)).all()
        assert (r["last"] < r["active"]).all() and (r["active"] <= r["horizon"]).all()
        assert np.array_equal(r["horizon"], np.where(r["silent"], 1102, 2205))
        assert (r["dt"] == float(np.float32(1 / 44100))).all()
        assert (r["switch_in"] == 0).all() and (r["initGap"] == 0).all()
        H = 0.5 * r["mass"] * r["speed"] ** 2
        assert max(abs(H / r["H"] - 1)) < 1e-14 and max(abs((H + r["S"]) / r["initial"] - 1)) < 1e-14
        J = np.array(list(map(math.fsum, f))) * r["dt"]
        bounce = J / (r["mass"] * r["speed"]) - 1
        work = (1 - bounce**2) * H / r["initial"]
        assert max(abs(J - r["impulse"])) < 1e-11 and max(abs(bounce - r["bounce"])) < 1e-10
        assert max(abs(work - r["wire_work"] - r["felt_work"])) < 1e-10
        assert np.all(r["handoff"] == (r["active"] if prefix in "MH" else -1))
        fail = np.zeros(len(r), bool)
        for key, lim in report["limits"].items():
            if key in ("absent", "entry", "initial_gap"):
                continue
            assert np.isfinite(r[key]).all()
            fail |= r[key] > lim
        for label, mask in [("ordinary", r["ms"] >= 50), ("stress", r["ms"] < 50)]:
            for width in ("avx2", "sse2"):
                assert sum(fail & mask) == report["methods"][name]["widths"][width][label]["failed"]
            print(
                name,
                label,
                "fail",
                sum(fail & mask),
                "horizon hits",
                sum(mask & (r["active"] == r["horizon"])),
                "last sample loaded",
                sum(mask & (r["active"] == r["last"] + 1)),
                "bounce >1",
                sum(mask & (bounce > 1)),
                "max",
                max(bounce[mask]),
                "actual max",
                max(r["actual"][mask]),
                "discarded prior U+H max",
                max((r["oldU"] + r["oldH"])[mask]),
            )
        if prefix == "D":
            ref, loads = r, f
        if prefix == "H":
            tracked = ref["tracking"] > 0
            assert np.array_equal(tracked, r["tracking"] > 0)
            equal = (f == loads).all(axis=1)
            assert equal[tracked].all() and np.array_equal(ref["S"][tracked], r["S"][tracked])
            print(
                name,
                "D/H tracked",
                sum(tracked),
                "untracked unequal loads",
                sum(~tracked & ~equal),
                "unequal S",
                sum(ref["S"] != r["S"]),
                "positive handoff/H >1e-8",
                sum(r["switch_energy"] * r["initial"] / H > 1e-8),
            )
        if prefix == "D":
            print(name, "peak residual potential / E0", max(r["potential"]))
            for j in np.flatnonzero(r["active"] == r["horizon"]):
                print(
                    "horizon",
                    grid[j],
                    "last",
                    int(r["last"][j]),
                    "end",
                    r["end"][j],
                    "gap",
                    r["gap"][j],
                    "bounce",
                    bounce[j],
                )
