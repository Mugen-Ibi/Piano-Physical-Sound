import os

for s in ["OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"]:
    os.environ[s] = "1"
import json
from model import work, modes, verify, common
import numpy as np, ctypes as ct
from concurrent.futures import ThreadPoolExecutor
from research.framework.render import Batch, schedule
from research.experiments.velocity.observations import fs, items, measure


def one(data):
    a, path, t, events = data
    a["sha"] = fs.sha(path)
    if "expected" in a:
        assert a.pop("expected") == a["sha"]
    r, x = fs.read(path, seconds=3)
    a["real"] = measure(x, r, t, aux=True)
    frames = round((t + 0.62) * 48000)
    events = [e for e in events if e.frame < frames]

    def run(batch):
        engine = batch.instance()
        engine.reset()
        return schedule(engine, frames, events)

    base = run(baseline)
    for i, name in enumerate(modes):
        start(i)
        z = run(probe)
        if i == 0:
            assert np.array_equal(z.view("u4"), base.view("u4")), a["id"]
            # Match B1's full three-second detector even on late maxima.
            if not t:
                eng = baseline.instance()
                tail = schedule(eng, 144000 - frames, [])
                assert np.array_equal(tail.view("u4"), schedule(probe.instance(), 144000 - frames, []).view("u4"))
                z = np.concatenate((z, tail))
        h = measure(z.astype(float), 48000, t, None if not i else a["B"]["start"], not i)
        speed, hard, j, j2 = [read(k) for k in range(4)]
        assert min(speed, hard, j, j2) > 0
        h.update(speed=speed, hard=hard, impulse=j / 48000, duration=j * j / j2 / 48)
        a[name] = h
    return a


def default(x):
    return x.tolist() if isinstance(x, np.ndarray) else float(x)


if __name__ == "__main__":
    baseline = Batch(verify("baseline"), backend="avx2")
    probe = Batch(verify("probe"), backend="avx2")
    lib = ct.CDLL(str(verify("probe")))
    start = lib.dyn37_start
    start.argtypes = [ct.c_int]
    start.restype = None
    read = lib.dyn37_read
    read.argtypes = [ct.c_int]
    read.restype = ct.c_double
    cases = list(items())
    assert len(cases) == 970
    with (work / "rows.jsonl").open("x") as stream, ThreadPoolExecutor(2) as pool:
        for i, a in enumerate(pool.map(one, cases)):
            print(json.dumps(a, default=default, allow_nan=False), file=stream, flush=True)
            if i % 100 == 0:
                print(i + 1, flush=True)
