"""Analysis only. Construct artificial integers, no model execution or timer access."""
from unittest.mock import patch
import tempfile
import run as r
from pathlib import Path
import itertools,json
def check():
    jobs=r.schedule('main',3401,list(r.labels),6)
    for case in r.suites['main']:
        assert set(tuple(j['order']) for j in jobs if j['name']==case)==set(itertools.permutations(r.labels))
    for i in range(0,len(jobs),2):
        assert jobs[i]['order']==jobs[i+1]['order'][::-1]
    assert len(r.schedule('guard',3419,['base','multi'],6))==30
    with tempfile.TemporaryDirectory(dir=r.HERE) as tmp,patch.object(r,'HERE',Path(tmp)),patch.object(r,'ready',lambda:{name:'mock' for name in r.cases}):
        out=r.directory('mock')
        out.mkdir()
        lock=r.HERE/'ready.json'
        r.ledger.write_new(lock,{})
        r.ledger.write_new(out/'plan.json',dict(jobs=jobs,count=3,ready=r.ledger.digest(lock)))
        with (out/'raw.jsonl').open('x') as f:
            for i,j in enumerate(jobs):
                for label in j['order']:
                    x=dict(base=170,multi=153,all=187)[label]
                    print(json.dumps(dict(label=label,job=i,sha='mock',hz=1000000,ticks=[[x]*193]*3)),file=f)
        r.ledger.write_new(out/'done.json',dict(plan=r.ledger.digest(out/'plan.json'),raw=r.ledger.digest(out/'raw.jsonl')))
        r.report('mock')
        results=json.loads((out/'report.json').read_bytes())['data']
        assert len(results)==36
        for row in results:
            assert row['multi']['quartiles']==[-10.0]*3
            assert row['all']['quartiles']==[10.0]*3
            assert row['multi']['late']==0
            if row['metric']=='combined':
                n=12 if row['heat']=='warm' else 6
                assert row['base']['late']==row['base']['us']['n']==n
            else:
                assert row['base']['late']==0
    print('mock analysis passed')
if __name__=='__main__': check()
