"""R115. Predict a change of speed exponent in two dry paths of R107."""
import argparse
import csv
from functools import lru_cache
from pathlib import Path

import numpy as np

from research.experiments.route107 import initial, simulate


B1 = tuple(range(12, 112, 11))
GROUPS = {"BiVib": {"pp": B1[:2], "weak": B1[2:5], "mid": B1[5:8], "hard": B1[8:]},
          "Iowa": {"weak": (32,), "mid": (76,), "hard": (116,)},
          "Plath": {"hard": (102,)}}
REGIONS = ((89, 99), (100, 108))
NAMES = ("J", "N", "M", "NM")
CLOCKS = ("H1", "early", "late", "wide")
BANDS = ("A", "all", "air", "mid")
METRICS = ("A0", "A8", "A3", "H", "A0-H", "A8-H", "A3-H")
RATIOS = tuple(f"{b}{w}-H" for b in BANDS for w in (8, 3))
LEGACY = tuple(f"{b}3-W" for b in BANDS)
FIELDS = METRICS + RATIOS[2:] + LEGACY


@lru_cache(maxsize=None)
def speeds(k):
    # engine/parameters/touch.h: hammerSpeeds. For these keys upper == 1.
    # Default dynamics, no soft pedal, integer commands. Use double precision.
    if not 89 <= k <= 108:
        raise ValueError(k)
    touch = np.interp(k, np.arange(21, 118, 12), [1.98,2.01,2.11,2.14,2.35,2.43,2.68,2.57,2.49])
    anchors = np.array([1,32,62,76,106,116,127])
    db = np.array([-3.4,-.55,-2.2,-2.35,1.5,1.85,2.55])
    y = np.log2(.085+5.7*(anchors/127)**touch) + db/6.0206
    sec = np.diff(y)/np.diff(anchors)
    if not np.all(sec > 0):
        raise ArithmeticError("nonpositive slope")
    slope = np.r_[.86*sec[0], 2*sec[:-1]*sec[1:]/(sec[:-1]+sec[1:]), sec[-1]]
    table = np.zeros(128)
    for i, (a,b) in enumerate(zip(anchors,anchors[1:])):
        x = np.arange(b-a+1)/(b-a)
        bend = (1-x)*slope[i]-x*slope[i+1]
        table[a:b+1] = np.exp2(y[i]+(y[i+1]-y[i])*x*x*(3-2*x)+(b-a)*x*(1-x)*bend)
    if not np.all(np.diff(table)>0):
        raise ArithmeticError("speed reversal")
    np.testing.assert_allclose(table[anchors], np.exp2(y), atol=1.e-12, rtol=0)
    return table


def load(root, folder):
    simulate.sources(root)
    rows = list(simulate.recordings())
    expected = {("BiVib", k, v) for k in range(89, 109) for v in B1}
    expected.update(("Plath", k, 102) for k in range(89, 109) if k % 3 != 1)
    expected.update(("Iowa", k, v) for k in (93, 96, 105, 108) for v in (32, 116))
    expected.update(("Iowa", k, 76) for k in (93, 96))
    if len(rows) != len(expected) or {row[:3] for row in rows} != expected:
        raise ValueError("R107 source list changed")
    pairs = sorted((k,v) for _,k,v in expected)
    bank = {}
    for mask in (0,64,72,96):
        with np.load(folder/f"{mask}.npz", allow_pickle=False) as cap:
            if not mask:
                sha, backend = cap["sha"], cap["backend"]
            if (not np.array_equal(cap["pairs"], pairs) or cap["sha"] != sha
                    or cap["backend"] != backend):
                raise ValueError("R107 captures changed")
            bank[mask] = cap["tones"]
            if not np.max(abs(bank[mask])) < .68:
                raise ValueError("invalid or limited data")
    if not np.array_equal(bank[0], bank[64]):
        raise ValueError("limiter active")
    print("R107", sha, backend, len(rows))
    return rows, {p: tuple(bank[m][i] for m in (64,72,96)) for i,p in enumerate(pairs)}


def project(k, v, waves):
    j, no8, no4 = (x.astype(float) for x in waves)
    ratio = speeds(k)[v]/speeds(k)[78]
    n = (j-no8)*(ratio**(1-1.36)-1)
    m = (j-no4)*(ratio**(1-1.18)-1)
    variants = np.stack([j,j+n,j+m,j+n+m])
    if not np.max(abs(variants)) < .68 or (v == 78 and np.any(variants != j)):
        raise ArithmeticError("limiting or changed anchor")
    return variants


def features(x, rate, f, fixed=None):
    y = initial.filter_tone(np.pad(x, ((round(.01*rate),0),(0,0))), rate)
    first, wide = initial.align(y,rate,f) if fixed is None else fixed
    d = round(.002*rate)
    scores = []
    for on in (first, first-d, first+d, wide):
        # Match R107 levels, adding air, mid and the legacy denominator.
        windows = []
        for i in (0,1,5,3,6):
            start, end = initial.WINDOWS[i]
            a, b = (on+round(ms*rate/1000) for ms in (start,end))
            if not 0 <= a < b <= len(y):
                raise ValueError("short recording")
            w = np.hanning(b-a)
            size = 1 << (max(round(rate/20), len(w))-1).bit_length()
            z = np.fft.rfft(y[a:b].T*w, n=size)
            p = np.sum(abs(z)**2,axis=0)/(size*(w@w))
            p[[0,-1]] *= .5
            hz = np.fft.rfftfreq(size,1/rate)
            windows.append([p[(hz>=810)&(hz<=1120)].sum(), p.sum(),
                            p[(hz>=3500)&(hz<=8500)].sum(), p[(hz>=1000)&(hz<=1800)].sum(),
                            p[abs(hz-f)<=max(.12*f,160)].sum()])
        levels = initial.db(np.asarray(windows))
        h = levels[3,4]
        scores.append(np.r_[levels[:3,0],h,levels[:3,0]-h,
                            (levels[1:3,1:4].T-h).ravel(),levels[2,:4]-levels[4,1]])
    if not np.isfinite(scores).all():
        raise ValueError("invalid measurements")
    return np.asarray(scores), (first,wide)


