"""Reduce R40b narrow tables at the printed precision of the original CSV."""

import csv
import math
from statistics import median


def read(path):
    rows = {}
    with path.open(encoding="ascii", newline="") as inp:
        for row in csv.DictReader(inp):
            key = tuple(int(row[s]) for s in ["mode", "cc", "bri", "dyn", "k", "v"])
            values = {s: float(row[s]) for s in ["speed", "K", "tint", "attack", "body"]}
            if key in rows or not all(map(math.isfinite, values.values())):
                raise ValueError((path, key))
            rows[key] = values
    sizes = {"spans": 2112, "keys": 3780, "group": 1890, "extra": 2124}
    if len(rows) != sizes[path.stem]:
        raise ValueError((path, len(rows)))
    return rows


def digest(rows):
    result = []
    for group in sorted({key[:4] for key in rows}):
        m, c, b, d = group
        pairs = [(x, rows[x], rows[x[:-1] + (x[-1] - 1,)]) for x in rows if x[:4] == group and x[-1] > 1]
        body = [a["body"] - p["body"] for _, a, p in pairs]
        attack = [a["attack"] - p["attack"] for _, a, p in pairs]
        slopes = [math.log(a["K"] / p["K"]) / math.log(a["speed"] / p["speed"]) for _, a, p in pairs]
        launch = [20 * math.log10(a["speed"] / p["speed"]) for _, a, p in pairs]
        result.append(
            {
                "mode": m,
                "cc": c,
                "bri": b,
                "width": d,
                "n": len(pairs),
                "negative": sum(y < 0 for y in body),
                "min_step": min(body),
                "key_v": list(pairs[body.index(min(body))][0][-2:]),
                "min_attack": min(attack),
                "min_logK_logspeed": min(slopes),
                "min_launch_step_db": min(launch),
            }
        )
    return result


def spans(rows, mode):
    result = []
    for cc in [0, 127]:
        for lo, hi in [(21, 44), (45, 75), (76, 108)]:
            for v1, v2 in [(1, 127), (12, 111), (12, 23), (12, 56), (56, 111)]:

                def span(m, k, w, cc=cc, v1=v1, v2=v2):
                    return rows[m, cc, 100, 100, k, v2][w] - rows[m, cc, 100, 100, k, v1][w]

                rec = {"cc": cc, "lo": lo, "hi": hi, "v1": v1, "v2": v2}
                for w in ["attack", "body"]:
                    rec[w] = median(span(mode, k, w) - span(0, k, w) for k in range(lo, hi + 1))
                result.append(rec)
    return result
