import json
from hashlib import sha256
from models import v, work
import numpy as np

rows = [json.loads(x) for x in (work / "rows.jsonl").read_text().splitlines()]
assert [sum(a["style"] == k for a in rows) for k in ("NO", "ST", "RE")] == [90, 90, 28]
sources = ["real", "B", "W", "F"]


def med(v):
    return np.round(np.median(v, axis=0), 4).tolist()


def vals(a, k):
    return np.array([a[s][k] for s in sources])


def stats(v):
    d = v[:, 1:] - v[:, :1]
    if v.ndim == 3:
        return [len(v), med(np.abs(d).mean(2))]
    return [
        len(v),
        med(v),
        med(d),
        med(abs(d)),
        (d > 0).sum(0).tolist(),
        (abs(d[:, 1:]) < abs(d[:, :1])).sum(0).tolist(),
    ]


def summary(group, fields):
    ans = {}
    for k in fields.split():
        v = np.array([vals(a, k) for a in group if k in a["real"]])
        if v.size:
            ans[k] = stats(v)
            if k == "ms":
                ans["q25q75"] = np.percentile(v, [25, 75], axis=0).tolist()
                ans["90ms"] = (v == 90).sum(0).tolist()
    return ans


def match(left, right, fields, by):
    pairs = [(a, b) for a in left for b in right if all(a[k] == b[k] for k in by)]
    if not pairs:
        return {}
    assert len(set(a["id"] for a, b in pairs)) == len(pairs)
    out = {k: stats(np.array([vals(a, k) - vals(b, k) for a, b in pairs])) for k in fields.split()}
    out["keys"] = [a["key"] for a, b in pairs]
    return out


def worst(g, k):
    def err(a):
        v = vals(a, k)
        return np.abs(v[1:] - v[0]).reshape(3, -1).mean(1)

    def diff(a):
        return err(a)[1] - err(a)[0]

    a = max(g, key=diff)
    return [a["id"], err(a).round(4).tolist(), round(float(diff(a)), 4)]


def digest(k):
    return sha256("".join(a[k] for a in rows).encode()).hexdigest()


out = dict(
    hashes={k: digest(k) for k in ("mid", "wav", "hashB", "hashW", "hashF")},
    stability={
        s: [max(a[s][k] for a in rows) for k in ("peak", "jump")]
        + [sum(a[s][k] for a in rows) for k in ("over", "same")]
        for s in "BWF"
    },
)


def spread(g, k):
    arr = [x for a in g for x in a[k]]
    return np.round(np.percentile(arr, [0, 50, 100]), 3).tolist()


for style in ("NO", "ST", "RE"):
    g = [a for a in rows if a["style"] == style]
    h = [a for a in g if a["key"] >= 72]
    book = out[style] = dict(
        n=len(g),
        high=len(h),
        sameWF=sum(a["hashW"] == a["hashF"] for a in h),
        hold=spread(h, "hold"),
        travel=spread(h, "travel"),
        caught=np.sum([a["catch"] for a in h], 0).tolist(),
        worst={
            k: worst(h, k) for k in ["key_curve", "rel", "low"] + (["rise", "gap"] if style == "RE" else [])
        },
    )
    for name, z in [
        ("all", g),
        ("dry", [a for a in g if not a["ped"]]),
        ("high", h),
        ("dryBelow89", [a for a in g if a["key"] < 89 and not a["ped"]]),
        ("dry72to88", [a for a in h if a["key"] < 89 and not a["ped"]]),
        ("dryMF", [a for a in g if not a["ped"] and a["dyn"] != "P"]),
    ]:
        book[name] = summary(
            z,
            "key_curve low rail frame low_peak_ms rise pre post gap lowfirst lowlast framefirst framelast airfirst airlast rel abs ms msMidi relMidi",
        )
    for name, test in [
        ("72-88", lambda a: a["key"] < 89),
        ("89+", lambda a: a["key"] >= 89),
        ("ped0", lambda a: not a["ped"]),
        ("ped1", lambda a: a["ped"]),
        *[(d, lambda a, d=d: a["dyn"] == d) for d in "PMF"],
    ]:
        z = [a for a in h if test(a)]
        book[name] = summary(z, "rel ms abs relMidi low key_curve rise gap")
    book["PF"] = match(
        [a for a in h if a["dyn"] == "P"],
        [a for a in h if a["dyn"] == "F"],
        "early abs rel absMidi relMidi",
        ["key", "ped"],
    )
h = [a for a in rows if a["key"] >= 72]
out["shortMinusLong"] = match(
    [a for a in h if a["style"] == "ST"],
    [a for a in h if a["style"] == "NO"],
    "early abs rel low",
    ["key", "ped", "velocity"],
)

# Exploratory diagnostics added after the primary comparison.
st = [a for a in h if a["style"] == "ST"]
no = [a for a in h if a["style"] == "NO"]
by = ["key", "ped", "dyn"]
out["shortCategory"] = match(st, no, "early abs rel low", by)
out["shortVelocityDelta"] = [
    a["velocity"] - b["velocity"] for a in st for b in no if all(a[k] == b[k] for k in by)
]
for name, keep in [
    ("dry", lambda a: not a["ped"]),
    ("ped", lambda a: a["ped"]),
    ("below89", lambda a: a["key"] < 89),
    ("above88", lambda a: a["key"] >= 89),
]:
    out["PF" + name] = match(
        [a for a in no if a["dyn"] == "P" and keep(a)],
        [a for a in no if a["dyn"] == "F"],
        "abs rel",
        ["key", "ped"],
    )
for caught in (0, 1):
    g = [a for a in h if a["style"] == "RE" and a["catch"][0] == caught]
    out["caught" + str(caught)] = summary(g, "rise lowlast")
for tag in "BWF":
    out["hashes"][tag] = sha256(v.verify(work / tag).read_bytes()).hexdigest()
out["freeze"] = json.loads((work / "freeze.json").read_bytes())
(work / "summary.json").write_text(json.dumps(out, separators=(",", ":"), allow_nan=False))
