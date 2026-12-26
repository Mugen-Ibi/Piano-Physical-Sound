"""python -B path/to/compact.py RUN_DIR OUTPUT.json"""

from pathlib import Path
import json, sys
import numpy as np

directory = Path(sys.argv[1])
d = json.loads((directory / "summary.json").read_bytes())
result = {
    "revision": d["source"]["end"]["commit"],
    "manifest": d["source"],
    "summary_sha256": d["summary_sha256"],
    "restrike": d["restrike"],
    "rates": {},
}
for name in ("end", "mid"):
    data = np.genfromtxt(directory / name / "records.csv", delimiter=",", names=True)
    for rate, t in d["rates"].items():
        a = t[name]
        x = data[(data["rate"] == int(rate)) & (data["repeat"] == 0)]
        assert a["balanceError"] < 1e-10 and len(x) == 3168
        assert a["bad"] == int(sum(x["ratio"] > 1.00001))
        i = (x["key"] == 108) & (x["vel"] == 127) & (x["soft"] == 0) & (x["bright"] == 1.5)
        r = result["rates"].setdefault(rate, {})
        r[name] = {
            k: a[k]
            for k in [
                "bad",
                "n",
                "negativeWork",
                "res20",
                "stepPositive",
                "aboveInitial",
                "halfError",
                "balanceError",
                "inversions",
            ]
        }
        r[name]["max"] = {
            k: float(x[k].max())
            for k in ("step", "drift", "ratio", "res", "dx", "momentum", "peak", "bounce", "hammer")
        }
        r[name]["minWork"] = float(x["work"].min())
        r[name]["gammaAbsError"] = float(max(abs(x["gamma"] - (1 if name == "end" else 0.5))))
        r[name]["superelastic"] = int(sum(x["bounce"] > 1))
        r[name]["fail72up"] = int(sum((x["key"] >= 72) & (x["ratio"] > 1.00001)))
        r[name]["key108v127soft0bright1.5"] = {k: float(x[i][0][k]) for k in x.dtype.names}
        r["CsOverCh_min_med_p95_max"] = t["CsOverCh"]
        r["midVsEnd_min_med_p95_max"] = t["midVsEnd"]
        if "errorVsOwn192k" in t:
            r["vs192k_end_p95_mid_p95_midWorseCount"] = {
                k: [v["end"][2], v["mid"][2], v["worse"]] for k, v in t["errorVsOwn192k"].items()
            }
with Path(sys.argv[2]).open("x", encoding="utf8") as f:
    json.dump(result, f, ensure_ascii=False, indent=1, allow_nan=False)
