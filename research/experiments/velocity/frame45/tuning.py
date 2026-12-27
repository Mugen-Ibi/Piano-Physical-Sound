"""Post hoc check: restrict the stretched comb to independent R44c pitch agreement."""
import json
import math
import sys

from .measure import C, EXPECT, HERE, digest, folder, require, write
from .report import mark, scan


def run(dest):
    require(digest(C) == EXPECT, "R44c drift")
    raw = dest/"rows.json"
    require(digest(raw) == json.loads((dest/"inputs.json").read_bytes())["rows"], "identity")
    previous = {r["id"]: r for r in map(json.loads, C.read_bytes().splitlines())}
    rows = json.loads(raw.read_bytes())
    result = {}
    for source in ("maps", "b1"):
        items = [r for r in rows if r["source"] == source]
        tuning = {r["key"]: r["tuning"] for r in items if "tuning" in r}
        diff = {}
        for r in items:
            k = r["key"]
            mark(r, tuning[k])
            if "tuning" in r:
                ref = previous[r["id"]]["real"]["pitch"]
                predicted = 1200*math.log2(tuning[k]["f1"]/440) - (k-69)*100
                diff[k] = (ref, predicted)
        out = result[source] = dict(pitch=diff)
        for lim in (10, 20, 50):
            keys = {k for k, (ref, pred) in diff.items() if ref is not None and abs(ref-pred) <= lim}
            keep = [r for r in items if r["key"] in keys]
            entry = out[str(lim)] = dict(n=len(keys), low=len([k for k in keys if k <= 44]))
            for mode in ("phase", "fit12", "strict"):
                entry[mode] = scan(keep, mode, 2 if source == "maps" else 5, True)
    result.update(script=digest(__file__), plan=digest(HERE/"tuning.md"), report=digest(HERE/"report.py"),
                  rows=digest(raw), base=digest(C))
    write(dest/"tuning.json", result)
    for source in ("maps", "b1"):
        for limit in ("10", "20", "50"):
            t = result[source][limit]
            print(source, limit, t["n"], t["low"], *(t[m]["maximum"] for m in ("phase", "fit12", "strict")),
                  t["strict"]["shifts"])


if __name__ == "__main__":
    run(folder(sys.argv[1]))
