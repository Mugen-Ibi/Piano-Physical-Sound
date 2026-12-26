import csv, json, hashlib, itertools
from pathlib import Path
p=Path("../dynamic")
r=json.loads((p/"result.json").read_text())
f=json.loads((p/"finish.json").read_text())
g=list(itertools.product([44100],range(21,109),[0,1],[.5,1,1.5],[1,8,32,76,102,127]))+list(itertools.product([48000,88200,96000,192000],[21,33,45,50,60,69,72,76,84,96,108],[0,1],[1],[1,76,127]))
for run in f["runs"]:
 a=run["name"]
 for file,v in run['sha256'].items():assert hashlib.sha256((p/file).read_bytes()).hexdigest()==v
 rows=[{k:float(v) for k,v in row.items()} for row in csv.DictReader((p/(a+".csv")).open())]
 assert [tuple(row[k] for k in ('rate','key','soft','bright','vel')) for row in rows]==g
 gates=dict.fromkeys("hammer_error wire_error felt_error work_error step rise".split(),1.e-8)
 gates.update(residual=2.e-5,dx=1.e-12,limited=0)
 bad={k:sum(row[k]>v for row in rows) for k,v in gates.items()}
 assert bad==r["outcomes"][a]["all"]["violations"]
 print(a,bad, 'max felt lost,step,rise,resid,potential,contacts',*[max(row[k] for row in rows) for k in ('felt_error','step','rise','residual','potential','contacts')], 'end>0, active, bounce<=0',sum(row['end']>0 for row in rows),sum(row['last']==row['frames']-1 for row in rows),sum(row['bounce']<=0 for row in rows))
from struct import unpack
for a in ('A0','B0'):
 row=list(csv.DictReader((p/(a+".csv")).open()))[3146]
 with (p/(a+".f64")).open("rb") as file:
  file.seek(3146*1102*8)
  force=unpack("<d",file.read(8))[0]
 dt,mass,v,K,power,alpha,E,C=map(float,[row[k] for k in ("dt","mass","speed","K","power","alpha","initial","min_cs")])
 lo,hi=0.,dt*v
 for _ in range(64):
  gap=(lo+hi)/2
  if K*(500*gap)**power*min(1.9,1+alpha*gap/dt)<force:lo=gap
  else:hi=gap
 assert float(row["min_cs"])-1e-14 <= (dt*v-gap)/force-dt**2/(2*mass) <= float(row["max_cs"])+1e-14
 D=max(.18,min(1.9,1+alpha*gap/dt))
 ratio=(power+1)*D/2**power
 loss=.001*K*(gap*1000)**(power+1)/(power+1)*(1-ratio)/E
 print(a,"row3146 F,delta(m),p,D,ratio,deficit/E",force,gap,power,D,ratio,loss)

