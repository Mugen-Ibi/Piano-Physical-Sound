"""Reconcile the original R25 comparison files with independent checks of controls."""
import argparse
from collections import Counter
import json
from pathlib import Path

from research import compare
from research.framework import provenance as ledger

FOLDER = ledger.ROOT/"build-rd-couple"
OUTPUT = ledger.ROOT/"out/rd07"
TRIALS = {
    "slow": dict(slow=.83), "leak": dict(tilt=-6, knee=850),
    "soft": dict(slow=.83, tilt=-6, knee=850), "fast": dict(slow=.66),
    "life": dict(slow=.725, vertical=.90, side=.70),
    "R03": dict(side=0), "Rc1_0.4_0": dict(coherence=1, method=1, side=.4, early=0),
    "Rt0.4": dict(side=.4, coherence=1, slow=.83, early=1., method=1),
}
check = compare.check


def panel(path):
    samples = {}
    basis = None
    for file in sorted(path.glob("*/middle.json")):
        trial = json.loads(file.read_bytes())
        if basis is None:
            basis = trial["source"]
        check(trial["source"] == basis and trial["n"] == 44, "Panel differs")
        samples[file.parent.name] = trial
    for source, labels in [("base", ("u0_0", "R01")), ("term", ("null", "R00"))]:
        for name in labels:
            compare.same(samples[source], samples[name], ("source", "renders", "n", "strikes", "results"))
    counts = Counter(s["engine"] for s in samples.values())
    return dict(source=basis, n=44, repetitions_by_engine=dict(counts), records={
        label: dict(params=t["params"], engine=t["engine"], renders=t["renders"],
                    peaks={k: r["partials"]["doublets"] for k, r in t["results"].items()})
        for label, t in samples.items()})


def archive(draws):
    inputs = {}

    def item(path):
        inputs[path.relative_to(ledger.ROOT).as_posix()] = ledger.digest(path)
        return json.loads(path.read_bytes())

    screen = panel(FOLDER/"middle")
    trials = {}
    for name, config in TRIALS.items():
        token = name if name.startswith("R") else "t"+name
        sample = screen["records"][token]
        check(sample["params"] == config, f"Panel treatment differs {name}")
        tests = {test: item(FOLDER/f"{test}25{name}.json")
                 for test in ("close", "hall", "dynamics", "hammer")}
        trials[name] = dict(params=config, tests={t: {k: v[k] for k in ("ok", "reason")} for t,v in tests.items()})
    for split in ("dev", "check"):
        old = item(OUTPUT/f"{split}impact17/field.json")
        base_maps = item(OUTPUT/f"maps{split}impact17/results.json")
        check(base_maps["engine"] == old["engine"], "F1 basis differs")
        for name, t in trials.items():
            label = "dev" if split == "dev" else "holdout"
            field = item(OUTPUT/f"{split}25{name}/field.json")
            maps = item(OUTPUT/f"maps{split}25{name}/results.json")
            mp = item(FOLDER/f"mp{split}25{name}.json")
            pcd = item(FOLDER/f"pcd{label}25{name}.json")
            check(mp["engine"] == [old["engine"], field["engine"]], "Different multiplet instruments")
            check(mp["split"] == field["split"] == maps["split"] == split and pcd["split"] == label, "Split")
            check([pcd["engines"][k]["sha256"] for k in ("baseline", "candidate")] == mp["engine"], "PCD engines")
            check(maps["engine"] == field["engine"] == screen["records"][
                name if name.startswith("R") else "t"+name]["engine"], "Engine changed")
            a, b = map(compare.field_compare.index, (old, field))
            changed = [k for k, r in a.items() if r["synth"] != b[k]["synth"]]
            unrelated = [k for k in changed if not 41 <= k[1] <= 79]
            t[split] = dict(engines=mp["engine"], skipped=mp["skipped"], changed=len(changed),
                            outside=unrelated, partials={k: r["partials"] for k, r in mp["sources"].items()},
                            field=compare.cohort_scores(old, field, draws),
                            maps=compare.cohort_scores(base_maps, maps, draws),
                            pcd=compare.legacy_passages(pcd))
    return dict(schema=1, experiment="R25", control="impact17", screen=screen,
                projection=item(FOLDER/"energy.json"), trials=trials, inputs=inputs,
                scripts={Path(p).name: ledger.digest(p) for p in
                         [__file__, compare.__file__, compare.field_compare.__file__,
                          compare.maps_compare.__file__, compare.ensemble.__file__]},
                draws=draws, seed=compare.field_compare.SEED)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    result = archive(compare.field_compare.DRAW_COUNT)
    ledger.write_new(args.out, result)
    for name, t in result["trials"].items():
        print(name, "check", {k: v["doublets"] for k, v in t["check"]["partials"].items()},
              "outside", len(t["check"]["outside"]))
