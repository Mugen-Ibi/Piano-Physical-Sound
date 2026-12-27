"""R37d signal measurements. Known MAPS development keys and B1 only."""
from hashlib import sha256

import numpy as np

from research.experiments.release import common
from research.framework.render import Event

# common selects this checkout's tools.
import maps_study as m, field_study as fs, cohort_report as cohort


def items():
    if not __debug__:
        raise RuntimeError("Enable the recording and MIDI assertions")
    paths = sorted(common.BASELINE.glob("MAPS_ISOL_NO_*.wav"))
    common.require(len(paths) == 90 and all(common.identify(p)[1] == "NO" for p in paths), "Bad development set")
    for p in paths:
        q, _, mid, performance = common.event(p)
        path = common.REFERENCE / p.name
        t, end, k, velocity = performance.notes[0]
        assert k == int(q[4]) and m.partition([k]) == "dev" and end - t > 1
        yield (
            dict(set="maps", key=k, v=velocity, dyn=q[2], ped=int(q[3]), id=p.stem, mid=sha256(mid).hexdigest()),
            path,
            t,
            m.parse(mid, timeline=True)[1],
        )
    files, _ = cohort.archive_index(fs.ROOT / "build-rd-ref/bivib")
    assert (
        cohort.ordered([a["sha256"] for a in files])
        == "7878a7b041032092e8244d4e5966f505ba6b8e41b4db3696feff23a8470a4569"
    )
    hashes = {(a["key"], a["velocity"]): a["sha256"] for a in files}
    for _, k, velocity, path, _ in fs.entries("b1"):
        yield (
            dict(set="b1", key=k, v=velocity, id=path.stem, expected=hashes[k, velocity]),
            path,
            0,
            [Event.on(0, k, velocity)],
        )


def measure(x, r, t, offset=None, aux=False):
    y = common.highpass(r, x)
    assert np.isfinite(y).all()

    def w(s, d):
        return y[round(s * r) : round(s * r) + round(d * r)]

    def level(z):
        return fs.db((z * z).mean())

    p = abs(y).max(1)

    def onset(q):
        return np.argmax(p >= q * p.max()) / r

    if offset is None:
        if t:
            z = w(t - 0.1, 0.34)
            width = round(r * 0.002)
            e = (z[: len(z) // width * width] ** 2).reshape(-1, width * 2).mean(1)
            ix = np.flatnonzero(e > max(0.004 * e.max(), 10 * m.power(w(0.11, 0.21))))
            offset = t - 0.1 + ix[0] * width / r if len(ix) else t
        else:
            offset = onset(0.12)

    def spec(a):
        z = w(a + 0.02, 0.18)
        assert len(z) == round(0.18 * r)
        erb, b, c = fs.frame(z, r)
        return dict(
            level=level(z), bright=fs.db(b[5:, :2].sum()), center=np.log2(c), erb=np.maximum(-55, fs.db(erb))
        )

    out = spec(offset)
    out.update(
        start=offset,
        attack=level(w(offset, 0.02)) - out["level"],
        late=level(w(offset + 0.22, 0.18)),
        crest=20 * np.log10(p.max()) - out["level"],
        peak=abs(x).max(),
        own=(onset(0.12) - t) * 1000,
    )
    if aux:
        alt = spec(onset(0.12 if t else 0.06))
        out.update(alt=alt["level"], altBright=alt["bright"])
        bg = w(0.11, 0.21) if t else w(offset - 0.08, 0.06) if offset >= 0.08 else None
        out["bg"] = level(bg) if bg is not None else None
        if bg is not None:
            _, b, _ = fs.frame(bg, r)
            out["bgHi"] = out["bg"] + fs.db(b[5:, :2].sum())
    return out
