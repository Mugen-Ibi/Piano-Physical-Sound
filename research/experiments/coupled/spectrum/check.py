"""Run in the output directory after spectrum.exe. Requires NumPy."""
import csv
from itertools import groupby
import numpy as np


def read(name):
    a = np.genfromtxt(name + ".csv", names=True, delimiter=",")
    assert all(np.isfinite(a[c]).all() for c in a.dtype.names)
    return {(int(r), int(k)): np.array(list(g), dtype=a.dtype)
            for (r, k), g in groupby(a, lambda row: (row["rate"], row["key"]))}


def seed(n, j):
    return ((17*n+13*j) % 31-15)/16


def top(t):
    return np.linalg.eigvalsh(t.swapaxes(-1, -2) @ t)[:, -1]


def evaluate(rate, key, full, strikes):
    S = int(full["S"][0])
    assert 1 <= S <= 3 and (strikes["S"] == S).all()
    assert np.all(strikes["soft"] == np.array([0,.15,.5,.75,1], np.float32))
    pad = full["pad"] != 0
    assert all((full[col][pad] == 0).all() for col in
               "a P H L c0 s0 c1 s1 c2 s2 hc hs".split())
    m = full[~pad]
    assert np.array_equal(m["n"], np.arange(1, len(m)+1))
    k = strikes[0]
    has_b = k["bPickup"] != 0
    assert has_b == (k["bP"] != 0), (rate, key, "secondary gating")
    def wires(prefix):
        return np.stack([m[prefix+str(j)] for j in range(S)], axis=1)
    # One row per partial, columns normal, lateral and optional secondary.
    # Secondary only occurs in the first row.
    first = m["n"] == 1
    c = np.c_[wires("c"), m["hc"], first*k["bc"]]
    s = np.c_[wires("s"), m["hs"], first*k["bs"]]
    P = np.c_[np.tile(m["P"][:, None], (1,S)), m["H"], first*k["bP"]]
    a = m["a"][:, None]
    active = np.ones_like(P, dtype=bool)
    active[:, -1] = first & has_b
    zero = active & (P == 0) & (a == 0)
    valid = active & ~zero
    th = np.arctan2(s, c)
    mass = np.divide(th*P, a, out=np.ones_like(P), where=valid & (a != 0))
    bad = valid & ((a == 0) | (th <= 0) | (mass <= 0) | ~np.isfinite(mass))
    if bad.any():
        raise ValueError((rate, key, "nonpositive or undefined mass", np.argwhere(bad)))
    r = np.hypot(c, s)
    ideal = np.c_[np.tile(m["r0"][:, None], (1,S)), m["rh"], first*k["rb"]]
    M = mass[:, :S]
    L = np.eye(S)[None,:,:]-m["L"][:,None,None]
    J = L*np.sqrt(M[:,:,None]/M[:,None,:])
    T = J*r[:,None,:S]
    # Half-step velocity damping with mass-orthogonal common projection.
    inv = 1/M
    Lm = np.eye(S)[None,:,:]-S*m["L"][:,None,None]*(
        inv/inv.sum(axis=1, keepdims=True))[:,:,None]
    Tm = Lm*np.sqrt(M[:,:,None]/M[:,None,:])*r[:,None,:S]
    H2 = r[:,S]**2
    vals = dict(L=top(J), normal=top(T), D=top(Tm), lateral=H2,
                secondary=r[:,S+1]**2)
    base = dict(rate=rate, key=key, S=S, partials=len(m), padding=int(pad.sum()),
                zero=int(zero.sum()), secondary=int(has_b), mass_min=mass[valid].min(),
                mass_max=mass[valid].max(), spread=(M.max(1)/M.min(1)-1).max(),
                radius_error=np.abs(r-ideal)[valid].max(),
                radius_gain=(r[valid]-1).max(), ideal_gain=(ideal[valid]-1).max(),
                rounded_above=int(((r>1) & (ideal<=1) & valid).sum()))
    for name, v in vals.items():
        base[name+"_gain"] = v.max()-1 if name!="secondary" or has_b else ""
        base[name+"_n"] = int(v.argmax()+1) if name!="secondary" or has_b else ""
        base[name+"_above"] = int((v>1+1e-13).sum())
    x = np.c_[seed(m["n"][:,None],np.arange(S)),seed(m["n"],3),first*seed(1,4)]
    for b in strikes:
        w = np.array([b["w"+str(j)] for j in range(S)]+[1,1])
        assert (w>=0).all() and abs(w[:S].sum()-S)<1e-6
        p = P*w
        B = np.divide(w*a, th, out=np.zeros_like(P), where=valid)
        # A=LR and x component of (I-A)B at d=1.
        G = (1-c)*B
        G[:,:S] += m["L"][:,None]*(c[:,:S]*B[:,:S]).sum(1,keepdims=True)
        G0 = 2*np.sin(th/2)**2*B
        ca, cb = (p*G).sum(), (p*G0).sum()
        yp = (p*x).sum()
        def rel(diff):
            return np.max(np.abs(diff)/np.where(p!=0, np.abs(p), 1))
        # Unit force at the original floating point impulse multiplication.
        wf = (a.astype(np.float32)*w.astype(np.float32)).astype(float)
        Bf = np.divide(wf, th, out=np.zeros_like(P), where=valid)
        assert np.all(p[~valid]==0) and ca>=0 and cb>=0
        yield dict(base, soft=b["soft"], w0=w[0], w1=b["w1"], w2=b["w2"],
                   weight_zero=int((w[:S]==0).sum()), norm_err=abs(w[:S]@w[:S]-b["norm"]),
                   ports=int((p!=0).sum()), reciprocal=rel(mass*B-p),
                   reciprocal_f32=rel(mass*Bf-p), y_abs=abs(yp-b["y"]),
                   y_scaled=abs(yp-b["y"])/np.abs(p*x).sum(),
                   CsA=ca, CsB=cb, Ch=b["h"]**2/(2*b["mh"]),
                   excess_ratio=ca/cb-1, offwire=np.abs(G[(p==0)&valid]).sum())


if __name__ == "__main__":
    modes, keys = read("modes"), read("keys")
    assert modes.keys() == keys.keys() == {(r,k) for k in range(21,109)
                                         for r in (44100,48000,88200,96000,192000)}
    rows = [row for pair in keys for row in evaluate(*pair,modes[pair],keys[pair])]
    assert len(rows)==2200
    with open("results.csv","x",newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)
    for col in ("normal_gain","lateral_gain","secondary_gain","L_gain","D_gain",
                "radius_error","reciprocal_f32","y_scaled","excess_ratio","offwire"):
        t=max((v for v in rows if v[col]!=""),key=lambda v:v[col])
        print(col,t[col],t["rate"],t["key"],t["soft"],t.get(col.replace("_gain","_n"),"") if col.endswith("_gain") else "")
