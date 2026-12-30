"""R153. Minimal signals and score fragments for comparing interval voicing."""
import argparse
import json
import random
import subprocess
from pathlib import Path

import numpy as np

from research.experiments.listening07.blind import pair, save, RATE
from research.experiments.preroll106.measure import load, frame, MOON
from research.framework.native import Engine, Library, Event, CONTROL, NOTE_OFF, NOTE_ON
from research.framework.render import schedule

N = frame(3.05)


def blocks(*rows):
    seq = []
    for when, keys, speed, hold in rows:
        for k in keys:
            seq.extend([Event.on(frame(when), k, speed), Event.off(frame(when+hold), k)])
    return sorted(seq, key=lambda e:e.frame)


def phrases(control=False):
    return {
        'A4': blocks((.06,[69],93,2.7)),
        'F5': blocks((.06,[77],76,2.7)),
        'octaves': blocks((.05,[74,86],85,1.26),(1.52,[78,90],71,1.35)),
        'twelfths': blocks((.05,[72,91],79,1.26),(1.52,[75,94],73,1.35)),
        'bright': blocks((.06,[62,69,74,78,86],87,2.65)),
        'roll': blocks(*[(.06+.046*i,[k],v,2.42) for i,(k,v) in
                         enumerate(((47,60),(54,54),(62,48),(66,52),(71,74),(78,88)))]),
        'repeats': blocks(*[(.06+.10*i,[71],83,.064) for i in range(15)]),
        'scale': blocks(*[(.06+.15*i,[k],75,.196) for i,k in
                          enumerate((69,71,73,74,76,78,80,81,83,85,86,88,90,92,93))]),
        'identity': blocks((.06,[40,52,59],82,2.52)),
        'anchor': blocks((.06,[77],109 if control else 31,2.60))
    }


def score(cli, name):
    if name==MOON:
        events,_,_=load(cli,name)
        return [Event(f,t,k,v) for _,f,t,k,v in events]
    raw=subprocess.check_output([str(cli),'events',str(Path('examples')/(name+'.piano'))])
    return [Event(frame(s),(NOTE_OFF, NOTE_ON,CONTROL)[kind],key,value)
            for s,kind,key,value in (json.loads(line) for line in raw.splitlines())]


def capture(library,cli,path,control):
    path.mkdir(exist_ok=False,parents=True)
    with Engine(Library(library),RATE,'avx2') as e:
        for name, events in phrases(control).items():
            e.reset()
            np.save(path/(name+'.npy'),schedule(e,N,events))
        for title,starts in [('steps',[2.4]),('echo',[1.8]),(MOON,[12.,29.,76.,203.,385.,402.])]:
            e.reset()
            events=score(cli,title)
            limit=frame(max(starts))+N
            y=schedule(e,limit,[a for a in events if a.frame<limit],chunk=2048)
            assert np.isfinite(y).all() and np.max(abs(y))<1
            for start in starts:
                i=frame(start)
                np.save(path/(title+str(start)+'.npy'),y[i:i+N])


def prepare(x,y,path,seed):
    files=sorted(x.glob('*.npy'))
    rng=random.Random(seed)
    rng.shuffle(files)
    path.mkdir(exist_ok=False)
    order=[False,True]*(len(files)//2)
    rng.shuffle(order)
    table={}
    for i,(source,switch) in enumerate(zip(files,order,strict=True)):
        a,b=[np.load(p/source.name).astype(float) for p in (x,y)]
        # Even a low chord may excite retuned open strings through the board.
        # Use the very same capture on both sides for a true identity check.
        if source.stem=='identity':
            b=a.copy()
        (p,q),gains=pair(a,b)
        tag=f'{i+1:02d}'
        for which,sound in zip('ab',(q,p) if switch else (p,q)):
            save(path/(tag+which+'.wav'),sound)
        table[tag]=dict(case=source.stem,second='a' if switch else 'b',gains=gains,
                        residual=float(np.mean((a-b)**2)/np.mean(a*a)))
    (path.parent/(path.name+'-answers.json')).write_text(json.dumps(table,indent=2),encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_subparsers(dest='command',required=True)
    a=action.add_parser('render')
    for n in ('library','cli','destination'):
        a.add_argument(n,type=Path)
    a.add_argument('--control',action='store_true')
    b=action.add_parser('pair')
    for n in ('first','second','destination'):
        b.add_argument(n,type=Path)
    b.add_argument('--seed',type=int,required=True)
    args=parser.parse_args()
    if args.command=='render':
        capture(args.library,args.cli,args.destination,args.control)
    else:
        prepare(args.first,args.second,args.destination,args.seed)
