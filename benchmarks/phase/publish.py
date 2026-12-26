"""Prepare a small A03/A11 evidence file after both reductions. No synthesis."""
import argparse
import hashlib
import json
from pathlib import Path
import a11

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def compact(row, cols, hz):
    names = row["names"]
    item = {key: row[key] for key in ("case", "phase", "names", "input", "sha256", "delta_pct")}
    item["order"] = "".join("A" if seq[0] == names[0] else "B" for seq in row["order"])
    item["data"] = {}
    if "primary" in row:
        item["primary"] = row["primary"]
        p = row["primary"]
        assert len(p["warm_tick_cycle_pairs"]) == len(item["order"]) == 20
        assert p["both_20pct_lower"] == sum((4*u[0] >= 5*v[0] and 4*u[1] >= 5*v[1])
                                           for u, v in p["warm_tick_cycle_pairs"])
        assert p["both_lower"] == sum((u[0] > v[0] and u[1] > v[1]) for u, v in p["warm_tick_cycle_pairs"])
    if "batch" in row:
        item.update(batch=row["batch"], trace_sha256=row["trace_sha256"])
    for name in names:
        result = row["results"][name]
        assert hz == result["hz"] and all(x == [0,0,0] for x in result["playback"])
        t = [dict(zip(cols, trial, strict=True)) for trial in result["trials"]]
        d = row["details"][name]
        assert all(sum(dic.values()) == r["misses"] for dic, r in zip(d["misses_per_trial"], t, strict=True))
        groups = d["groups"]
        assert sum(v[1] for kinds in groups.values() for v in kinds.values()) == result["groups"]["all"][1]
        assert sum(v[0] for kinds in groups.values() for v in kinds.values()) == result["groups"]["all"][0]
        item["data"][name] = dict(
            all=result["groups"]["all"], warm=result["groups"]["warm"], strike=result["groups"]["strike"],
            by_role=groups, five_block_us=d["five_block_us"], five_block_cycles=d["five_block_cycles"],
            run=[[r[k] for k in TRIAL] for r in t],
            miss_by_role=[[dic[k] for k in a11.FIELDS] for dic in d["misses_per_trial"]],
            empty_pct=result["empty_mean_pct_of_all_us"])
    return item

TRIAL = ["misses","worst_index","worst_ticks","cycles_at_worst","max_consecutive","max_backlog_us",
         "max_load_100ms_pct","max_load_1s_pct"]

def publish(check, measure, reduce1, reduce2):
    published = Path(__file__).resolve().parent
    original = check / "a03-detail.json"
    reduced = reduce1 / "a11-detail.json"
    assert reduced.read_bytes() == (reduce2 / "a11-detail.json").read_bytes()
    old = read(original)
    new = read(reduced)
    record = read(measure / "record.json")
    plan = read(measure / "plan.json")
    assert old["regenerated"] == old["original"] == digest(check / "a03-recheck.json")
    assert new["record"] == digest(measure / "record.json")
    assert new["historical"] == digest(original)
    assert plan["scripts"] == a11.sources() and record["plan"] == digest(measure / "plan.json")
    assert plan["jobs"] == list(a11.schedule()) and len(new["rows"]) == len(plan["jobs"])
    assert all(r["seed"] == 703 for r in old["rows"])
    assert old["groups"] == new["groups"] and old["trials"] == new["trials"]
    assert all(r["results"][n]["msvc"] == new["rows"][0]["results"]["a08"]["msvc"]
               for s in [old,new] for r in s["rows"] for n in r["names"])
    hz = new["rows"][0]["results"]["a08"]["hz"]
    rows = [[compact(r, new["trials"], hz) for r in s["rows"]] for s in (old, new)]
    assert rows[0][0]["order"] == rows[0][1]["order"]
    assert [[r["data"][n]["all"][1] for n in r["names"]] for r in rows[0]] == [[114,107],[148,261],[1135,1089]]
    assert rows[0][1]["data"]["a08"]["run"][4][0] == 71
    assert all(v["strike"][:2] == [480,480] for v in rows[0][2]["data"].values())
    assert sum(v["all"][0] for r in rows[1] for v in r["data"].values()) == 2405760
    return dict(start=plan["started"], finish=record["finished"], seed=plan["seed"], a03_seed=703,
                platform=plan["system"], processor=plan["processor"], python=plan["python"], hz=hz,
                msvc=new["rows"][0]["results"]["a08"]["msvc"], backend=plan["backend"], aliases=plan["aliases"],
                builds={k: {f: v[f] for f in ("revision","executable","archive")} for k,v in plan["builds"].items()},
                scripts=plan["scripts"], files={name: digest(published / name) for name in ("plan.md","test_a11.py","publish.py")},
                a03_sha256=old["original"], a03_detail_sha256=digest(original), a11_detail_sha256=digest(reduced),
                trace_sha256=record["trace"], plan_sha256=record["plan"], record_sha256=new["record"],
                case_fields=new["case_fields"], groups=new["groups"], distribution=new["distributions"],
                run=TRIAL, miss_by_role=a11.FIELDS, a03=rows[0], a11=rows[1])

if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not disable verification")
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("check", "measure", "reduce1", "reduce2", "dest"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    out = publish(args.check, args.measure, args.reduce1, args.reduce2)
    a11.save(args.dest, out)
    print(digest(args.dest), args.dest)
