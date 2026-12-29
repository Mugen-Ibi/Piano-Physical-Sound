"""Static R39 review from repository root. No benchmark imports or process launches."""
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import struct
from collections import Counter, defaultdict
from statistics import median

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
import numpy as np

cap = Path("artifacts/architecture/capacity")
meas = Path("research/measurements/rd07")
A, B = "r39base", "r39q"
pcm, inputs, builds = {}, {}, {}


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sections(x, offset):
    n, _, _, _, opt = struct.unpack_from("<HIIIH", x, offset+2)
    for i in range(n):
        yield struct.unpack_from("<8sIIIIIIHHI", x, offset+20+opt+i*40)


def maps(v):
    folder = cap/v/"bin"
    exe = (folder/"Release/capacity.exe").read_bytes()
    text, = [r for r in sections(exe, struct.unpack_from("<I", exe, 60)[0]+4)
             if r[0].rstrip(b"\0") == b".text"]
    pe = exe[text[4]:text[4]+text[1]]
    print(v, "PE .text", len(pe))
    for kind in ["core", "wide"]:
        obj = (folder/f"tree/engine/atelier_{kind}.dir/Release/strings.obj").read_bytes()
        code = [r for r in sections(obj, 0) if r[-1] & 32]
        print(kind, len(code), sum(r[3] for r in code))
    content, positions = [], {}
    sym, count = struct.unpack_from("<II", obj, 8)
    names = {}
    i = 0
    while i < count:
        at = sym+i*18
        ptr, number, aux = struct.unpack_from("<I4xh3xB", obj, at+4)
        if not obj[at:at+4].strip(b"\0"):
            label = obj[sym+count*18+ptr:].split(b"\0", 1)[0]
            if label.startswith(b"??$render@"):
                names[number] = label.decode().split("@Key")[0]
        i += 1+aux
    for j, row in enumerate(sections(obj, 0), 1):
        if not row[-1] & 32:
            continue
        size, pos, rel, _, nr = row[3:8]
        raw = obj[pos:pos+size]
        relocs = sorted(struct.iter_unpack("<IIH", obj[rel:rel+10*nr]))
        content.append((raw, relocs))
        if j not in names:
            continue
        parts, start = [], 0
        for off, _, typ in relocs:
            assert 4 <= typ <= 9 and start <= off <= size-4
            parts.append(re.escape(raw[start:off]))
            start = off+4
        parts.append(re.escape(raw[start:]))
        match, = re.finditer(b".{4}".join(parts), pe, re.S)
        addr = match.start()+text[2]
        linked = match.group()
        targets = [addr+off+typ+struct.unpack_from("<i", linked, off)[0] for off, _, typ in relocs]
        positions[names[j]] = (addr, linked, targets)
    assert len(positions) == len(names) > 0
    return content, positions


def layout():
    u, x = maps(A)
    v, y = maps(B)
    assert u == v and x.keys() == y.keys()
    print("wide render count", len(x), "RVA deltas", Counter(y[k][0]-x[k][0] for k in x))
    print("identical linked", sum(x[k][1] == y[k][1] for k in x))
    print("target shifts", Counter(b-a for k in x for a,b in zip(x[k][2],y[k][2],strict=True)))
    for key in sorted(x)[:3]:
        print(key, hex(x[key][0]), hex(y[key][0]))


def score127(phase):
    text = "96000 64 90000 0 21120\n"
    for t in range(phase, 5760000, 48000):
        for dt, flag in [(0, 1), (36000, 0)]:
            text += "".join(f"{t+dt} {flag} {21+37*k%88} {82*flag}\n" for k in range(88))
    return hashlib.sha256(text.encode()).hexdigest()


