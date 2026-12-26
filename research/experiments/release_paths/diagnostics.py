"""Secondary consistency and mechanism checks, not used as selection gates."""

import numpy as np
from summary import med, rel
from study import axes
from models import work, json


def secondary(rows):
    out = {}
    for stem, predicate in [("landing", lambda a: a["key"] < 71), ("fall", lambda a: a["key"] >= 89)]:
        cases = [a for a in rows if predicate(a)]
        v = [abs(u[1]) for a in cases for u in a["paths"][stem]["at"].values() if u is not None]
        out[stem + "Null"] = [len(cases), len(v), max(v)]
        assert max(v) == 0
    for style in ("NO", "ST", "RE"):
        g = [a for a in rows if a["style"] == style and a["key"] >= 72]
        pairs = [
            (a, f)
            for a in g
            for f in g
            if a["dyn"] == "P" and f["dyn"] == "F" and a["key"] == f["key"] and a["ped"] == f["ped"]
        ]
        by = {}
        for name, grp in [
            ("high", g),
            ("below89", [a for a in g if a["key"] < 89]),
            ("above88", [a for a in g if a["key"] >= 89]),
        ]:
            v = np.array([[a["paths"][n]["at"]["peak"][0] for n in axes["origin"]] for a in grp])
            by[name] = dict(
                n=len(grp),
                winners=np.bincount(v.argmax(1), minlength=6).tolist(),
                landingHalf=int((v[:, 3] > 0.5).sum()),
                roomAboveHalf=sum(a["paths"]["room"]["at"]["peak"][0] > 0.5 for a in grp),
                rePeak=med([a["paths"]["landing"]["without"]["peak"] - a["full"]["peak"] for a in grp]),
                shiftReal=med([a["shiftReal"] for a in grp]),
                shiftModel=med([a["shift"] for a in grp]),
            )
        if pairs:
            by["pairDetails"] = []
            for a, b in pairs:

                def vec(z):
                    return [
                        rel(z["real"]),
                        rel(z["output"]),
                        rel(z["real"], "raw"),
                        rel(z["output"], "raw"),
                        rel(z["real"], "minus"),
                        rel(z["real"], "plus"),
                    ]

                ref, s, raw, sraw, minus, plus = np.subtract(vec(a), vec(b))
                by["pairDetails"].append(
                    [a["key"], a["ped"], *np.round([s - ref, sraw - raw, s - minus, s - plus], 3).tolist()]
                )
        out[style] = by
    out["limitAffected"] = [a["id"] for a in rows if a["limit"][0] > 0]
    out["limitMaxRel"] = max(abs(rel(a["full"]) - rel(a["output"])) for a in rows)
    return out


if __name__ == "__main__":
    rows = [json.loads(line) for line in (work / "rows.jsonl").read_text().splitlines()]
    assert len(rows) == 208
    (work / "diagnostics.json").write_text(json.dumps(secondary(rows), allow_nan=False))
