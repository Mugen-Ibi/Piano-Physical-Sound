"""Independent R32 audit. Reads only frozen scripts and numerical reports. No renders."""
import json, hashlib
from pathlib import Path
from statistics import median, fmean
from math import isclose
import argparse


def audit(p, output):
    root = Path(__file__).resolve().parents[2]
    def read(f):
        return json.loads(f.read_bytes())
    def sha(f):
        return hashlib.sha256(f.read_bytes()).hexdigest()
    r,v,c,d=map(read,[p/'review.json',p/'validation.json',p/'combined.json',root/'research/measurements/rd07/r32-dev.json'])
    assert v==r['validation'] and c['results']==r['combined']
    assert d['protocol']==v['protocol']==c['protocol']==sha(root/'docs/rd07/trim-plan.md')
    assert d['comparator']==v['comparator']==c['comparator']==sha(root/'research/experiments/trim_metrics.py')
    assert r['review']==sha(root/'research/experiments/trim_review.py')
    data={}
    for tag,meta in {**d['runs'],**v['runs']}.items():
        split,t=tag.split('-')
        assert split in ('dev','check','b1')
        file=root/'artifacts/experiments'/('R32-field-'+tag)/'output/field.json'
        assert sha(file)==meta['output']
        report=read(file)
        assert report['split']==split and report['engine']==meta['engine']
        tab={(x['instrument'],x['key'],x['velocity']):x for x in report['rows']}
        assert len(tab)==meta['rows']==len(report['rows'])
        data[split,t]=tab
    for (s,t),tab in data.items():
        ref=data[s,'base']
        assert tab.keys()==ref.keys()
        for key,row in tab.items():
            assert all(row[x]==ref[key][x] for x in ['source','ref_onset','background_dbfs','ref_dbfs','ref_db'])
            if t=='smooth' and key[1] not in (91,92,104,105):
                assert row==ref[key]
    def delta(x,m='level',g=0):
        return abs(x[1]['delta'][m]-g)-abs(x[0]['delta'][m]-g)
    def diag(tab,g):
        return fmean(delta(x,g=g) for x in tab.values())
    def check(x,y):
        assert isclose(x,y,abs_tol=1e-10),(x,y)
    def subset(tab,lo,hi):
        return {k:x for k,x in tab.items() if lo<=k[0]<=hi}
    def neighbor(tab,local):
        result=[]
        for k,u in tab:
            if local and not (90<=k<=93 or 103<=k<=106): continue
            if (k-1,u) not in tab or (k+1,u) not in tab:continue
            a,b=[abs(sum(w*tab[k+j,u][side]['delta']['level'] for j,w in [(-1,-.5),(0,1),(1,-.5)])) for side in (0,1)]
            result.append(b-a)
        return result
    out={}
    for name,table,splits in [('dev',d,['dev']),('validation',v,['check','b1']),('combined',c,['dev','check','b1'])]:
        out[name]={}
        for t,pianos in table['results'].items():
            if t not in ('smooth','log','simple'): continue
            out[name][t]={}
            for piano,q in pianos.items():
                tab={(k,u):(x,data[s,t][n,k,u]) for s in splits for (n,k,u),x in data[s,'base'].items() if n==piano}
                assert len(tab)==q['full']['n']
                g=median(x[0]['delta']['level'] for x in tab.values())
                check(g,q['gain'])
                local=t=='smooth'
                keep={k:x for k,x in tab.items() if not local or k[0] in (91,92,104,105)}
                for scope,group in [('full',tab),('affected',keep)]:
                    if not group: continue
                    for m in ('level','mean_erb_mae','late'):
                        value=fmean(delta(x,m,g if m=='level' else 0) for x in group.values())
                        check(value,q[scope][m]['change'])
                for region,lo,hi in [('low',21,47),('mid',48,78),('high',79,108)]:
                    group=subset(tab,lo,hi)
                    assert len(set(k for k,u in group))==q['regions'][region]['keys']
                    if group:check(diag(group,g),q['regions'][region]['level']['change'])
                neighbors=neighbor(tab,local)
                if neighbors:
                    check(fmean(neighbors),q['neighbor']['change'])
                    assert len(neighbors)==q['neighbor']['n']
                else: assert q['neighbor'] is None
                if not keep:continue
                keys=sorted(set(k for k,u in keep))
                per_key={k:diag(subset(keep,k,k),g) for k in keys}
                group=out[name][t][piano]=dict(gain=g,n=len(keep),level=diag(keep,g),equal_keys=fmean(per_key.values()),
                    per_key=per_key,changed_onset=sum(a['synth_onset']!=b['synth_onset'] for a,b in keep.values()))
                if name=='validation' and piano in d['results'][t]:
                    group['dev_gain_sensitivity']=diag(keep,d['results'][t][piano]['gain'])
                if piano=='BiVib' and t=='log':
                    group['per_velocity']={u:diag({k:x for k,x in keep.items() if k[1]==u},g) for u in sorted(set(u for k,u in keep))}
                    group['octaves']={lo:diag(subset(keep,lo,lo+11),g) for lo in range(21,109,12)}
                    group['without_high']=diag(subset(keep,21,78),g)
                    group['without_93_104']=diag({k:x for k,x in keep.items() if not 93<=k[0]<=104},g)
                    group['signed_shift']=fmean(b['delta']['level']-a['delta']['level'] for a,b in keep.values())
    out['selection']={t:fmean(q['level'] for q in out['dev'][t].values()) for t in ('log','simple')}
    assert min(out['selection'],key=out['selection'].get)==r['selected']==d['selected']
    for s in ('dev','check'):
        mp=read(p/f'maps-{s}-cmp.json')['result']['results']
        out['chord-'+s]={k:{m:g['all'][m] for m in ('clear_860','envelope_mae','spectrum_mae') if m in g['all']} for k,g in mp.items() if k.startswith('chord')}
        pd=read(p/f'paired-{s}-cmp.json')['result']
        vals=[(q[2],u,w,label,metric) for u,ws in pd.items() for w,groups in ws.items() for label,g in groups.items() for metric,q in g['mae'].items()]
        out['paired-'+s]=[min(vals),max(vals)]
    print(json.dumps(out['selection']))
    for t,ps in out['validation'].items():
        for piano,a in ps.items():
            print(t,piano,{k:v for k,v in a.items() if k!='per_key' or t=='smooth'})
    for k,g in out.items():
        if k.startswith('chord'):print(k,{z:a.get('clear_860') for z,a in g.items()})
        if k.startswith('paired'):print(k,g)
    with output.open('x',encoding='utf-8') as dest:
        dest.write(json.dumps(out,indent=2)+'\n')


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    audit(args.reports, args.output)
