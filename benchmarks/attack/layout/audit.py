"""Static PE audit and untimed synthetic PCM comparison."""

import hashlib
import json
import re
import struct
import subprocess
import sys
from collections import Counter

from build import a, b, objects, sha, work


# COFF REL32 matching follows review39/check.py. Require unique full-length matches.
def sections(x, offset):
    n, _, _, _, opt = struct.unpack_from("<HIIIH", x, offset + 2)
    for i in range(n):
        yield struct.unpack_from("<8sIIIIIIHHI", x, offset + 20 + opt + i * 40)


def read_pe(path):
    exe = path.read_bytes()
    result = {}
    for r in sections(exe, struct.unpack_from("<I", exe, 60)[0] + 4):
        result[r[0].rstrip(b"\0").decode()] = (r[2], r[1], exe[r[4] : r[4] + min(r[1], r[3])])
    return result


def maps(img):
    obj = objects(a)[4].read_bytes()
    base, _, pe = img[".text"]
    positions = {}
    sym, count = struct.unpack_from("<II", obj, 8)
    names = {}
    i = 0
    while i < count:
        at = sym + i * 18
        ptr, number, aux = struct.unpack_from("<I4xh3xB", obj, at + 4)
        if not obj[at : at + 4].strip(b"\0"):
            label = obj[sym + count * 18 + ptr :].split(b"\0", 1)[0]
            if label.startswith(b"??$render@"):
                names[number] = label.decode().split("@Key")[0]
        i += 1 + aux
    for j, row in enumerate(sections(obj, 0), 1):
        if not row[-1] & 32:
            continue
        size, pos, rel, _, nr = row[3:8]
        raw = obj[pos : pos + size]
        relocs = sorted(struct.iter_unpack("<IIH", obj[rel : rel + 10 * nr]))

        if j not in names:
            continue
        parts, start = [], 0
        for off, _, typ in relocs:
            assert 4 <= typ <= 9 and start <= off <= size - 4
            parts.append(re.escape(raw[start:off]))
            start = off + 4
        parts.append(re.escape(raw[start:]))
        (match,) = re.finditer(b".{4}".join(parts), pe, re.DOTALL)
        addr = match.start() + base
        linked = match.group()
        targets = [addr + off + typ + struct.unpack_from("<i", linked, off)[0] for off, _, typ in relocs]
        positions[names[j]] = (addr, linked, targets)
    assert len(positions) == len(names) > 0
    return positions


def report(paths):
    left, right = [read_pe(p) for p in paths]
    x, y = [maps(z) for z in (left, right)]
    assert len(x) == 18 and x.keys() == y.keys()
    return {
        "size": [p.stat().st_size for p in paths],
        "sha256": [sha(p) for p in paths],
        "text": [len(i[".text"][2]) for i in (left, right)],
        "rdata": [i[".rdata"][0] for i in (left, right)],
        "rva": Counter(y[k][0] - x[k][0] for k in x),
        "identical": sum(x[k][1] == y[k][1] for k in x),
        "shifts": Counter(v - u for k in x for u, v in zip(x[k][2], y[k][2], strict=True)),
    }


def boundaries(path):
    raw = path.with_suffix(".map").read_text(errors="replace")
    entries = re.findall(r"^ 0001:([0-9a-f]+)\s+(\S+)\s+[0-9a-f]+ f ", raw, re.MULTILINE)
    names = (
        "?render@Piano@",
        "?block@Model@",
        "?block@Receivers@",
        "?makeAVX@",
        "?receiveAVX@",
        "?block@Bank@",
        "?strike@Bank@",
    )
    return {name: min(int(offset, 16) for offset, key in entries if key.startswith(name)) for name in names}