def schedule(seed, names, n):
    rng = random.Random(seed)
    blocks = list(itertools.product(names, ("sse2", "avx2"), (B,"self"))) * (n//2)
    rng.shuffle(blocks)
    for case, backend, other in blocks:
        order = [A, other]
        rng.shuffle(order)
        for labels in [order, order[::-1]]:
            yield dict(case=case, backend=backend, other=other, order=labels)


def examine(raw, rate, block):
    late = raw[:,0]*rate > 10000000*block
    out = dict(first_us=int(raw[0,0])/10, first_cycles=int(raw[0,1]), misses=int(late.sum()))
    if len(raw) != 96:
        sample = raw[math.ceil(3*rate/(10*block)):]
        rank = (99*len(sample)-1)//100
        for col, unit in enumerate(["us","cycles"]):
            values = sample[:,col]
            divisor = 10 if not col else 1
            out["warm_mean_"+unit] = round(int(values.sum())/(len(sample)*divisor),3)
            out["warm_p99_"+unit] = int(np.partition(values,rank)[rank])/divisor
            out["exact_"+unit] = int(values.sum())/(len(sample)*divisor)
    else:
        out["exact_us"] = int(raw[:,0].max())/10
        out["exact_cycles"] = int(raw[:,1].max())
    return out


def analysis(series, row):
    n = len(series)
    assert n == row["n"] == 2*sum(f for a,b,f in series)
    diffs = [b["misses"]-a["misses"] for a,b,f in series]
    assert row["misses"] == [sum(pair[i]["misses"] for pair in series) for i in [0,1]]
    assert row["worse"] == sum(x>0 for x in diffs) and row["fewer"] == sum(x<0 for x in diffs)
    med = {}
    for k in series[0][0].keys()-{"misses"}:
        dp = [(100*(b[k]/a[k]-1),f) for a,b,f in series]
        if k.startswith("exact_"):
            med[k] = median(d for d,f in dp)
            continue
        for side, field in [(None,"median"),(True,"baseline_first"),(False,"other_first")]:
            val = median(d for d,f in dp if side is None or f == side)
            assert abs(val-row["changes"][k][field]) < 0.00000051, (k, val, row["changes"][k])
            if side is None:
                med[k] = val
    prefix = "first_" if row["name"]=="cold" else "warm_mean_"
    flags = dict(mean=min(med[prefix+t] for t in ["us","cycles"])>3,
                 p99=min(med.get("warm_p99_"+t,0) for t in ["us","cycles"])>10,
                 deadlines=row["worse"]*2>n and sum(diffs)>0)
    assert flags == row["flags"]
    threshold = 10 if row["name"]=="cold" else 3
    exact = [med["exact_"+s] for s in ["us","cycles"]]
    if threshold==10:
        print("cold max",row["backend"],row["other"],exact)
        assert min(exact)<=10
    else:
        assert (min(exact)>3) == flags["mean"]
    if any(flags.values()):
        print(row["backend"],row["name"],row["other"],row["misses"],diffs)
    return med


def diagnostic(data, key):
    x = np.stack([p[:2] for p in data])
    print(key, "index, base first", [(i,f) for a,b,f,i in data])
    ticks = x[:,:,:,0]
    late = ticks>6666
    near = late.reshape(4,2,120,750)[:,:,:,1:6]
    print("5 calls", near.sum(axis=(0,2)).tolist(), "events",near.any(axis=-1).sum(axis=(0,2)))
    print("crossings", (late[:,0]&~late[:,1]).sum(), (~late[:,0]&late[:,1]).sum())
    shift = late[:,1].astype(int)-late[:,0]
    diffs = shift.sum(axis=1)
    changes = shift.reshape(4,120,750).sum(axis=1)
    print("order totals base first, other first",
          [int(sum(d for d, record in zip(diffs,data) if record[2]==side)) for side in [True,False]])
    print("permutation totals",sorted(int(a*sum(diffs[:2])+b*sum(diffs[2:]))
                                       for a,b in itertools.product([-1,1],repeat=2)))
    print("edge changes",shift[:,15::16].sum(), "by post",changes[:,1:6].tolist())
    for dt in [1,2,3]:
        z = x[:,:,1+dt::750,:]
        print("post",dt,"med ticks, cycles", np.median(z,axis=(0,2)).tolist())
    for threshold in (6600,6650,6666,6683,6733):
        total = (ticks>threshold).sum(axis=-1)
        print(threshold, total.sum(axis=0), (total[:,1]-total[:,0]).tolist())


def batch(tag, seed, n, summary):
    d = cap/tag
    p = read(d/"plan.json")
    done = read(d/"done.json")
    assert done == summary["done"] and set(done["files"]) == {"runs.jsonl","plan.json","samples.bin"}
    assert all(sha(d/k)==h for k,h in done["files"].items())
    jobs = p.pop("jobs")
    assert p == summary["plan"] and seed == p["seed"]
    if tag.startswith("r39r"):
        assert p["scripts"]["original"] == sha(cap/tag.replace("r39r","r39q")/"done.json")
        assert p["scripts"]["protocol"] == sha(Path("docs/rd07/sse-repeat-plan.md"))
    assert p["scripts"]["plan"] == sha(Path("docs/rd07/sse-plan.md"))
    for version, rev in [(A,"3433956"),(B,"9508a84")]:
        info = p["builds"][version]
        assert info == builds.setdefault(version,info) and info["revision"].startswith(rev)
        assert sha(cap/version/"bin/Release/capacity.exe")==info["executable"]
        assert sha(cap/version/"source.tar")==info["archive"]
    for name, h in p["input"].items():
        assert inputs.setdefault(name,h)==h
        if name.startswith("repeat"):
            assert score127(int(name[6:])) == h
    names = dict(cold=["cold"],short="held small moving m128 m1024 shift one".split(),
                 long=["repeat0","repeat127"])[p["test"]]
    assert jobs == list(schedule(seed,names,n))
    log = iter(map(json.loads,(d/"runs.jsonl").read_bytes().splitlines()))
    traces = np.memmap(d/"samples.bin",dtype="<u8",mode="r").reshape(-1,2)
    cursor = 0
    results, detail = defaultdict(list),defaultdict(list)
    for i,job in enumerate(jobs):
        name, backend, alt = (job[k] for k in ["case","backend","other"])
        _,rate,block,_,num,_ = p["cases"][name]
        key = name,backend,alt
        pair = {}
        for label in job["order"]:
            r = next(log)
            m = r["meta"]
            assert (r["index"],r["label"],r["offset"]) == (i,label,cursor*16)
            assert r["score"] == inputs[name] and r["exe"] == builds[B if label==B else A]["executable"]
            assert pcm.setdefault((name,backend),r["pcm"]) == r["pcm"]
            assert m["backend"] == backend and m["hz"] == 10000000 and m["playback"] == [0,0,0]
            pair[label] = traces[cursor:cursor+num]
            cursor += num+1024
        first = job["order"][0]==A
        results[key].append((examine(pair[A],rate,block),examine(pair[alt],rate,block),first))
        if name=="repeat127" and backend=="avx2":
            detail[key].append((pair[A],pair[alt],first,i))
    assert cursor==len(traces) and next(log,None) is None
    assert len(jobs)*2 == summary["launches"] and cursor-2048*len(jobs)==summary["calls"]
    print(tag,len(jobs)*2,summary["calls"])
    metrics = {}
    for row in summary["results"]:
        k = row["name"],row["backend"],row["other"]
        assert row["digest"]==pcm[k[:2]]
        metrics[k] = analysis(results.pop(k),row)
    assert not results
    for g in summary["comparison"]["goals"]:
        key = g["name"],"sse2"
        assert metrics[key+(B,)][g["key"]] < min(0,metrics[key+("self",)][g["key"]]) and g["met"]
        if g["name"]=="held":
            key2 = "exact_"+g["key"].split("_")[-1]
            assert metrics[key+(B,)][key2] < min(0,metrics[key+("self",)][key2])
    for k,values in detail.items():
        diagnostic(values,k)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    layout()
    orig = read(meas/"r39-linked.json")["batches"]
    for name,seed,n in [("cold",3923,96),("short",3929,20),("long",3931,4)]:
        batch("r39q-"+name, seed, n, orig[name])
    for name,seed,n in [("short",3943,20),("long",3947,4)]:
        batch("r39r-"+name,seed,n,read(meas/f"r39r-{name}.json"))
    report = read(meas/"r39-buffers.json")
    for group,field in [("grid","sweep_records"),("signal","buffer_records"),("signal","example_records")]:
        assert report["before"][group][field] == report["after"][group][field]
    print("OK")
