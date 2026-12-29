"""Condense already-audited local evidence. No builds, native loading or replay."""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import statistics

HERE=Path(__file__).resolve().parent
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def records(p):
    with p.open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def save(p, value):
    p.parent.mkdir(exist_ok=True,parents=True)
    with p.open("x",encoding="utf8",newline="\n") as output:
        json.dump(value,output,ensure_ascii=False,indent=2)
        output.write("\n")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("evidence",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    source=args.evidence.resolve()
    if not __debug__:
        raise ValueError("Assertions required")
    a=source/"A10"
    f=a/"formal"
    historical=read(HERE/"snapshot/A10/lock.json")
    manifest=read(source/"hashes.json")
    hashes=read(HERE/"snapshot-sha256.json")
    for name,h in hashes.items():
        assert digest(source/name)==h,name
        if name in manifest:
            assert manifest[name]==h
    meta=read(f/"run.json")
    assert historical==meta.pop("lock")==read(a/"lock.json")
    assert digest(a/"inputs.json")==historical["inputs"]
    for k,h in historical["files"].items():
        assert digest(source/k.replace(chr(92),"/"))==h
    with (f/"summary.csv").open(newline="") as stream:
        summary=list(csv.DictReader(stream))
    with (f/"comparison.csv").open(newline="") as stream:
        comparisons=list(csv.DictReader(stream))
    audit=read(f/"audit.json")
    assert len(summary)==1728 and len(comparisons)==480
    versions=["base","clock36","sample36","off"]
    selected={}
    totals={}
    for v in versions:
        rows=[u for u in summary if u["v"]==v and u["subset"]=="all"]
        assert len(rows)==len({u["id"] for u in rows})==160
        calls=sum(int(u["count"]) for u in rows)
        misses=sum(int(u["miss"]) for u in rows)
        assert calls==250368
        by_width=collections.Counter()
        by_case=collections.Counter()
        for u in rows:
            hz,width,n,phase,case=u["id"].split("-",4)
            by_width[hz+"-"+width]+=int(u["miss"])
            by_case[case]+=int(u["miss"])
        totals[v]=dict(calls=calls,misses=misses,miss_pct=round(100*misses/calls,6),by_rate_width=dict(by_width),by_case=dict(by_case))
        if v=="base":
            continue
        check=audit[v]
        assert check["misses"]==misses
        paired=[u for u in comparisons if u["v"]==v]
        assert sum(u["flag_med"]=="True" for u in paired)==check["slow"]
        assert sum(u["flag_p99"]=="True" for u in paired)==check["tail"]
        assert sum(int(u["miss"])>int(u["base_miss"]) for u in paired)==check["worse"]
        totals[v]["audit"]={k:x for k,x in check.items() if k!="cases"}
        totals[v]["repeated_new"]=[u["id"] for u in paired if not int(u["base_miss"]) and int(u["extra_runs"])>=2]
        totals[v]["off_mismatch_cases"]=dict(collections.Counter(u["case"] for u in paired if u["same_off"]=="False"))
    for key,subset in [("96000-1-127-0-half","all"),("96000-2-127-0-half","all"),
                       ("96000-1-192-0-open","all"),("96000-2-127-0-repeat","event"),
                       ("96000-2-127-3-repeat","event")]:
        sample={}
        for u in summary:
            if u["id"]!=key or u["subset"]!=subset:
                continue
            sample[u["v"]]={k:round(float(u[k]),5) for k in ("median_us","p99_us","max_us","median_cycles","p99_cycles","cycles_per_frame")}
            sample[u["v"]].update({k:int(u[k]) for k in ("count","miss")})
            if subset=="all":
                z=next(t for t in comparisons if t["id"]==key and t["v"]==(u["v"] if u["v"]!="base" else "clock36"))
                sample[u["v"]]["misses_by_run"]=json.loads(z["runs" if u["v"]!="base" else "base_runs"])
        assert len(sample)==4
        selected[key+"-"+subset]=sample
    suites={}
    for group in ["matrix","single","tiny","long","rail","stress","onset","threshold"]:
        name=group+"-summary.json"
        assert digest(source/name)==manifest[name]
        suite=read(source/name)
        suites[group]={}
        for version,u in suite.items():
            p=u["partition"]
            if p:
                suites[group][version]={k:p[k] for k in ("changed","tested","frames","peak")}
    extended={}
    for v,x in read(source/"extended-summary.json").items():
        extended[v]=dict(sha256=x["dll"],full=x["inputs"],partitions=x["count"]-x["inputs"],changed=x["changed"],vs_off=len(x["vs_off"]),vs_base=len(x["vs_base"]))
        if v in ("clock36","sample36"):
            z=list(records(source/("supplement-"+v+".jsonl")))
            assert len(z)==404 and not any(r["partition"]["count"] for r in z)
            extended[v]["supplement"]=dict(partitions=sum(r["part"]!="full" for r in z),changed=0,vs_off_buffers=sum(not r["off_equal"] for r in z))
            extended[v]["late_peak_vs_off"]=max(u["delta"]["peak"] for u in records(source/"late.jsonl") if u["v"]==v)
    smoke=[u for u in records(source/"smoke.jsonl") if u["v"]=="base" and u["case"]=="probe" and u["part"]=="127"]
    history=["A10/formal/"+name for name in ("run.json","summary.csv","raw.jsonl","misses.csv","comparison.csv","audit.json","overhead.json")]
    history+=["A10/preflight/raw.jsonl","A10/preflight/run.json","A10/preflight/overhead.json","A10/audit.py","hashes.json"]
    earlier=["matrix.jsonl","smoke.jsonl","count.jsonl","extended-summary.json","stress.jsonl","peak.json","underflow.json","late.jsonl","idle.jsonl"]
    assert all(digest(source/name)==manifest[name] for name in earlier)
    result=dict(schema=1,experiment="A10",scope="Historical Windows x64 synthetic tests only. Not a later rebuild.",
                git=historical["git"],lock=historical,source_manifest_sha256=digest(HERE/"snapshot-sha256.json"),
                evidence_sha256={name:digest(source/name) for name in history+earlier},
                partition=dict(probe=smoke,series=suites,extended=extended,stress_peak=read(source/"peak.json"),underflow=read(source/"underflow.json")),
                timing=dict(environment=meta,width={"1":"SSE2","2":"AVX2"},conditions=160,rounds=4,trials=2560,
                    calls=sum(x["calls"] for x in totals.values()),verified_summary_rows=len(summary),
                    overhead_median_ticks_cycles=[statistics.median(a) for a in list(zip(*read(f/"overhead.json")))[:2]],
                    totals=totals,selected=selected,decision="Hold both candidates. Investigate sample36 half-pedal and clock36 small blocks."))
    save(args.output,result)


if __name__=="__main__":
    main()
