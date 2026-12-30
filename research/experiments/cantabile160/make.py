import re
import sys
from bisect import bisect_right
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from types import SimpleNamespace

root = Path.cwd()
raw = (root / "examples/moonlight-iii.piano").read_bytes()
assert (
    sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    == "1a1aaab58501a4e790db9e20bd9a04487bf5eae42db72451e32e666a2685f775"
)
rows = raw.decode("utf8").splitlines(keepends=True)


def beat(pos):
    bar, q = pos.split(":")
    return (int(bar) - 1) * 4 + float(q) - 1


tempo = {
    beat(pos): float(q)
    for line in rows
    if line.startswith("tempo ")
    for _, pos, q in [line.split()]
}
times = [0.0]
for b in range(1069):
    if b in tempo:
        step = 60 / tempo[b]
    times.append(times[-1] + step)


def sec(b):
    i = int(b)
    return times[i] + (b - i) * (times[i + 1] - times[i])


pedal = {0.0: 0}
notes = []
for idx, line in enumerate(rows):
    if line.startswith("# m."):
        m = int(line.split(".")[1].split()[0])
    if line.startswith("sweep pedal "):
        _, _, a, b, lo, hi = line.split()
        a, b, lo, hi = beat(a), beat(b), int(lo), int(hi)
        steps = max(2, min(192, ceil((b - a) * 96)))
        prev = pedal[sec(a)] = lo
        for i in range(1, steps):
            x = i / steps
            v = floor(lo + x * x * (3 - 2 * x) * (hi - lo) + 0.5)
            if v != prev and v != hi:
                pedal[sec(a + x * (b - a))] = v
            prev = v
        pedal[sec(b)] = hi
    if line.startswith("n "):
        _, pos, p, d, v, part, lag, g = line.split()
        reg = int(pos.split(":")[0])
        on = sec(beat(pos)) + float(lag) / 1000
        off = sec(beat(pos) + float(g) * float(d)) + float(lag) / 1000
        notes.append(
            SimpleNamespace(
                i=idx,
                pos=pos,
                p=p,
                d=float(d),
                part=part,
                v=int(v),
                g=float(g),
                on=on,
                off=off,
                m=m,
                bar=reg,
            )
        )
assert len(notes) == 6532
pt = sorted(pedal)


def cc(t):
    return pedal[pt[bisect_right(pt, t) - 1]]


nexton = {}
for n in sorted(notes, key=lambda n: n.on, reverse=True):
    n.gap = (nexton.get(n.p, 1e6) - n.off) * 1000
    nexton[n.p] = n.on
assert min(n.gap for n in notes) >= 24.98

# Roll coordinates are unique through the repeat. Singing notes point to
# their destination in the same voice. Pauses point to the next C#2 bass.
# (roll position, pitch, part, lift, destination position, pitch)
plan = [
    ("21:1", "B4", "cantus", 31, "21:2", "D#5"),
    ("21:4", "B4", "cantus", 37, "21:4.75", "G#4"),
    # Leave the repeated exposition untouched. At m.72 the same fall
    # sounds an octave above the left hand at m.76.
    ("135:4", "A4", "cantus", 38, "135:4.75", "F#4"),
    ("139:4", "A3", "tenor", 10, "139:4.75", "F#3"),
    ("140:4", "C#4", "tenor", 33, "140:4.75", "F3"),
    ("141:4", "C#4", "tenor", 37, "141:4.75", "F#3"),
    # The second D4 has a shorter gap and a pedal bridge into the fp.
    ("142:2", "D4", "tenor", 13, "142:2.75", "F#3"),
    ("143:4", "B2", "tenor", 18, "143:4.75", "G2"),
    # Match the final dominant of each long pause to its own return.
    ("165:1", "G#1", "bass", 25, "166:1", "C#2"),
    ("180:4", "E4", "cantus", 33, "180:4.75", "C#4"),
    ("231:4", "E3", "tenor", 8, "231:4.75", "C#3"),
    ("232:4", "G#3", "tenor", 30, "232:4.75", "C3"),
    ("233:4", "G#3", "tenor", 34, "233:4.75", "C#3"),
    ("234:4", "G#3", "tenor", 40, "234:4.75", "D#3"),
    ("256:1", "G#1", "bass", 5, "257:1", "C#2"),
]


def lookup(pos, pitch, part):
    (n,) = (n for n in notes if (n.pos, n.p, n.part) == (pos, pitch, part))
    return n


def midi(pitch):
    return (
        12 * (int(pitch[-1]) + 1)
        + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[pitch[0]]
        + pitch.count("#")
    )


changed = rows.copy()
audit = [
    "m,roll,pitch,part,gate,on_s,up_s,cc_up,cc_max_prev_25ms,cc_end_extra,lift,extra_ms,to_roll,to_pitch,to_on_s,to_minus_up_ms,next_same_ms"
]
for pos, p, part, lift, dest, q in plan:
    n = lookup(pos, p, part)
    into = lookup(dest, q, part)
    assert n.on < into.on and n.i != into.i and 1 <= lift <= 63 and midi(p) <= 88
    assert not any(n.on < other.on < into.on and other.part == part for other in notes)
    extra = 45 * ((64 - lift) / 63) ** 1.5
    delta = 1000 * (into.on - n.off)
    assert n.gap > extra + 25
    if part != "bass":
        assert n.d in (1, 0.75) and abs(midi(p) - midi(q)) <= 8
        assert cc(n.off) <= 3 and cc(n.off + extra / 1000) <= 3
        if n.d == 0.75:
            assert into.d == 0.25 and 0 < extra - delta < 20
    else:
        assert delta > 750 and cc(n.off) < 50
    prev = max(
        [cc(n.off - 0.025)] + [pedal[t] for t in pt if n.off - 0.025 < t <= n.off]
    )
    line = rows[n.i]
    body = line.rstrip("\r\n")
    changed[n.i] = body + f" lift={lift}" + line[len(body) :]
    gap = f"{n.gap:.3f}" if n.gap < 1e8 else ""
    audit.append(
        f"{n.m},{pos},{p},{part},{n.g},{n.on:.6f},{n.off:.6f},{cc(n.off)},{prev},{cc(n.off + extra / 1000)},{lift},{extra:.3f},{dest},{q},{into.on:.6f},{delta:.3f},{gap}"
    )

candidate = "".join(changed).encode("utf8")
assert sum(a != b for a, b in zip(rows, changed, strict=True)) == len(plan)
assert re.sub(rb" lift=[0-9]+(?=\r?\n)", b"", candidate) == raw
out = Path(sys.argv[1])
out.mkdir(parents=True)


def save(name, data):
    path = out / name
    if not path.exists():
        with path.open("xb") as file:
            file.write(data)
    assert path.read_bytes() == data, f"Different existing output: {path}"
    print(name, sha256(data).hexdigest())


save("cantabile.piano", candidate)
save("cantabile.csv", ("\n".join(audit) + "\n").encode("ascii"))
print(
    "verified",
    len(notes),
    "attacks,",
    len(plan),
    "lifts, source recoverable byte-for-byte",
)
