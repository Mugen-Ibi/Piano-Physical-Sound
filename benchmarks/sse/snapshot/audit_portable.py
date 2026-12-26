"""Replay both unmodified analyses from the portable tree, never launching an executable."""
from pathlib import Path
import json,hashlib,sys
root=Path(__file__).resolve().parent
lab=root/'artifacts/rd07/r39'
def check(ok,msg):
    if not ok: raise ValueError(msg)
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p): return json.loads(p.read_bytes())
for f,d in read(root/'SHA256.json').items(): check(digest(root/f)==d,f)
sys.path.insert(0,str(lab))
import formal as f
ready=read(lab/'ready.json')
for rel,expected in ready['inputs'].items():
    if (root/rel).is_file(): check(digest(root/rel)==expected,rel)
for name in f.cases:
    check(f.encoded(name)==f.score(name).read_bytes(),name)
def compare_only(p,record):
    check(record==read(p),p)
    print('verified',p.parent.name,record['scores'],record['selected'])
f.ledger.write_new=compare_only
for stage in ['screen','shared']:
    folder=lab/('trial-'+stage)
    plan=read(folder/'plan.json')
    check(plan['seed']==(3901 if stage=='screen' else 3919) and plan['stage']==stage,'stage')
    check(plan['cases']=={k:list(v) for k,v in f.cases.items()},'cases')
    f.report(folder)
