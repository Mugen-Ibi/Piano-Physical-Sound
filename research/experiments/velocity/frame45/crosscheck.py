"""Check strong-strike broad profiles using SciPy, scalar harmonic masks and statistics."""
from math import ceil, log10, sqrt
from statistics import median
import json
import sys

from .measure import digest, folder, obs, require, write
from .verify import read, transform


def zones(r, path):
    fs, raw = read(path)
    x = raw[:3*fs].T.astype(float)
    if raw.dtype.kind == "i":
        x /= 2**(8*raw.dtype.itemsize-1)
    start = round(r["t"]*fs)
    floor = start + round(2.1*fs) if r["source"] == "b1" else round(.11*fs)
    windows = (start+round(.02*fs), start+round(.22*fs), floor)
    p = [transform(x[:, i:i+round(.18*fs)], fs)[1] for i in windows]
    t = r["tuning"]
    b, f = t["B"], t["f1"]
    exclude = {2882, 3362} if r["source"] == "b1" else set()
    for n in range(1, int(4300/f)+2):
        exclude.add(n*f*sqrt((1+b*n*n)/(1+b)))
    invalid = {k for h in exclude for k in range(ceil(h-12), int(h+12)+1)}
    data = []
    for j in range(-1, 13):
        bins = range(ceil(2000*2**(j/12)), ceil(2000*2**((j+1)/12)))
        use = [k for k in bins if k not in invalid]
        data.append([10*log10(sum(a[k] for k in use)/len(use)) for a in p] if len(use)*3 >= len(bins) else None)
    return data


def run(dest):
    rows = json.loads((dest/"rows.json").read_bytes())
    broad = json.loads((dest/"broad.json").read_bytes())
    require(broad["rows"] == digest(dest/"rows.json"), "drift")
    paths = {item["id"]: path for item, path, _, _ in obs.items()}
    checked, errors = 0, []
    for dyn in (111, "F"):
        for name, first, last in (("low", 21, 44), ("mid", 45, 75)):
            group = [r for r in rows if r["source"] != "control" and r["dyn"] == dyn and first <= r["key"] <= last]
            values = [zones(r, paths[r["id"]]) for r in group]
            checked += len(group)
            for window in range(2):
                expected = broad[str(dyn)]["away_clear"][window]["bands"][name]
                for j in range(12):
                    actual = []
                    for series in values:
                        adjacent = series[j:j+3]
                        if any(item is None or item[window]-item[2] < 10 for item in adjacent):
                            continue
                        a, b, c = [item[window] for item in adjacent]
                        actual.append(b - (a+c)*.5)
                    require(len(actual) == expected["n"][j], "coverage")
                    if len(actual) >= 6:
                        errors.append(abs(median(actual)-expected["db"][j]))
                    else:
                        require(expected["db"][j] is None, "missing band")
    require(max(errors) < 1e-7, "profile differences")
    result = dict(k=checked, bands=len(errors), max_db=max(errors),
                  broad=digest(dest/"broad.json"), script=digest(__file__))
    write(dest/"crosscheck.json", result)
    print(result)


if __name__ == "__main__":
    run(folder(sys.argv[1]))
