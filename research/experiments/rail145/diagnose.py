"""Post hoc output diagnostics for R144. Does not change the predeclared gates."""
import numpy as np

from compare import Engine, Event, TARGET, Trial, band, db, inputs, rms, save

RATE = 48000
sample = lambda ms: 48*ms


def energy(x, low, high):
    """Hann-windowed stereo band power, normalized to mean square."""
    w = np.hanning(len(x))
    hz = np.fft.rfftfreq(len(x), 1/RATE)
    fft = np.fft.rfft(x*w[:,None], axis=0)
    scale = np.full(len(hz), 2.)
    scale[0] = scale[-1] = 1.
    mask = (hz >= low) & (hz < high)
    return float(np.sum((np.abs(fft[mask])**2)*scale[mask,None])/(2*len(x)*(w@w)))


def diagnose(engines, t, room):
    events, stop, up = t.events(sample)
    def render(engine):
        engine.set_parameters(room=room, resonance=t.resonance)
        engine.reset()
        out = engine.render(sample(up), [e for e in events if e.frame < sample(up)]).astype(float)
        if not np.isfinite(out).all() or np.max(np.abs(out)) > 1.0001:
            raise ArithmeticError(t)
        return out

    x, y = map(render, engines)
    a, b = (v[sample(stop+120):sample(stop+300)] for v in (x, y))
    k = t.keys[0]
    result = dict(key=k, room=room, resonance=t.resonance, cc67=t.soft, cc64=t.pedal,
                  identical_pre_up=np.array_equal(x,y),
                  delta_db=db(rms(b), rms(a)), fundamental_db=db(band(b,RATE,k),band(a,RATE,k)),
                  residual_dbfs=db(rms(b-a)), residual_db=db(rms(b-a),rms(a)))
    for label, lo, hi in (("low",0,300),("mid",300,1100),("upper",1100,24001)):
        for ver, out in (("J",a), ("F",b), ("diff",b-a)):
            result[f"{label}_{ver}_dbfs"] = db(np.sqrt(energy(out,lo,hi)))
    if t.pedal == 0:
        later = [Event.cc(0, cc, 0) for cc in (64,66,67)]
        for ver, engine in zip(("J","F"), engines):
            tail = engine.render(sample(300), later).astype(float)
            if not np.isfinite(tail).all() or np.max(np.abs(tail)) > 1.0001:
                raise ArithmeticError(t)
            result[f"late_{ver}_dbfs"] = db(rms(tail[sample(120):]))
    return result


def catch(engines, k, offset):
    """Depress the sustain pedal shortly before or after key-up. No thresholds added after observation."""
    trial = Trial((k,))
    events, stop, up = trial.events(sample)
    seq = [e for e in events if e.frame < sample(up)]
    if offset is not None:
        seq.append(Event.cc(sample(stop+offset),64,127))
    seq.sort(key=lambda e: e.frame)

    def play(engine):
        engine.set_parameters(room=1, resonance=1)
        engine.reset()
        first = engine.render(sample(up), seq)
        last = engine.render(sample(600), [Event.cc(0,64,0)])
        out = np.concatenate([first,last]).astype(float)
        if not np.isfinite(out).all() or np.max(np.abs(out)) > 1.0001:
            raise ArithmeticError(offset)
        return out

    x,y=map(play,engines)
    def ratio(base):
        sl = slice(sample(base+120),sample(base+300))
        return db(rms(y[sl]),rms(x[sl]))
    def jump(z):
        return np.max(np.abs(np.diff(z[sample(up)-1:sample(up+45)],axis=0)))
    return dict(key=k,offset_ms="none" if offset is None else offset,
                tail_db=ratio(stop),cleared_db=ratio(up),
                step_J=float(jump(x)),step_F=float(jump(y)))


if __name__ == "__main__":
    out, libs = inputs(__doc__)
    rows = []
    with Engine(libs[0],RATE,"avx2") as a, Engine(libs[1],RATE,"avx2") as b:
        for k in TARGET:
            for soft in (0,127):
                for room in (1,0):
                    for pedal in (0,64,127):
                        rows.append(diagnose((a,b), Trial((k,),soft=soft,pedal=pedal), room))
        for k in (21,33,45,48,58,59,60,61,72,84,88,92,93,96,108):
            for resonance in (1,0):
                rows.append(diagnose((a,b), Trial((k,),resonance=resonance),1))
        timings = [catch((a,b),k,ms) for k in TARGET for ms in (-100,-5,0,8,16,30,55,None)]
    save(out / "bands.csv", rows)
    save(out / "catch.csv", timings)
