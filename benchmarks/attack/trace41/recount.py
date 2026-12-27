"""Independent scalar recount of the force and PCM peaks and energies."""
import argparse
import math
import struct

from . import collect as c


def recount(root):
    table = c.load(root / "summary-v2.json")
    result = dict(source=c.sha(__file__), summary=c.sha(root / "summary-v2.json"))
    refs = {k: c.prior(k) for k in c.PRIOR}
    raw = {k: (root / k / "control/observed.bin").read_bytes() for k in c.PRIOR}
    f = struct.Struct("<f")
    for i, width in enumerate(("sse2", "avx2")):
        def mono(blob):
            return [f.unpack_from(blob, pos)[0] for pos in range(
                (i * c.STEPS * 88 + 32) * 56 + 28, ((i + 1) * c.STEPS * 88) * 56, 56 * 88)]

        a, b = map(mono, raw.values())
        force = [abs(x - y) for x, y in zip(a, b)]
        rows = table["trace"][width]
        leader = rows["rows"][32]
        c.require(leader["midi"] == rows["leader"] == 53 and len(force) == c.STEPS, "leader")
        for level, threshold in leader["first_over_N"].items():
            c.require(next(j for j, v in enumerate(force) if v > float(level)) == threshold, "threshold")
        stats = leader["fields"]["F"]
        total = math.fsum(v * v for v in force)
        c.require(force.index(max(force)) == stats["at"] and max(force) == stats["maximum"] and
                  math.isclose(total, stats["squared"], rel_tol=1.e-12), "force")
        result[width] = dict(force_energy=total, force_max=max(force))

        def stream(blob):
            return b"".join(data for w, _, data in c.parts(blob) if w == i + 1)

        pairs = {"base": list(refs.values())}
        for osname, other in (("win", "linux"), ("linux", "win")):
            pairs[osname + "_with_" + other] = [(root / osname / "cross/abi.bin").read_bytes(), refs[other]]
        for mode, sources in pairs.items():
            u, v = [memoryview(stream(b)).cast("f") for b in sources]
            d = [abs(x - y) for x, y in zip(u, v)]
            en = math.fsum(z * z for z in d)
            db = 10 * math.log10(2 * en / math.fsum(x * x + y * y for x, y in zip(u, v)))
            stats = table["pcm"][width][mode]["all"]
            c.require(abs(db - stats["db"]) < 1.e-10 and stats["maximum"] == max(d) and
                      stats["frame"] == d.index(max(d)) // 2, "PCM")
            result[width][mode] = dict(peak=max(d), db=db)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    root = c.ledger.location(args.name, c.ROOT)
    result = recount(root)
    path = root / "recount.json"
    if not args.verify:
        c.write(path, result)
    c.require(c.load(path) == result, "recount")
    print(c.sha(path))
