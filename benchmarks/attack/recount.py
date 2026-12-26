"""Independently check the original R31p capture. Run with Python 3.11+ and the capture directory."""
import hashlib
import itertools
import json
import math
from pathlib import Path
import random
from statistics import median
import sys


def verify(root):
    def resolve(path):
        if (root / "attack-capture").is_dir():
            return root / {"proof.json": "attack-proof.json", "formal-report.json": "attack-results.json"}.get(
                path, path.replace("formal/", "attack-capture/"))
        return root / path

    def load(path):
        return json.loads(resolve(path).read_bytes())

    def digest(path):
        return hashlib.sha256(resolve(path).read_bytes()).hexdigest()

    if not __debug__:
        raise RuntimeError("Run without -O")
    proof, report = load("proof.json"), load("formal-report.json")
    plan, done = load("formal/plan.json"), load("formal/done.json")
    assert done == report["capture"] and done["plan"] == digest("formal/plan.json")
    assert done["raw"] == digest("formal/raw.jsonl") == "df4d886a6576cfef0b8c71599d67da0a23e40c0a414186d10b288cb28a6b1a77"
    assert plan["proof"] == digest("proof.json") == "ba5ce612236f98347f19ffea6c47a69b1234989c549a00282e8b2e1c3058be65"
    assert all(plan[k] == report[k] for k in plan if k != "jobs")
    assert all(plan[k] == proof[k] for k in ("scripts", "inputs"))
    assert (plan["seed"], plan["count"], plan["repeats"]) == (3109, 7, 12)
    cases = [(k, b, s) for s in range(3) for k in (64, 88) for b in (32, 64, 192)]
    kinds = ("full", "record", "sse_record")
    assert len(proof["proof"]) == 54 and {(tuple(p["case"]), p["kind"]) for p in proof["proof"]} == set(itertools.product(cases, kinds))
    checks, signals = {}, {}
    for p in proof["proof"]:
        k, b, s = p["case"]
        fingerprint = (p["sha256"], p["trace"].get("per_key_sha256"))
        assert checks.setdefault((k, s, p["kind"]), fingerprint) == fingerprint
        if p["kind"] == "full":
            signals[k, b, s] = p["sha256"]
        else:
            assert fingerprint[1] and p["trace"]["events"] > 0
    assert len(proof["edges"]) == 36 and {(p["rate"], p["kind"], p["partition"]) for p in proof["edges"]} == set(
        itertools.product((44100, 48000, 96000), ("edges", "sse_edges"), range(6)))
    for p in proof["edges"]:
        assert 0 < p["stop"] < p["events"]
        fingerprint = {k: v for k, v in p.items() if k not in ("partition", "tape_sha256")}
        assert checks.setdefault((p["rate"], p["kind"]), fingerprint) == fingerprint
        assert checks.setdefault(p["rate"], p["full_sha256"]) == p["full_sha256"]

    rng = random.Random(3109)
    rng.shuffle(cases)
    labels = ("base", "candidate")
    rows = list(map(json.loads, resolve("formal/raw.jsonl").read_bytes().splitlines()))
    assert len(rows) == 432 and len(plan["jobs"]) == 216 and len(report["cases"]) == 18
    assert {r["hz"] for r in rows} == {10000000}
    out = []
    for j, case in enumerate(cases):
        runs = {k: [] for k in labels}
        order = list(labels)
        for i in range(12):
            if i % 2:
                order.reverse()
            else:
                rng.shuffle(order)
            job = dict(case=list(case), index=i, order=order)
            assert plan["jobs"][12*j+i] == job
            for n, name in enumerate(order):
                r = rows[24*j+2*i+n]
                assert all(r[k] == v for k, v in job.items()) and r["label"] == name and r["audio"] == signals[case]
                assert len(r["raw"]) == 7 and all(len(t) == 14 and min(t) >= 0 for t in r["raw"])
                runs[name].append(r["raw"])
        old = report["cases"][j]
        assert old["case"] == list(case)
        result = {"case": list(case)}
        for name, trials in runs.items():
            late = [sum((t[1]+t[3])*96000 > case[1]*10000000 for t in trial) for trial in trials]
            assert old[name]["by_run"] == late and old[name]["late"] == sum(late) and old[name]["calls"] == 84
            result[name] = {"late": sum(late)}
        result["pairs_more_late"] = sum(b > a for a, b in zip(old["base"]["by_run"], old["candidate"]["by_run"]))
        for metric, get in (("cycles", lambda t: t[0]+t[2]), ("us", lambda t: (t[1]+t[3])/10),
                            ("transition_cycles", lambda t: t[8]), ("tail_cycles", lambda t: t[10])):
            warm = {}
            for name, trials in runs.items():
                warm[name] = [median(list(map(get, x[1:]))) for x in trials]
                for key, xs in ((metric, [get(t) for x in trials for t in x]),
                                ("cold_"+metric, [get(x[0]) for x in trials]), ("warm_"+metric, warm[name])):
                    y = sorted(xs)
                    desc = dict(mean=sum(y)/len(y), median=median(y), maximum=y[-1],
                                p95=y[math.ceil(.95*len(y))-1], p99=y[-1], p999=y[-1])
                    if metric == "transition_cycles":
                        result[name][key] = desc
                    else:
                        assert all(math.isclose(v, old[name]["data"][key][k], rel_tol=1e-12) for k, v in desc.items())
                    if key == "us":
                        result[name]["max_us"] = max(y)
            d = sorted(100*(b/a-1) for a, b in zip(warm["base"], warm["candidate"]))
            q = [(d[2]+3*d[3])/4, median(d), (3*d[8]+d[9])/4]
            result[metric] = q
            if metric != "transition_cycles":
                assert [round(v, 3) for v in q] == old["paired"][metric]
        out.append(result)
    return dict(negative=sum(x["cycles"][1] < 0 for x in out),
                ordinary_q3_negative=sum(x["case"][2] != 2 and x["cycles"][2] < 0 for x in out),
                worst_transition=max(x["transition_cycles"][1] for x in out),
                worst_tail=max(x["tail_cycles"][1] for x in out),
                late={k: sum(x[k]["late"] for x in out) for k in labels}, cases=out)


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2))