def inspect(out):
    data = {}
    for tag in [
        "archive",
        "order",
        "pad",
        "pair",
        "cli",
        "padcli",
        "dll",
        "paddll",
        "adjustedcli",
        "adjusteddll",
    ]:
        paths = [out / (tag + k + (".dll" if tag.endswith("dll") else ".exe")) for k in "AB"]
        rec = data[tag] = report(paths)
        left, right = [read_pe(p) for p in paths]
        if tag == "archive":
            for img, d in zip((left, right), (a, b)):
                assert img[".text"] == read_pe(d / "bin/Release/capacity.exe")[".text"]
            continue
        u, v = map(boundaries, paths)
        assert u == v
        rec["map_rva"] = {name: left[".text"][0] + offset for name, offset in u.items()}
        end = u["?receiveAVX@"]
        x, y = (z[".text"][2] for z in [left, right])
        rec["different_bytes_before_receiveAVX"] = sum(p != q for p, q in zip(x[:end], y[:end]))
        if tag == "pair":
            assert left.keys() == right.keys()
            for name in left:
                if name == ".rdata":
                    normalized = []
                    for path, img in zip(paths, (left, right)):
                        exe = path.read_bytes()
                        pe = struct.unpack_from("<I", exe, 60)[0]
                        debug = struct.unpack_from("<I", exe, pe + 24 + 112 + 6 * 8)[0]
                        base, size, raw = img[name]
                        pos = debug - base + 4
                        assert raw[pos : pos + 4] == exe[pe + 8 : pe + 12]
                        normalized.append((base, size, raw[:pos], raw[pos + 4 :]))
                    assert normalized[0] == normalized[1]
                elif name != ".data":
                    assert left[name] == right[name]
            assert left[".data"][:2] == right[".data"][:2]
            l, r = left[".data"][2], right[".data"][2]
            assert l[0] == 1 and r[0] == 2 and l[1:] == r[1:]
        if tag in ("pad", "adjustedcli", "adjusteddll", "pair"):
            positions = maps(left)

            def sample(image, addr):
                (val,) = [
                    raw[addr - start : addr - start + 32]
                    for start, _, raw in image.values()
                    if start <= addr < start + len(raw)
                ]
                assert len(val) == 32
                return val

            rec["target_32byte_match"] = sum(
                sample(left, t) == sample(right, t) for _, _, targets in positions.values() for t in targets
            )
            assert rec["identical"] == 18 and rec["shifts"] == {0: 455}
            assert rec["target_32byte_match"] == 455
            assert left[".text"][0] == right[".text"][0] == 4096 and len(x) == len(y)
            rec["first_difference_rva_after_render_start"] = next(
                (i + 4096 for i in range(min(z[0] for z in positions.values()) - 4096, len(x)) if x[i] != y[i]),
                None,
            )
        if tag == "pad":
            assert rec["identical"] == 18 and rec["shifts"] == {0: 455}
            assert b"\xcc" * 64128 in x
    return data


def signals(out):
    results = {}
    for tag in ["archive", "order", "pair", "pad"]:
        for k in "AB":
            path = out / ("signal" + tag + k + ".exe")
            pcm = subprocess.check_output([path], cwd=out)
            assert len(pcm) == 1024000
            digest = [hashlib.sha256(block).hexdigest() for block in [pcm[:512000], pcm[512000:]]]
            assert len(set(digest)) == 2
            results[tag + k] = digest
    assert len(set(map(tuple, results.values()))) == 1
    return results["archiveA"]


if __name__ == "__main__":
    (name,) = sys.argv[1:]
    if not __debug__ or not name.isalnum():
        raise ValueError("Use the normal interpreter and one alphanumeric experiment ID")
    out = work / name
    data = inspect(out)
    data["pcm_sse_avx"] = signals(out)
    data["inputs"] = {
        p.relative_to(work.parents[2]).as_posix(): sha(p)
        for d in (a, b)
        for p in [
            *objects(d),
            d / "bin/probe/capacity.dir/Release/capacity.obj",
            d / "bin/tree/engine/Release/atelier_core.lib",
            d / "build.json",
        ]
    }
    print(json.dumps(data, indent=2))
