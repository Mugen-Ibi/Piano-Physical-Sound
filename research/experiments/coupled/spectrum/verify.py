"""Independent check on saved binary32 coefficients, no DUT reruns."""
import csv
from collections import Counter
import mpmath as mp

mp.mp.dps = 50
def val(row, name):
    return mp.mpf(float(row[name]))
def rows(name):
    with open(name+".csv",newline="") as f:
        yield from csv.DictReader(f)
def mode(row):
    S=int(row["S"])
    c=[val(row,"c"+str(i)) for i in range(S)]
    s=[val(row,"s"+str(i)) for i in range(S)]
    M=[mp.atan2(y,x)*val(row,"P")/val(row,"a") for x,y in zip(c,s)]
    assert min(M)>0
    r=[x*x+y*y for x,y in zip(c,s)]
    return S,M,r,val(row,"L")

results=list(rows("results"))
raw={(int(x["rate"]),int(x["key"]),int(x["n"])):x
     for x in rows("modes") if int(x["pad"])==0}
assert len(raw)==sum(int(x["partials"]) for x in results if float(x["soft"])==0)
count=Counter()
worst={}
def record(name,v,idx):
    if name not in worst or v>worst[name][0]:
        worst[name]=v,idx
for idx,x in raw.items():
    S,M,r,l=mode(x)
    # For a rank-one perturbation of I, the two nontrivial eigenvalues
    # have product (1-S*l)^2. Compute the gain without subtracting 1.
    if S==1:
        gain=(1-l)**2-1
    else:
        a=l*l*sum((m-n)**2/(m*n) for j,m in enumerate(M) for n in M[:j])
        b=S*l*(2-S*l)-a
        gain=2*a/(b+mp.sqrt(b*b+4*a)) if a else mp.mpf(0)
    count["Lpositive"]+=gain>0
    count["Labove"]+=gain>mp.mpf("1e-13")
    count["normal_modes"]+=S
    record("L_gain",gain,idx)
    record("bound",(1+gain)*max(r)-1,idx)
    record("r2",max(r)-1,idx)
    record("lateral",val(x,"hc")**2+val(x,"hs")**2-1,idx)
    assert 0<=S*l<=1 and (1+gain)*max(r)<1
for x in rows("keys"):
    if float(x["soft"])==0 and float(x["bPickup"]):
        record("secondary",val(x,"bc")**2+val(x,"bs")**2-1,(x["rate"],x["key"],1))
for name,(v,i) in worst.items():
    if name!="L_gain":
        assert v<0
    print(name,mp.nstr(v,20),i)
print(count)
assert count["Labove"]==sum(int(x["L_above"]) for x in results if float(x["soft"])==0)
for rate in [44100,48000,88200,96000,192000]:
    g=[x for x in results if int(x["rate"])==rate and float(x["soft"])==0]
    for test in ["normal","D","L"]:
        row=max(g,key=lambda x:float(x[test+"_gain"]))
        idx=(rate,int(row["key"]),int(row[test+"_n"]))
        S,M,r,l=mode(raw[idx])
        U=mp.matrix(S)
        for i in range(S):
            for j in range(S):
                mix=S*l/M[i]/sum(1/m for m in M) if test=="D" else l
                U[i,j]=mp.sqrt(M[i]/M[j])*(int(i==j)-mix)
                if test!="L":
                    U[i,j]*=mp.sqrt(r[j])
        gain=mp.eigsy(U.T*U,eigvals_only=True)[S-1]-1
        print(idx,test,mp.nstr(gain,20))
        assert abs(gain-val(row,test+"_gain"))<mp.mpf("4e-15")
