"""Read i1 and j1 without using the original reducers or invoking the timer."""

import ctypes as ct
import hashlib
import itertools
import json
import math
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "artifacts/architecture/entry"
I, J = ROOT / "i1", ROOT / "j1"
E = I / "entry"
FAMILIES = (("base", "entry", "lab"), ("direct36", "entry36", "lab36"), ("off", "zero"))


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_inputs():
    lock = read(J / "lock.json")
    assert sha(J / "lock.json") == "441504b4269b88592b35aa23d370a817bad747420c784b05d8f30a27e19ccb5e"
    assert all(sha(J / k) == h for k, h in lock["staged"].items())
    assert sha(J / "A10/native/Release/a10.dll") == lock["timer"]["sha256"]
    assert sha(E / "summary.json") == lock["prior"]["entry"]
    assert sha(I / "causality.json") == lock["prior"]["causality"]
    rows = read(J / "inputs.json")
    assert len(rows) == len({r["id"] for r in rows}) == 336
    assert len({(r["hz"], r["width"], r["n"], r["phase"], r["case"]) for r in rows}) == 336
    for r in rows:
        assert r["warm"] % 64 == r["phase"]
        if r["case"].startswith(("entry", "warm", "many")):
            k = r["case"]
            t = 128 * r["n"] + (r["n"] - 1 if k.endswith("L") else 0 if k.endswith("0") else 17)
            keys = [60] if k.startswith("entry") else range(21, 109)
            assert r["ev"] == [[t, 1, x, 100] for x in keys]
            initial = [[0, 1, x, 100] for x in keys] if k.startswith("warm") else []
            assert r["before"] == [[0, 3, 64, 127]] + initial
    orders = [[(r + k) % 6 for k in (0, 1, 5, 2, 4, 3)] for r in range(6)]
    assert len({p for row in orders for p in itertools.pairwise(row)}) == 30
    assert all(len(set(col)) == 6 for col in zip(*orders, strict=True))
    for a, b in itertools.permutations(range(6), 2):
        assert sum(row.index(a) < row.index(b) for row in orders) == 3
    print("j1 lock", sha(J / "lock.json"), "planned calls", sum(r["calls"] for r in rows) * 72)
    return lock["prior"]["engines"]


def panels():
    end = read(E / "finish.json")
    assert sha(E / "start.json") == end["start"]
    assert all(sha(E / name) == digest for name, digest in end["captured"].items())
    assert len({sha(E / (k + ".bin")) for family in FAMILIES for k in family}) == 1
    for family in FAMILIES:
        parent = family[0]
        baseline = read(E / (parent + "-0.json"))["jobs"]
        assert len(baseline) == 264 and sum(j["n"] for j in baseline.values()) == 1661164
        assert all(not j["observed"] and not j["differences"] for j in baseline.values())
        if len(family) == 3:
            assert read(E / (parent + "-1.json"))["jobs"] == baseline
        a, b = [read(I / "prefix" / (name + ".json"))["records"] for name in family[:2]]
        assert len(a) == 64 and a == b and not any(r["before_cc"] for r in a.values())
        changed = sum(bool(r["checks"]["cut_prefix"]["count"]) for r in a.values())
        assert changed == (16 if parent == "base" else 0)
        print(parent, "prefix changes", changed)


def isolated():
    grid = list(itertools.product(
        (44100, 96000), (1, 2), (21, 60, 88, 89), (0, 13, 63), (1, 7, 8, 31, 51, 63), range(4)
    ))
    data = {}
    for k in ("base", "direct36", "zero", "off"):
        f = I / "isolated" / ("probe_" + k) / "states.f32"
        assert sha(f) == read(I / "causality.json")["isolated"]["records"][k]["record"]
        blob = data[k] = f.read_bytes()
        assert len(blob) == len(grid) * 1560
        assert all(math.isfinite(x) for x, in struct.iter_unpack("<f", blob))
        changed = 0
        for i, (_, _, key, _, cut, v) in enumerate(grid):
            pos = i * 1560
            closed, full, split = (blob[j : j + 520] for j in (pos, pos + 520, pos + 1040))
            diff = closed[: cut * 8] != full[: cut * 8]
            assert diff == (k == "base" and key < 89 and v in (1, 2))
            assert (full != split) == diff
            changed += diff
        print(k, "future changes", changed)
    assert data["zero"] == data["off"]


def public(path, width):
    # Exercise immediate note-on, minimum subnormal and signed-zero parameter targets.
    dll = ct.CDLL(str(path))
    u, p = ct.c_uint32, ct.c_void_p
    for name, types in {
        "create": [p, p],
        "destroy": [p],
        "process": [p, p, u, p, u],
        "get_state": [p, p],
        "get_parameter": [p, u, p],
        "note_on": [p, u, u],
        "set_sample_rate": [p, u],
    }.items():
        getattr(dll, "atelier_" + name).argtypes = types
    dll.atelier_destroy.restype = None
    h = p()
    assert dll.atelier_create((u * 4)(16, 1, 44100, width), ct.byref(h)) == 0
    records = []

    def render(n, *ev):
        buf = (ct.c_float * (2 * n))(*([math.nan] * (2 * n)))
        packed = b"".join(struct.pack("<IIIf", *e) for e in ev)
        assert dll.atelier_process(h, buf, n, packed or None, len(ev)) == 0
        assert all(math.isfinite(x) for x in buf)
        state, params = (ct.c_uint64 * 7)(56), (u * 6)()
        assert dll.atelier_get_state(h, state) == 0
        for i in range(6):
            assert dll.atelier_get_parameter(h, i + 1, ct.byref(params, i * 4)) == 0
        records.append(bytes(buf) + bytes(state) + bytes(params))
        return params

    try:
        for rate in (44100, 47777, 96000):
            assert dll.atelier_set_sample_rate(h, rate) == 0
            render(1)
            params = render(63, (0, 4, 3, 2**-149), (0, 4, 4, -0.0), (1, 1, 88, 0), (2, 3, 64, 127))
            assert params[2] == 1 and params[3] == 0x80000000
            render(129, (0, 3, 66, 127), (63, 3, 123, 0), (128, 3, 121, 0))
            assert dll.atelier_note_on(h, 88, 1) == 0
            render(513, (0, 4, 3, 1), (0, 4, 4, 1), (1, 1, 89, 127))
            render(65, (1, 3, 120, 0), (1, 3, 64, 127), (64, 1, 21, 127))
            render(1025)
    finally:
        dll.atelier_destroy(h)
    return records


def boundary():
    for key in (88, 89):
        t = (key - 81) / 12
        f = 440 * 2 ** ((key - 69 + (3 + 7 * t) / 100) / 12)
        b = math.exp(-6.27 + 1.11 * t)
        p = f * 8 * math.sqrt((1 + b * 64) / (1 + b))
        a = math.tau * p / 44100
        v = (math.cos(a) * 0.0 - math.sin(a) * 0.0) * 0.99
        assert 11025 < p < 16000 and struct.pack(">f", v).hex() == "80000000"
        print("analytic mode 8", key, round(p, 2), "Hz", v)
    assert 100 * (105 / 100 - 1) > 5 and 100 * (110 / 100 - 1) > 10


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Run without -O")
    digests = check_inputs()
    panels()
    isolated()
    boundary()
    for family in FAMILIES:
        for width in (1, 2):
            records = []
            for name in family[:2]:
                lib = I / "engines" / name / "build/Release/atelier_engine.dll"
                assert sha(lib) == digests[name]
                records.append(public(lib, width))
            assert records[0] == records[1]
            print(family[:2], width, len(records[0]), "matched calls")
