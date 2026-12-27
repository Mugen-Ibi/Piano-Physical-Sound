"""Independent R45d audit. Standard library only. Reads saved development metrics."""

import hashlib
import json
import math
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[4] / "artifacts/rd07"
SOURCE = ROOT / "loss45/d2"
OUT = ROOT / "lossaudit45/audit.json"
PIN = "2e902c8c49676911ca0f7b8c7e56a326c3604d28e8f122eb60d4315e47fb13f0"
MODELS = ("control", "mute", "continue", "plate", "equal")
BANDS = {"all": (21, 108), "bass": (21, 44), "mid": (45, 75), "high": (76, 108)}
FIELDS = ("body", "bright", "attack", "h2", "high")


def load():
    raw = (SOURCE / "audio/rows.jsonl").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == PIN
    rows = [json.loads(line) for line in raw.splitlines()]
    assert len(rows) == len({r["id"] for r in rows}) == 970
    for r in rows:
        for model in MODELS:
            common, own = (r[model][c] for c in ("common", "own"))
            assert common["time"] == r["control"]["own"]["time"]
            assert common["time"] != own["time"] or common == own
    return rows


def match(rows, source):
    data = [r for r in rows if r["set"] == source]
    levels = (12, 111) if source == "b1" else ("P", "F")
    index = {(r["key"], r.get("ped"), r.get("dyn", r["v"])): r for r in data}
    assert len(index) == len(data) == (880 if source == "b1" else 90)
    pairs = []
    for key in sorted({(k, p) for k, p, _ in index}):
        if all((*key, level) in index for level in levels):
            pairs.append(tuple(index[*key, level] for level in levels))
    assert len(pairs) == len({w["key"] for w, _ in pairs}) == (88 if source == "b1" else 20)
    return pairs


def compare(base, test):
    changes = [b - a for a, b in zip(base, test, strict=True)]
    return dict(n=len(changes), control=median(base), candidate=median(test),
                delta=median(test) - median(base), paired=median(changes),
                better=sum(x < 0 for x in changes), worse=sum(x > 0 for x in changes))


def spans(pairs, clock, model, band):
    def error(pair, name, field):
        w, s = pair
        recorded = s["real"][field] - w["real"][field]
        computed = s[name][clock][field] - w[name][clock][field]
        return abs(computed - recorded)

    out = {}
    for field in FIELDS:
        x, y = ([error(pair, name, field) for pair in pairs] for name in ("control", model))
        limit = 0.1 if band == "all" and field in ("body", "bright") else 0.5
        item = compare(x, y)
        # Descriptive sensitivity only. Never substitute for the planned warning.
        loo = [median(y[:i] + y[i+1:]) - median(x[:i] + x[i+1:]) for i in range(len(x))]
        item.update(limit=limit, warning=item["delta"] > limit, loo_range=[min(loo), max(loo)],
                    loo_warnings=sum(d > limit for d in loo))
        out[field] = item
    return out


def response(low, clock, model):
    def metrics(name):
        data = [w[name][clock] for w, _ in low]
        return sum(sum(d["targets"]) for d in data), median(d["concentration"] for d in data)

    hits, concentration = metrics(model)
    baseline, before = metrics("control")
    assert baseline == 70
    return dict(detected=hits, concentration_change=concentration - before,
                response=2 * hits <= baseline and concentration - before <= -3)


def shares(z):
    # frame45.detect uses disjoint +/- 5 Hz bins and the same 20..15999 Hz denominator.
    h, c = z["h2"], z["concentration"]
    return dict(h2=h, concentration=c, target=h + c,
                remainder=h + 10 * math.log10(1 - 10 ** (c / 10)))