def measure(rows, bank):
    errors, power = {}, {}
    peak = 0
    for name,k,v,path,expected in rows:
        if expected and simulate.field.sha(path) != expected:
            raise ValueError("source mismatch")
        rate, audio = simulate.field.read(path)
        f = 440*2**((k-69)/12)
        target,_ = features(audio,rate,f)
        variants = project(k,v,bank[k,v])
        peak = max(peak, np.max(abs(variants)))
        onset, scores = None, []
        for x in variants:
            score,onset = features(x,simulate.RATE,f,onset)
            scores.append(score)
        errors[name,k,v] = np.stack(scores)-target
        if name == "BiVib":
            power[k,v] = initial.db(np.stack([np.mean(variants[:,i*48:j*48]**2,axis=(1,2))
                                              for i,j in ((0,20),(20,200))],axis=1))
    print("peak", peak, "anchor m/s", min(speeds(k)[78] for k in range(89,109)),
          max(speeds(k)[78] for k in range(89,109)))
    steps = np.diff(np.array([[power[k,v] for v in B1] for k in range(89,109)]),axis=1)
    for i,name in enumerate(NAMES):
        print(name,"reversals", (steps[:,:,i,:]<0).sum(axis=(0,1)),
              "minimum", steps[:,:,i,:].min(axis=(0,1)))
    return errors


def report(errors, out, names=NAMES):
    def write(name, header, rows):
        with (out/name).open("w",newline="",encoding="utf-8") as stream:
            writer = csv.writer(stream,lineterminator="\n")
            writer.writerow(header.split(","))
            for row in rows:
                writer.writerow([f"{x:.8f}" if isinstance(x,float) else x for x in row])

    dynamics, levels = [], []
    for src, groups in GROUPS.items():
        for a,b in REGIONS:
            region = f"{a}-{b}"
            keys = sorted({k for s,k,v in errors if s==src and a<=k<=b})
            for g,vs in groups.items():
                chosen = [k for k in keys if all((src,k,v) in errors for v in vs)]
                if not chosen:
                    continue
                batch = np.array([[errors[src,k,v] for v in vs] for k in chosen])
                flat = batch.reshape((-1,)+batch.shape[2:])
                for metric in RATIOS + LEGACY:
                    t = 3 if metric in LEGACY else 0
                    z = flat[:,:,t,FIELDS.index(metric)]
                    for i,name in enumerate(names):
                        e = z[:,i]
                        mae = abs(e).mean()
                        side = np.maximum(0,-e if g=="weak" else e).mean() if g in ("weak","hard") else 0.
                        levels.append((src,region,g,metric,name,len(e),e.mean(),mae,
                                       mae-abs(z[:,0]).mean(),side))
                if g == "hard":
                    continue
                hard = np.array([[errors[src,k,v] for v in groups["hard"]] for k in chosen])
                delta = hard.mean(axis=1)-batch.mean(axis=1)
                for t,clock in enumerate(CLOCKS):
                    for m,metric in enumerate(METRICS):
                        z = delta[:,:,t,m]
                        for i,name in enumerate(names):
                            e = z[:,i]
                            dynamics.append((src,region,g,clock,metric,name,len(e),e.mean(),abs(e).mean(),
                                             abs(e).mean()-abs(z[:,0]).mean(),int(sum(abs(e)<abs(z[:,0])))))
    write("dynamics.csv","source,keys,from,clock,metric,model,n,bias,mae,change,better",dynamics)
    write("levels.csv","source,keys,group,metric,model,n,bias,mae,change,weak_deficit_or_hard_excess",levels)
    for name in names[1:]:
        primary = [r for r in dynamics if r[:3]==("BiVib","100-108","weak") and r[5]==name
                   and r[4] in ("A8","A3","A8-H","A3-H")]
        if len(primary)!=16:
            raise ValueError("incomplete primary")
        print(name,"primary worst change",max(r[-2] for r in primary),"min better",min(r[-1] for r in primary))
        sides = [(s,r,g,m,value-base[-1]) for s,r,g,m,n,*_,value in levels if n==name and s=="BiVib"
                 and g in ("weak","hard") and m in RATIOS[:2] for base in levels
                 if base[:5]==(s,r,g,m,"J")]
        print(name,"max side change",max(sides,key=lambda x:x[-1]))
        for prefix in ("all","air","mid","A"):
            worst = max((r for r in levels if r[4]==name and r[3].startswith(prefix)),key=lambda r:r[-2])
            print(name,prefix,"max MAE change",*worst[:4],worst[-2])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("captures",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--root",type=Path,default=simulate.ROOT)
    args = ap.parse_args()
    report(measure(*load(args.root,args.captures)),args.output)
