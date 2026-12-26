import csv,itertools
from pathlib import Path
for label,g in itertools.groupby(csv.DictReader(Path("replay.csv").open()),lambda s:s["id"]):
 r=[{k:float(v) for k,v in a.items() if k!="id"} for a in g]
 data=list(csv.DictReader(Path("../dynamic",label+".csv").open()))
 print(label,len(r),"ticks",int(sum(a['frames'] for a in r)), "max_abs", {k:float("%.5g"%max(abs(a[k]) for a in r)) for k in r[0] if k not in ("row","frames","worst_felt","nfelt","nstep","nrise")})
 for k in ("felt_error","step","rise"):
  n={"felt_error":"nfelt","step":"nstep","rise":"nrise"}[k]
  errs=[(a[k],float(data[int(a['row'])][k])) for a in r]
  print(k,"trials",sum(a[n]>0 for a in r),"ticks",int(sum(a[n] for a in r)),"mismatch",sum((i>1e-8)!=(j>1e-8) for i,j in errs),"max_diff",max(abs(i-j) for i,j in errs))
 a=max(r,key=lambda a:a["felt_error"])
 print("worst_felt",a["worst_felt"],list(data[int(a['row'])].values())[:5])
