"""Python 3.11+. Argument: capacity root. No imports of benchmark code."""
from pathlib import Path
from statistics import median
from hashlib import sha256
from collections import defaultdict
import sys, json, struct, random, math

if not __debug__:
    raise RuntimeError("Do not use -O")
root = Path(sys.argv[1])
base, cand = "r32p", "r31p"
fields = ("first_ticks","first_cycles","warm_mean_us","warm_mean_cycles","warm_p99_us","warm_p99_cycles")
def sha(path):
    return sha256(path.read_bytes()).hexdigest()
def load(path):
    return json.loads(path.read_bytes())
def lines(path):
    return list(map(json.loads, path.read_bytes().splitlines()))
def digest_input(case, phase):
    mode,r,b,k,n,_ = case
    events=[]
    if mode=="moving":
        for i,t in enumerate(range(0,b*n,r//20)):
            if i>=4:
                events.append((t,0,21+37*((i-4)%k)%88,0))
            events.extend([(t,2,64,60+i*7%25),(t,2,67,i%5*30),(t,2,66,127 if i%11<3 else 0),(t,1,21+37*(i%k)%88,72+i%31)])
    else:
        for t in (range(phase,n*b,48000) if mode=="repeat" else [0]):
            for dt in ([0,36000] if mode=="repeat" else [0]):
                events.extend((t+dt,int(dt==0),21+37*i%88,82 if dt==0 else 0) for i in range(k))
    data="".join(" ".join(map(str,x))+"\n" for x in [(r,b,n,0,len(events)),*events])
    return sha256(data.encode()).hexdigest()

def read(f,case,phase=0):
    mode,r,b,k,n,_ = case
    raw=f.read(16*(1024+n))
    assert len(raw)==16*(1024+n)
    t,c=zip(*struct.iter_unpack("<QQ",raw[:n*16]))
    late={i for i,v in enumerate(t) if v*r>10000000*b}
    a={"first_ticks":t[0],"first_cycles":c[0],"miss":len(late)}
    if n==96:
        a["segment"]=[len(late.intersection(range(i,j))) for i,j in [(0,1),(1,18),(18,78),(78,96)]]
        return a
    cut=math.ceil(.3*r/b)
    for key,arr,unit in [("us",t,10),("cycles",c,1)]:
        v=sorted(arr[cut:])
        a["warm_mean_"+key]=round(sum(v)/(len(v)*unit),3)
        a["warm_p99_"+key]=v[math.ceil(.99*len(v))-1]/unit
    if mode=="repeat":
        starts=range(phase,n*b,48000)
        groups=[{s//b+j for s in starts} for j in range(5)]+[{(s+36000)//b for s in starts}]
        a["post5"]=[sum(s//b+5 in late for s in starts)]
        a["phase"]=[len(late & g) for g in groups]+[len(late.difference(*groups))]
        a["first5"]=[sum(t[s//b:s//b+5]) for s in starts]
        a["initial"]=[int(phase//b+j in late) for j in range(5)]
    if mode in ("moving","chord"):
        attacks=range(0,b*n,r//20) if mode=="moving" else [0]
        a["near"]=len(late & {s//b+j for s in attacks for j in range(5)})
    return a

def summarize(pairs):
    left,right=zip(*pairs)
    misses=[[l["miss"],r["miss"]] for l,r in pairs]
    out=dict(misses=misses,total=list(map(sum,zip(*misses))),higher=sum(b>a for a,b in misses),lower=sum(b<a for a,b in misses))
    for key in ("segment","phase","initial","post5"):
        if key in left[0]:
            out[key]=[list(map(sum,zip(*(v[key] for v in group)))) for group in (left,right)]
    if "phase" in out:
        out["five_us"]=[median(t for v in g for t in v["first5"])/10 for g in (left,right)]
    if "segment" in out:
        out["first_counts"]=[sum((x["segment"][0],y["segment"][0])==p for x,y in pairs) for p in ((0,0),(1,0),(0,1),(1,1))]
        out["max_us"]=[max(v["first_ticks"] for v in g)/10 for g in (left,right)]
    delta={}
    for key in fields:
        if key not in left[0]: continue
        v=sorted(100*(b[key]/a[key]-1) for a,b in pairs)
        q=[v[math.ceil(len(v)/4)-1],median(v),v[math.ceil(.75*len(v))-1]]
        delta[key]=dict(lower=sum(x<0 for x in v),higher=sum(x>0 for x in v),quartile_pct=[round(z,3) for z in q])
    return dict(delta=delta,**out)

out=[]
calls=processes=0
guard_cases=[["chord",96000,32,88,3072,0],["chord",48000,64,64,1536,0],["moving",88200,128,8,1056,0],["moving",48000,1024,8,72,0]]
for seed in range(3129,3142,2):
    folder=root/f"q{seed}"
    trace=folder/"samples.bin"
    with trace.open("rb") as f:
        if seed<=3135:
            plan=load(folder/"capacity.json")
            assert plan["profiles"]==lines(folder/"progress.jsonl") and plan["trace_sha256"]==sha(trace)
            for row in plan["profiles"]:
                assert f.tell()==row["trace_offset"]
                case=row["case"]
                if case[0]=="repeat": assert digest_input(case,0)==row["input"]
                pairs=[]
                for i,order in enumerate(row["order"]):
                    assert set(order)=={base,cand} and (i%2==0 or order==row["order"][i-1][::-1])
                    pair={}
                    for label in order:
                        v=pair[label]=read(f,case)
                        ref=row["results"][label]
                        assert ref["playback"][i]==[0]*3 and ref["hz"]==10000000
                        trial=dict(zip(plan["trials"],ref["trials"][i]))
                        assert all(v[k]==trial[k] for k in fields) and v["miss"]==trial["misses"]
                        processes+=1
                        calls+=case[4]
                    pairs.append((pair[base],pair[cand]))
                out.append(dict(seed=seed,case=case,**summarize(pairs)))
        else:
            done=load(folder/"done.json")
            assert all(sha(folder/k)==v for k,v in done["files"].items())
            plan=load(folder/"plan.json")
            assert plan["alias"]=={"copy":base}
            rng=random.Random(seed)
            cells=([(i,o) for i in range(4) for o in (cand,"copy")]*10 if seed==3141 else
                   [("avx2",cand),("sse2",cand),("avx2","copy")]*48 if seed==3137 else [("avx2",cand)]*2)
            rng.shuffle(cells)
            expected=[]
            for i,o in cells:
                order=[base,o]
                rng.shuffle(order)
                expected.extend([(i,o,order),(i,o,order[::-1])])
            records=lines(folder/"runs.jsonl")
            assert len(records)==2*len(expected)==2*len(plan["jobs"])
            grid=defaultdict(list)
            pcm={}
            for j,(i,o,order) in enumerate(expected):
                job=plan["jobs"][j]
                cond=seed==3141
                case=guard_cases[i] if cond else plan["case"]
                backend=(("sse2" if i<2 else "avx2") if cond else i)
                assert job["order"]==order and job["other"]==o and job["condition" if cond else "backend"]==i
                assert digest_input(case,127 if seed==3139 else 0)==(plan["input"][i] if cond else plan["input"])
                pair={}
                for h,label in enumerate(order):
                    r=records[2*j+h]
                    m=r["meta"]
                    assert r["offset"]==f.tell() and r["label"]==label and r["index" if cond else "i"]==j
                    assert m["hz"]==10000000 and m["backend"]==backend and m["playback"]==[0]*3
                    assert pcm.setdefault(i,r["pcm"])==r["pcm"]
                    pair[label]=read(f,case,127 if seed==3139 else 0)
                grid[i,o].append((pair[base],pair[o]))
            for (i,o),pairs in grid.items():
                v=summarize(pairs)
                if seed==3141:
                    ref,=[x for x in load(root/"q3141.json")["records"] if (x["condition"],x["other"])==(i,o)]
                    assert v["delta"]==ref["delta"] and v["misses"]==ref["misses_by_pair"]
                    for name,g in zip((base,o),zip(*pairs)):
                        assert [x["near"] for x in g]==ref["results"][name]["near_strike"]
                out.append(dict(seed=seed,condition=i,other=o,**v))
        assert not f.read(1)
    assert seed==plan["seed"]
    for label in (base,cand):
        assert plan["builds"][label]["executable"]==sha(root/label/"bin/Release/capacity.exe")
print(json.dumps(dict(processes=processes,calls=calls,rows=out),indent=1))
