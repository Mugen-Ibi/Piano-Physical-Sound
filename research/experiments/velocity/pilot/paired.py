"""Check the matched controls before conditioning on the sign of mode 1."""

from statistics import median


def paired(rows):
    def delta(m, d, k, v):
        return rows[m, 127, 100, d, k, v]["body"] - rows[m, 127, 100, d, k, v - 1]["body"]

    bad = []
    for m, c, b, d, k, v in rows:
        if m != 1:
            continue
        r = [rows[i, c, b, d, k, v] for i in range(6)]
        if not (
            r[1]["speed"] == r[2]["speed"]
            and r[1]["K"] == r[3]["K"] == r[0]["K"]
            and r[3]["speed"] == r[4]["speed"]
            and r[2]["K"] == r[4]["K"]
            and len({a["tint"] for a in r}) == 1
        ):
            raise ValueError(("unmatched control", d, k, v))
        if v > 1 and delta(m, d, k, v) < 0:
            bad.append((d, k, v))
    if len(bad) != 46:
        raise ValueError(("mode 1 inversions", len(bad)))
    result = []
    for m in range(6):
        diffs = [delta(m, *x) for x in bad]
        below = sum(delta(m, *x) <= (0.05 if x[0] == 100 else 0.01) for x in bad)
        result.append(
            {
                "mode": m,
                "n": len(bad),
                "lo": min(diffs),
                "med": median(diffs),
                "hi": max(diffs),
                "below_floor": below,
            }
        )
    return result
