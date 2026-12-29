"""R33b/c audit from saved numeric reports only. Never build, render or read audio."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from math import log10
from pathlib import Path

from research.compare import check
from research.experiments import frame_trial as trial
from research.framework import provenance as ledger

ROOT = ledger.ROOT
SPLITS = ("dev", "check")
NAMES = trial.TREATMENTS
PAIRS = tuple(f"{a}-{b}" for a, b in trial.PAIRS)
METRICS = ("A", "B", "decay")
SHIFTS = ("0", "-5", "-2", "2", "5")
SCALE = 100000  # Stored detector levels have five decimal places.


def eligible(stages):
    groups = set.intersection(*(set(stages[s]["groups"]) for s in SPLITS))
    return sorted(g for g in groups if all(stages[s]["groups"][g]["counts"]["both"]["keys"] >= 8
                                           for s in SPLITS))


def totals(rows):
    """Independent integer MAE numerators for all six primary conditions."""
    def levels(signal):
        a, b = signal["levels"]["main"]
        x, y = round(a*SCALE), round(b*SCALE)
        check((x/SCALE, y/SCALE) == (a, b), "Unexpected precision")
        return x, y, y-x

    out = {n: [0, 0, 0] for n in NAMES}
    for row in rows:
        real = levels(row["measured"])
        for n in NAMES:
            for i, value in enumerate(levels(row["model"][n])):
                out[n][i] += abs(value-real[i])
    return out


def primary(rows, results):
    sums = totals(rows)
    comparisons = {}
    for pair in PAIRS:
        left, right = pair.split("-")
        delta = [y-x for x, y in zip(sums[left], sums[right], strict=True)]
        saved = results[pair]
        for i, key in enumerate(METRICS):
            check(abs(delta[i]/(SCALE*len(rows))-saved[key]["change"]) <= .50001e-6,
                  "Inconsistent change")
        d = saved["decay"]
        comparisons[pair] = dict(change=[saved[k]["change"] for k in METRICS],
                                 ci95=d["ci95"], improved=d["improved"], worsened=d["worsened"],
                                 exceeds=[k for k, v in zip(("A", "B"), delta[:2]) if v > (SCALE//10)*len(rows)])
    offsets = [max(abs(m["origins"]["main"]-r["model"]["base"]["origins"]["main"])
                   for m in r["model"].values()) for r in rows]
    return dict(comparisons=comparisons, changed_origins=sum(x > 0 for x in offsets),
                max_ms=round(max(offsets)*1000, 6),
                both_loss_contrasts_improve=(sums["loss"][2] < sums["base"][2] and
                                             sums["even"][2] < sums["weight"][2]))


def sensitivity(table):
    out = {}
    for method, data in table.items():
        entry = out[method] = {k: data[k] for k in ("notes", "keys")}
        if not data["notes"]:
            continue

        def changes(results):
            return [results[p]["decay"]["change"] for p in PAIRS]

        entry["changes"] = changes(data["results"])
        if method.startswith(("num", "den")):
            entry["windows"] = {p: [data["results"][p][w]["change"] for w in ("A", "B")]
                                for p in ("base-loss", "weight-even")}
        if data["notes"] != table["main"]["notes"]:
            entry["matched_main"] = changes({p: v["main_same_rows"] for p, v in data["results"].items()})
    return out


def trial_summary(stage, data):
    expected = [r for r in stage["observations"] if r["mask"]["both"]]
    for r in stage["observations"]:
        check(r["mask"] == trial.frame.screen(r["real"], r["noise"], r["flags"]), "Changed eligibility")
    rows = data["rows"]
    for r, ref in zip(rows, expected, strict=True):
        check(all(r[k] == ref[k] for k in ("group", "key", "velocity", "source")) and
              r["measured"]["levels"]["main"] == ref["real"] and
              r["measured"]["origins"]["main"] == ref["onset"] and set(r["model"]) == set(NAMES),
              "Frozen observation mismatch")
    check(trial.report(rows) == data["groups"], "R33b aggregate mismatch")
    result = {}
    for group, frozen in stage["groups"].items():
        subset = [r for r in rows if r["group"] == group]
        counts = frozen["counts"]
        check(trial.frame.support(subset) == counts["both"], "Inconsistent selection")
        item = result[group] = dict(all=counts["all"], both=counts["both"], no_noise=counts["no_noise"])
        if not subset:
            continue
        table = data["groups"][group]
        check(table["main"]["selected"] == frozen["selected"], "Source set changed")
        main = table["main"]["results"]
        signals = [s["levels"] for r in subset for s in (r["measured"], *r["model"].values())]
        den_error = max(abs((d[m][1]-d[m][0])-(d["main"][1]-d["main"][0]))
                        for d in signals for m in ("den-10", "den+10") if m in d)
        check(den_error <= 2.001e-5, "Denominator failed to cancel")
        item.update(primary(subset, main), methods=sensitivity(table), den_max_db=round(den_error, 8),
                    decay={n: dict(mean=main[p]["decay"]["mean"][i], mae=main[p]["decay"]["mae"][i])
                           for p in PAIRS for i, n in enumerate(p.split("-"))})
    return result


def validate_render(render, silent):
    """Fail closed if a future capture needs a reduced common support."""
    c = render["closure"]
    check(c["status"] == "ok" and 0 <= c["peak"] < .68 and 0 <= c["max_abs"] <= 2e-5
          and 0 <= c["rms_ratio"] <= 1e-4, "Unusable mixture")
    peaks = render["shifted_peaks"]
    check(set(peaks) == set(SHIFTS[1:]) and all(0 <= x < .68 for x in peaks.values()),
          "Unusable shifted pressure")
    measures = render["measurements"]
    check(set(measures) == set(SHIFTS) and 0 <= render["direct_error"] <= 1e-8, "Missing verification")
    errors = []
    for m in measures.values():
        a, b = m["power"]
        check(a > 0 and b > 0 and abs(10*log10(b/a)-m["db"]) < 1e-11, "Wrong model ratio")
        for power, terms in zip(m["power"], m["terms"], strict=True):
            check(len(terms) == 6 and min(terms[:3]) >= 0 and sum(terms[:3]) > 0, "Invalid powers")
            check((terms[1] == 0) == silent, "Wrong bed support")
            if silent:
                check(terms[3] == terms[5] == 0 and m == measures["0"], "Silent bed changed output")
            errors.append(abs(sum(terms)-power)/sum(terms[:3]))
    check(all(e <= 1e-11 for e in errors), "Energy closure failed")
    return max(errors)


def interaction(rows):
    """Active bed only, one pedal at a time. No real instruments or reference error here."""
    def component(r, n, i):
        a, b = r[n]["measurements"]["0"]["terms"]
        return 10*log10(b[i]/a[i])

    result = {}
    for pair in PAIRS:
        left, right = pair.split("-")

        def diff(r, ms):
            return (r[right]["measurements"][ms]["db"]-r[left]["measurements"][ms]["db"])

        zero = [diff(r, "0") for r in rows]
        i = 1 if right == "flash" else 0
        alone = [component(r, right, i)-component(r, left, i) for r in rows]
        result[pair] = dict(negative=sum(x < 0 for x in zero), positive=sum(x > 0 for x in zero),
                            range=[min(zero), max(zero)], component=("frame", "bed")[i],
                            alone=[min(alone), max(alone)],
                            reversals=sum(any(diff(r, m)*x < 0 for m in SHIFTS[1:])
                                          for r, x in zip(rows, zero, strict=True)))
    signs = {}
    for name in NAMES:
        terms = [r[name]["measurements"]["0"]["terms"] for r in rows]
        signs[name] = [[sum(t[w][j] < 0 for t in terms), sum(t[w][j] > 0 for t in terms)]
                       for w in (0, 1) for j in (3, 4, 5)]
    return dict(active=len(rows), contrasts=result, cross_signs=signs)


def trace_summary(data):
    check((data["rate"], data["lead"], data["frames"]) == (48000, 4800, 24000)
          and data["windows"] == [[0, 100], [110, 260]] and data["components"] == ["frame", "bed", "other"]
          and data["terms"] == [[0, 0], [1, 1], [2, 2], [0, 1], [0, 2], [1, 2]], "Wrong trace design")
    cases = [(k, v, p) for k in (43, 44, 54, 60, 69, 70, 71, 80, 83, 84)
             for v in (32, 76, 116) for p in (0, 127)]
    active = {0: [], 127: []}
    impulses, renders, errors = {}, [], []
    for (k, v, p), row in zip(cases, data["rows"], strict=True):
        imp, models = row["impulse"], row["renders"]
        check((row["key"], row["velocity"], row["pedal"]) == (k, v, p) and set(models) == set(NAMES)
              and (imp["key"], imp["velocity"]) == (k, v) and 0 <= row["case_error"] <= 2e-5
              and impulses.setdefault((k, v), imp) == imp, "Unmatched impulse")
        check(imp["landing"] == (1728 if k >= 71 else -1) and (imp["rebound"] > 0) == (k >= 71)
              and abs(imp["kick1"]/imp["kick0"]-.57) < 1e-6, "Invalid release")
        silent = imp["bed"] == 0
        check(imp["bed"] >= 0 and (not silent) == (44 <= k <= 83 and imp["speed"] > .44)
              and (models["even"]["audio"] == models["flash"]["audio"]) == silent, "Bed control")
        if not silent:
            active[p].append(models)
        for render in models.values():
            errors.append(validate_render(render, silent))
            renders.append(render)
    return dict(renders=len(renders), impulses=len(impulses),
                landings=sum(i["landing"] == 1728 for i in impulses.values()),
                silent_matches=len(cases)-sum(map(len, active.values())),
                maxima=dict(**{k: max(r["closure"][k] for r in renders) for k in ("peak", "max_abs", "rms_ratio")},
                            shifted_peak=max(max(r["shifted_peaks"].values()) for r in renders),
                            direct_error=max(r["direct_error"] for r in renders), closure_error=max(errors)),
                cross_order=["A_frame_bed", "A_frame_other", "A_bed_other",
                             "B_frame_bed", "B_frame_other", "B_bed_other"],
                by_pedal={str(p): interaction(rows) for p, rows in active.items()})


def port_summary(port, original):
    counts = {}
    for split in SPLITS:
        for name in ("base", "bottom", "even", "flash", "wood"):
            label = "treble22" if name == "base" else name+"full"
            ref = original["inputs"][f"build-rd-pair26/{split}-{label}/paired.json"]
            record = port["records"][f"R26-port-{name}-{split}"]
            check(record["split"] == split and record["input_reports"][0] == ref
                  and record["engines"][0] == original["stages"][split][name]["engine"]
                  and record["payload"] == "Every field except top-level engine and render matched"
                  and record["outputs"] == counts.setdefault(split, record["outputs"]), "Wrong R26 port")
    check(len(port["records"]) == 10 and port["outputs"] == 5*sum(counts.values()), "Port count")
    return dict(revision=port["revision"], per_condition=counts, outputs=port["outputs"])


def analysis():
    hashes = {}

    def load(path):
        raw = (ROOT/path).read_bytes()
        hashes[path] = sha256(raw).hexdigest()
        return json.loads(raw)

    original = load("research/measurements/rd07/r26.json")
    frozen = load("research/measurements/rd07/r33a.json")
    port, dev, checkset, trace = [load(f"artifacts/rd07/r33/{n}.json") for n in ("port", "dev", "check", "trace")]
    reports = (frozen, port, dev, checkset, trace)
    check(all(r["schema"] == 1 for r in reports) and [r["experiment"] for r in reports] ==
          ["R33a", "R26-port", "R33b", "R33b", "R33c"], "Wrong reports")
    check(frozen["original"] == port["original"] == hashes["research/measurements/rd07/r26.json"]
          and frozen["plan"] == trace["plan"] == ledger.digest(trial.frame.PLAN)
          and frozen["source"] == ledger.digest(trial.frame.__file__)
          and frozen["metrics"] == dev["metrics"]["field_compare.py"]
          and frozen["draws"] == 4096 and frozen["seed"] == 870264, "Wrong cohort provenance")
    check(dev["metrics"] == checkset["metrics"] and dev["script"] == checkset["script"] ==
          port["script"] == trace["sources"]["frame_trial.py"] == ledger.digest(trial.__file__)
          and trace["sources"]["low_modes.py"] == dev["metrics"]["low_modes.py"], "Wrong metrics")
    for path in ("research/tools/field_compare.py", "research/tools/field_study.py", "research/tools/maps_study.py", "research/tools/low_modes.py",
                 "research/experiments/frame_trace.py"):
        name = Path(path).name
        check(ledger.digest(ROOT/path) == {**dev["metrics"], **trace["sources"]}[name], "Changed "+path)
    engines = trace["engines"]
    basis = engines["base"]["source"]["source"]
    check(set(engines) == {*NAMES, "rest"} and engines["base"]["render"]["rate"] == trace["rate"]
          and basis["commit"].startswith("28792b5")
          and port["revision"].startswith("aaebd9c"), "Wrong engine basis")
    for name, engine in engines.items():
        check(engine["source"]["source"] == basis and engine["render"] == engines["base"]["render"]
              and engine["source"]["changes"] == list(map(asdict, trial.edits(name))), "Wrong engine")
        if name in NAMES:
            probe = trace["probes"][name]
            check(probe["model"] == engine["source"] and probe["native"] == trace["probes"]["base"]["native"]
                  and probe["native"]["frame_trace.cpp"] == ledger.digest(Path(__file__).with_name("frame_trace.cpp")),
                  "Wrong probe")
    stages = frozen["stages"]
    sources = [{r["source"] for r in stages[s]["observations"]} for s in SPLITS]
    check(not sources[0] & sources[1] and all(len(ids) == len(stages[s]["observations"])
          for ids, s in zip(sources, SPLITS)), "Duplicate source")
    groups = {}
    for split, data in zip(SPLITS, (dev, checkset)):
        check(data["split"] == split and data["basis"] == "28792b5" and
              data["cohort"] == hashes["research/measurements/rd07/r33a.json"] and
              data["machines"] == {n: engines[n] for n in NAMES}, "Split provenance")
        groups[split] = trial_summary(stages[split], data)
    return dict(schema=1, experiment="R33bc", inputs=hashes, plan=frozen["plan"], script=ledger.digest(__file__),
                basis=basis, binaries={n: e["binary"] for n, e in engines.items()}, metrics=dev["metrics"],
                scripts=trace["sources"], native=trace["probes"]["base"]["native"],
                port=port_summary(port, original), draws=frozen["draws"], seed=frozen["seed"],
                decision_groups=eligible(stages), pair_order=PAIRS, change_order=METRICS, stages=groups,
                trace=trace_summary(trace))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true", help="compare saved JSON without writing files")
    args = parser.parse_args()
    result = analysis()
    if args.verify:
        check(trial.canonical(result) == trial.canonical(json.loads(args.output.read_bytes())), "Report changed")
        print("R33b/c matched", ledger.digest(args.output))
    else:
        ledger.write_new(args.output, result)
