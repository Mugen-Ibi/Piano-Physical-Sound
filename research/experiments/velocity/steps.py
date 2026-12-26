"""Secondary checks for non-monotonic or unusual velocity layers."""

import json
from summary import work, modes, med, point
import numpy as np


def checks(rows):
    out = {}
    for dataset in ("maps", "b1"):
        cases = [a for a in rows if a["set"] == dataset]
        x = out[dataset] = {}
        for lo, hi in [(21, 44), (45, 75), (76, 108)]:
            g = [a for a in cases if lo <= a["key"] <= hi]
            table = x[str(lo)] = {}
            for q in range(12, 112, 11) if dataset == "b1" else "PMF":
                y = [a for a in g if a.get("dyn", a["v"]) == q]
                table[str(q)] = dict(
                    velocity=[min(a["v"] for a in y), med([a["v"] for a in y]), max(a["v"] for a in y)],
                    medians=med(
                        [
                            [[a[k][f] for f in ("level", "bright", "crest", "attack")] for k in ("real", "B")]
                            for a in y
                        ]
                    ),
                    lag=med([a["A"]["own"] - a["G"]["own"] for a in y]),
                    abserr=med([[abs(a[k]["bright"] - a["real"]["bright"]) for k in modes] for a in y]),
                )
            if dataset == "b1":
                lookup = {(a["key"], a["v"]): a for a in g}
                for v in range(23, 112, 11):

                    def d(k):
                        return np.array(
                            [
                                np.subtract(point(lookup[i, v], k), point(lookup[i, v - 11], k))
                                for i in range(lo, hi + 1)
                            ]
                        )

                    table[str(v)]["increment"] = [med(d(k)[:, :2]) for k in ("real", "B")]
                    table[str(v)]["negative"] = [int((d(k)[:, 0] < 0).sum()) for k in ("real", "B")]
    return out


if __name__ == "__main__":
    rows = [json.loads(x) for x in (work / "rows.jsonl").read_text().splitlines()]
    assert len(rows) == 970
    (work / "steps.json").write_text(json.dumps(checks(rows), allow_nan=False, separators=(",", ":")))
