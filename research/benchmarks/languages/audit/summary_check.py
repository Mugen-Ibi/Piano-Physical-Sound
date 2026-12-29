"""Independent, summary-only A02 checks. Run Python without -O from project root."""
from pathlib import Path
import json
from collections import Counter
if not __debug__:
    raise SystemExit("Assertions required")
data=json.loads(Path("research/measurements/architecture/languages.json").read_text(encoding="utf8"))
cases=data["cases"]
langs="ms-cpp ms-c cl-cpp cl-c rust".split()
primary={"R":"r31 r88 wet dense","H":"h8 h88 attack dense","RH":"r31 r88 h8 h88 wet dense attack"}
rows={}
jobs=blocks=values=0
for name,s in cases.items():
    mode=s["mode"]
    reps={"p":18,"h":18,"r":16}[mode]
    assert reps==s["rounds"] and len(s["rows"])=={"p":18,"h":6,"r":8}[mode]
    b,n,v=s["blocks_per_round"],s["frames"],s["voices"]
    for label,record in s["rows"].items():
        r=rows[name,label]=dict(zip(data["columns"],record,strict=True))
        jobs+=reps
        blocks+=b*reps
        values+=reps*(b*n*(v if mode=="h" else 2)+(16*v if mode=="r" else 0))
        assert r["blocks"]==b*reps and r["new_calls"]==0
        for key,k in [("p50_us",500),("p95_us",950),("p99_us",990),("p999_us",999),("max_us",1000)]:
            rank=(b*reps*k+999)//1000
            assert (r[key]*s["hz"]>n*10**6)==(r["misses"]>b*reps-rank)
assert values==data["verified_timed_float32"] and jobs==data["measurement"]["runs"]
print("jobs blocks values rows",jobs,blocks,values,len(rows))
tests={}
for scope,names in primary.items():
    for lang in langs:
        for name in names.split():
            s=cases[name]
            part=scope if s["mode"]=="p" else name[0].upper()
            a=part+"/"+lang
            refs={"A0",part+"/ms-cpp",part+"/cl-cpp"}-{a}
            assert refs==set(s["paired"][a])
            for ref in refs:
                x,y=rows[name,a],rows[name,ref]
                p=dict(zip(data["paired_columns"],s["paired"][a][ref],strict=True))
                assert p["time_median"]>.800001 and p["cycles_median"]>.800001
                tests[name,a,ref]=(x["mean_us"]/y["mean_us"],x["loop_cycles_per_block"]/y["loop_cycles_per_block"],p["time_median"],p["cycles_median"],p["paired_20pct_wins"],x["p99_us"]>y["p99_us"],x["misses"]>y["misses"])
print(Counter(k[2].split("/")[-1] for k in tests))
for field in range(4):
    print(field,min((v[field],k) for k,v in tests.items()),max(v[field] for v in tests.values()))
print("wins, p99 worse, misses worse",*[sum(v[i] for v in tests.values()) for i in (4,5,6)])
print("max",max((r["max_us"],k,r["misses"]) for k,r in rows.items()))
for (name,label),r in rows.items():
    if name=="dense" or name=="attack" and label in ("A0","R/rust"):
        print(name,label,*[r[c] for c in "mean_us p99_us p999_us max_us misses".split()],round(100*r["misses"]/r["blocks"],4))
