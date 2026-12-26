"""Aggregate the original R26 results. No audio access and no new fit."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from statistics import fmean

from research import compare
from research.experiments import structure
from research.framework import provenance as ledger

check = compare.check
FOLDER = ledger.ROOT/"build-rd-pair26"
OUTPUT = ledger.ROOT/"out/rd07"
PLAN = ledger.ROOT/"docs/rd07/paired-pedal-plan.md"
LOCKED = {"bottom": dict(railLoss=.55, railWeight=.8),
          "wood": dict(railLoss=.63, railWeight=.72, bedLoss=.5, bedWeight=.65),
          "even": dict(frame=.55), "flash": dict(frame=.55, bed=.46)}
MAIN = "110-1110"


def raw(path):
    return json.loads(path.read_bytes())


def signals(takes, window=MAIN):
    return [r["data"][window]["off"] for r in takes]


def residual(real, model):
    dry, wet = (y-x for x, y in zip(real, model, strict=True))
    return [dry, wet, wet-dry]


def abs_mean(rows):
    return [round(fmean(map(abs, col)), 8) for col in zip(*rows, strict=True)]


def pairs(run):
    """Recalculate errors from individual pairs. Keep missing backgrounds missing."""
    results = {}
    for v, data in run["reports"].items():
        rows = data["rows"]
        check([r["key"] for r in rows] == list(compare.paired_pedal.GROUPS[run["split"]]), "Wrong keys")
        details, sensitive = {}, {}
        for r in rows:
            check(r["source"] == compare.paired_pedal.DIGEST[r["key"]], "Different reference")
            real, model = r["real"], r["model"]
            error = residual(signals(real), signals(model))
            low = [[x["data"][MAIN]["broad"][0] for x in takes] for takes in (real, model)]
            details[str(r["key"])] = dict(measured=signals(real), model=signals(model), errors=error,
                                           low=residual(*low), levels=[x["level"] for x in real+model])
            for tag in real[0]["sensitivity"]:
                sample = [[x["sensitivity"][tag] for x in takes] for takes in (real, model)]
                sensitive.setdefault(tag, []).append(residual(*sample))
        overall = abs_mean([r["errors"] for r in details.values()])
        summary = data["summary"][MAIN]
        expected = [summary["all"][k][0] for k in ("dry_mae", "wet_mae", "mae")]
        check(max(abs(a-b) for a, b in zip(overall, expected, strict=True)) < 2.e-7, "Pair arithmetic changed")
        results[v] = dict(all=overall, clear=summary.get("clear", {}).get("keys", []),
                          low=abs_mean([r["low"] for r in details.values()]),
                          sensitivity={k: abs_mean(l) for k, l in sensitive.items()})
        if str(v) == "76":
            results[v]["details"] = details
            results[v]["by_window"] = {k: {g: dict(keys=a["keys"], off=a["mae"][0], beat=a["mae"][4],
                total=a["mae"][1]) for g, a in groups.items()} for k, groups in data["summary"].items()}
    return results


def low_summary(a, b):
    compare.same(a, b, ("version", "split", "windows", "bands", "options"))
    for r, t in zip(a["rows"], b["rows"], strict=True):
        compare.same(r, t, ("source", "instrument", "key", "velocity", "real"))
    result = {}
    for instrument, source in a["results"].items():
        groups = result[instrument] = {}
        for g, data in source.items():
            windows = groups[g] = {}
            for name, row in data["windows"].items():
                s = b["results"][instrument][g]["windows"][name]
                x, y = row[-1], s[-1]
                if x is None or y is None:
                    check(x == y, "Mask changed in low-frequency subset")
                    windows[name] = None
                else:
                    check(x["n"] == y["n"] and x["mean"][0] == y["mean"][0], "Mask or target changed")
                    windows[name] = [x["n"], x["mae"], y["mae"], round(y["mae"]-x["mae"], 5)]
    return result


def archive(draws):
    inputs = {}

    def item(path):
        inputs[path.relative_to(ledger.ROOT).as_posix()] = ledger.digest(path)
        return raw(path)

    def paired(split, label):
        folder = FOLDER/f"{split}-{label}"
        data = item(folder/"paired.json")
        check(data["split"] == split, "Pair split changed")
        return data

    stages = {}
    for split in ("dev", "check"):
        stock = paired(split, "treble22")
        field = item(OUTPUT/f"{split}treble22/field.json")
        maps = item(OUTPUT/f"maps{split}treble22/results.json")
        low = item(FOLDER/f"low-{split}treble22.json")
        check({p["engine"] for p in (stock, field, maps, low)} == {stock["engine"]}, "Control mismatch")
        stage = dict(base=dict(engine=stock["engine"], pairs=pairs(stock)))
        for name, conditions in LOCKED.items():
            tag = f"26{name}"
            check(conditions == item(FOLDER/f"{split}-{name}full/conditions.json"), "Condition drift")
            pedal = paired(split, name+"full")
            compare.pedals(stock, pedal)
            f = item(OUTPUT/f"{split}{tag}/field.json")
            m = item(OUTPUT/f"maps{split}{tag}/results.json")
            l = item(FOLDER/f"low{split}{tag}.json")
            label = "dev" if split == "dev" else "holdout"
            e = item(FOLDER/f"pcd{label}{tag}.json")
            check(e["split"] == label and e["engines"]["baseline"]["sha256"] == stock["engine"], "PCD basis")
            check({p["engine"] for p in (pedal, f, m, l)} == {e["engines"]["candidate"]["sha256"]},
                  f"Different build within treatment {name}")
            stage[name] = dict(engine=pedal["engine"], conditions=conditions, pairs=pairs(pedal),
                               field=compare.cohort_scores(field, f, draws), maps=compare.cohort_scores(maps, m, draws),
                               pcd=compare.legacy_passages(e), low=low_summary(low, l))
        stages[split] = stage
    pilot = {}
    for file in sorted(FOLDER.glob("dev-*/paired.json")):
        name = file.parent.name[4:]
        if name.endswith("full") or name == "treble22":
            continue
        x = item(file)
        r = pairs(x)["76"]
        settings = file.parent/"conditions.json"
        pilot[name] = dict(engine=x["engine"], conditions=item(settings) if settings.exists() else None,
                           all=r["all"], low=r["low"])
    tests = {v: {test: item(FOLDER/f"{test}26{v}.json")["ok"] for test in
                 ("close", "hall", "dynamics", "sustain", "coupling")} for v in LOCKED}
    return dict(schema=1, basis="d2d21c0", experiment="R26", plan=ledger.digest(PLAN), inputs=inputs,
                scripts={Path(p).name: ledger.digest(p) for p in
                         [__file__, structure.__file__, compare.__file__, compare.field_compare.__file__,
                          compare.maps_compare.__file__, compare.paired_pedal.__file__, compare.ensemble.__file__]},
                draws=draws, seed=compare.field_compare.SEED, pilot=pilot, tests=tests,
                treatment={n: dict(**asdict(t), bed=structure.bed_check(t)) for n, t in structure.CHOICES.items()},
                columns=dict(all=["dry_mae", "wet_mae", "pedal_effect_mae"],
                             errors=["dry_model_minus_real", "wet_model_minus_real", "effect_model_minus_real"],
                             low_windows=["n", "control_mae", "treatment_mae", "change"]),
                stages=stages)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    data = archive(compare.field_compare.DRAW_COUNT)
    ledger.write_new(args.out, data)
    for split, stage in data["stages"].items():
        for name, entry in stage.items():
            print(split, name, entry["pairs"]["76"]["all"])