def support(data, model, clock):
    clean = [r for r in data if r["real"]["margin"] >= 10]
    result = dict(total=len(data), supported=len(clean))
    if not clean:
        return result
    reference = [shares(r["real"]) for r in clean]
    for field in reference[0]:
        def residual(name, k=field):
            return [shares(r[name][clock])[k] - ref[k] for r, ref in zip(clean, reference)]

        x, y = residual("control"), residual(model)
        result[field] = compare(list(map(abs, x)), list(map(abs, y)))
        result[field].update(signed_control=median(x), signed_candidate=median(y))
        if field in ("remainder", "target"):
            # Entire recorded background band bounds either subset from above.
            margins = [r["real"]["margin"] + ref[field] - ref["h2"]
                       for r, ref in zip(clean, reference)]
            result[field].update(min_margin_bound=min(margins),
                                 guaranteed_10=sum(m >= 10 for m in margins))
    return result


def analyze(rows, cohorts, model):
    shifts = [(r[model]["own"]["time"] - r[model]["common"]["time"]) * 1000 for r in rows]
    result = dict(shifts=sum(v != 0 for v in shifts), shift_ms=[min(shifts), max(shifts)],
                  peak_gt_one=sum(r[model]["peak"] > 1 for r in rows), warnings=[], target={})
    for clock in ("common", "own"):
        result["target"][clock] = response(cohorts["b1"]["bass"], clock, model)
        result[clock] = {}
        for source, groups in cohorts.items():
            cells = {}
            for band, pairs in groups.items():
                cell = spans(pairs, clock, model, band)
                for field, item in cell.items():
                    if item["warning"]:
                        result["warnings"].append([clock, source, band, field, item["delta"], item["limit"]])
                cell["supported_pairs"] = sum(min(w["real"]["margin"], s["real"]["margin"]) >= 10
                                              for w, s in pairs)
                cell["weak"] = support([w for w, _ in pairs], model, clock)
                cell["strong"] = support([s for _, s in pairs], model, clock)
                cells[band] = cell
            low = [r for r in rows if r["set"] == source and 21 <= r["key"] <= 44]
            levels = sorted({r.get("dyn", r["v"]) for r in low})
            cells["bass_all_shots"] = {
                str(v): support([r for r in low if r.get("dyn", r["v"]) == v], model, clock)
                for v in levels
            }
            result[clock][source] = cells
    return result


def verify(results):
    # Open the existing report only after all independent computations are complete.
    report = json.loads((SOURCE / "summary.json").read_bytes())
    for model, item in results.items():
        prior = report["diagnostics"][model]
        assert sorted(item["warnings"]) == sorted(prior["span_holds"])
        assert item["target"] == prior["target"] and item["peak_gt_one"] == prior["peak_gt_one"]
        for field in ("shifts", "shift_ms"):
            assert item[field] == report["peak"][model][field]
        for clock in ("common", "own"):
            for source, cells in item[clock].items():
                for band in BANDS:
                    old = report["results"][clock][source]["spans"][band]
                    assert cells[band]["supported_pairs"] == old["margin_pairs"]
                    for i, field in enumerate(FIELDS):
                        for key, prev in (("candidate", "median"), ("delta", "delta"),
                                          ("paired", "paired_delta"), ("better", "closer"),
                                          ("worse", "farther")):
                            assert cells[band][field][key] == old[model]["error"][prev][i]


def main():
    if not __debug__:
        raise RuntimeError("Run without optimization for validation")
    rows = load()
    cohorts = {}
    for source in ("b1", "maps"):
        pairs = match(rows, source)
        cohorts[source] = {b: [p for p in pairs if lo <= p[0]["key"] <= hi]
                           for b, (lo, hi) in BANDS.items()}
    results = {m: analyze(rows, cohorts, m) for m in MODELS}
    verify(results)
    record = json.dumps(dict(rows_sha256=PIN, models=results), indent=2, allow_nan=False) + "\n"
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(record.encode())
    assert OUT.read_bytes() == record.encode()
    print("Verified", {m: len(r["warnings"]) for m, r in results.items()})


if __name__ == "__main__":
    main()
