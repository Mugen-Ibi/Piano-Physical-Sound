"""Original R40a per-instrument analysis, including the post hoc spectral floor."""

import numpy as np

from .lines import db


def med(z):
    return np.round(np.median(z, axis=0), 4).tolist()


def describe(g, band, detail):
    def x(key):
        return np.array([[a[k][band][key] for k in ("real", "B", "A", "G")] for a in g])

    def metric(k, j=None):
        y = x(k)
        if j is not None:
            y = y[:, :, j]
        ok = (y[:, :2] > 0).all(1)
        d = db(y[ok, 1]) - db(y[ok, 0])
        return [int(ok.sum()), med(d) if len(d) else None, int((d < 0).sum())]

    total = x("total")[:, :, 0]
    pers = x("persistent")
    blind = x("blind")
    selected = x("selected")[:, :, 0]
    count = x("counts")
    z = {
        "n": len(g),
        "level": med(db(total)),
        "gap": metric("total", 0),
        "share": med(pers / total),
        "persistent": metric("persistent"),
        "blind": metric("blind"),
        "remaining": metric("residual", 0),
        "fraction": med(selected / total),
        "occupancy": (pers > 0).sum(0).tolist(),
        "brightLine": med(x("harmonic") / total),
        "partial": metric("partial"),
    }
    if detail:
        z.update(
            window=med(db(x("total"))),
            attack=med(db(x("early"))),
            stable=metric("phase"),
            adaptivePhase=metric("blindPhase"),
            harmonic=metric("harmonic"),
            excess=metric("allExcess", 0),
            floor=med(db(x("diffuse"))),
            candidates=count.sum(0).astype(int).tolist(),
            ownShare=med(blind / total),
            newGap=[metric("selected", j) for j in range(3)],
            decay=med(db(x("total")[:, :, 2]) - db(total)),
            blindDecay=metric("total", 2),
            detected=med(db(x("selected"))),
            lineShare=med(x("selected") / x("total")),
            mech=med(total[:, 2:] / total[:, 1, None]),
        )
        # Condition on a real excess and compare matched and unmatched contributions.
        over = total[:, 0] > total[:, 1]
        z["excessCases"] = [
            int(over.sum()),
            int(((selected[:, 0] - selected[:, 1] > (total[:, 0] - total[:, 1]) / 2) & over).sum()),
        ]
        i = int((db(total[:, 1]) - db(total[:, 0])).argmin())
        j = int((db(total[:, 1]) - db(total[:, 0])).argmax())
        z["extreme"] = [
            [g[a]["key"], med([db(total[a, :2])]), med([pers[a, :2] / total[a, :2]])] for a in [i, j]
        ]
        if "bg" in g[0]["real"]:
            z["snrH"] = med([db(a["real"]["H"]["total"][0] / max(1e-18, a["real"]["bg"])) for a in g])
    return z


def summary(rows, identity):
    result = {"identity": identity}
    for name, levels in [("maps", ["P", "M", "F"]), ("b1", range(12, 112, 11))]:
        cases = [a for a in rows if a["set"] == name]
        assert len({a["id"] for a in cases}) == len(cases) == (90 if name == "maps" else 880)
        box = result[name] = {}
        for d in levels:
            group = [a for a in cases if a.get("dyn", a["v"]) == d]
            info = box[str(d)] = {}
            for label, start, end in [("bass", 21, 44), ("mid", 45, 75), ("high", 76, 108)]:
                g = [a for a in group if start <= a["key"] <= end]
                entry = info[label] = {}
                for band in ("H", "U"):
                    entry[band] = describe(g, band, d in ("P", 12, "M", 56))
                if d in (12, "P"):
                    entry["inject"] = {
                        k: np.sum([a[k]["inject"] for a in g], axis=0).tolist() for k in ["real", "B"]
                    }
                    if name == "maps":
                        same = [a for a in g if a["same"]]
                        if same:
                            entry["same"] = describe(same, "H", False)
    return result


def floor(rows, old):
    """Use R37d reference RMS levels, pairing dynamics within each key."""
    assert len(rows) == len(old) == 970
    result = {}
    for name, levels in [("maps", ["P", "M", "F"]), ("b1", range(12, 112, 11))]:
        pairs = []
        for d in levels:
            cases = sorted(
                [a for a in rows if a["set"] == name and a.get("dyn", a["v"]) == d and 45 <= a["key"] <= 75],
                key=lambda a: a["key"],
            )

            def fields(a):
                level = old[a["id"]]["real"]["level"]
                z = a["real"]["H"]
                return [
                    level,
                    *list(db(z["diffuse"]) + level),
                    db(z["total"][0]) + level,
                    db(z["total"][2]) + level,
                ]

            pairs.append(np.array([fields(a) for a in cases]))

        def stats(x):
            return np.round(np.percentile(x, [25, 50, 75], axis=0), 3).tolist()

        result[name] = {
            "values": {str(d): stats(a) for d, a in zip(levels, pairs)},
            "strongWeak": stats(pairs[-1] - pairs[0]),
            "mediumWeak": stats(pairs[len(pairs) // 2 if name == "maps" else 4] - pairs[0]),
        }
    return result
