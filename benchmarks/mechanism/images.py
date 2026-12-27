"""A12c. Locate linked render functions in A03 images and compare their file-backed bytes."""

from __future__ import annotations

import argparse
import re
import runpy
import struct
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ATTACK = HERE.parent / "attack"
sys.path[:0] = [str(ATTACK), str(ATTACK / "frame46")]
import capacity_study as cs
import layout
import listing

require = cs.require
digest = cs.q.build.digest


def sha(x):
    return sha256(x).hexdigest()


def diff(a, b):
    indices = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if len(a) != len(b):
        indices.extend(range(min(len(a), len(b)), max(len(a), len(b))))
    return {
        "same": a == b,
        "different": len(indices),
        "first": indices[:12],
        "last": indices[-1] if indices else None,
    }


def pe(buf):
    offset = struct.unpack_from("<I", buf, 60)[0]
    require(buf[:2] == b"MZ" and buf[offset : offset + 4] == b"PE\0\0", "PE signature")
    machine, n, stamp, _, _, opt, _ = struct.unpack_from("<HHIIIHH", buf, offset + 4)
    require(
        machine == 0x8664 and struct.unpack_from("<H", buf, offset + 24)[0] == 0x20B and opt >= 112,
        "Expected x64",
    )
    optbase = offset + 24
    base = struct.unpack_from("<Q", buf, optbase + 24)[0]
    code = struct.unpack_from("<I", buf, optbase + 16)[0]
    info = {}
    raw = {}
    for i in range(n):
        entry = optbase + opt + 40 * i
        name, length, rva, disk, at = struct.unpack_from("<8s4I", buf, entry)
        k = name.rstrip(b"\0").decode("ascii")
        flags = struct.unpack_from("<I", buf, entry + 36)[0]
        size = min(length, disk)
        data = buf[at : at + size]
        require(k not in info and len(data) == size, "Duplicated or truncated image section")
        info[k] = {
            "rva": rva,
            "virtual": length,
            "raw": disk,
            "offset": at,
            "flags": flags,
            "bytes": size,
            "sha256": sha(data),
        }
        raw[k] = data
    require([k for k, v in info.items() if v["flags"] & 0x20000000] == [".text"], "Other executable region")
    return {
        "sha256": sha(buf),
        "pe": offset,
        "size": len(buf),
        "stamp": stamp,
        "base": base,
        "entry": code,
        "sections": info,
    }, raw


def identify(name):
    m = re.match(r"\?\?\$render@(.+?)@Key@", name)
    require(m, "Wrong render symbol")
    return ".".join({"A@": "0", "0": "1", "1": "2", "2": "3"}[x] for x in m[1].split("$0")[1:])


def code_targets(code, rva, obj):
    result = {}
    for sym, (src, reloc) in listing.objects(obj).items():
        offsets = sorted(reloc)
        start = layout.locate(code, src, offsets)
        linked = code[start : start + len(src)]
        targets = [rva + start + off + 4 + struct.unpack_from("<i", linked, off)[0] for off in offsets]
        path = identify(sym)
        require(
            path not in result and len(src) > 100 and len(linked) == len(src), "Invalid range or repeated path"
        )
        result[path] = {
            "rva": rva + start,
            "length": len(src),
            "offsets": offsets,
            "src": sha(src),
            "code": sha(linked),
            "targets": targets,
        }
    return result


def inspect(root):
    study = runpy.run_path(str(HERE / "bench.py"))["STUDY"]
    spec, paths, builds = cs.check(study, root)
    images = {}
    raw = {}
    binary = {}
    methods = {}
    tags = (cs.cap.BASE, cs.cap.OTHER)
    for side in tags:
        binary[side] = paths[side].read_bytes()
        info, data = pe(binary[side])
        require(info["sha256"] == builds[side]["executable"], "Changed input")
        images[side], raw[side] = info, data
        tree = paths[side].parents[1] / "tree/engine"
        methods[side] = {}
        for path, backend, n in (("atelier_core", "sse2", 3), ("atelier_wide", "avx2", 18)):
            obj = tree / (path + ".dir") / "Release/strings.obj"
            entries = code_targets(data[".text"], info["sections"][".text"]["rva"], obj.read_bytes())
            require(len(entries) == n, "Incomplete paths")
            methods[side][backend] = {"object": digest(obj), "records": entries}
    a, b = tags
    changes = {}
    for backend in ("sse2", "avx2"):
        base, candidate = (methods[t][backend]["records"] for t in tags)
        require(base.keys() == candidate.keys(), "Different specializations")
        changes[backend] = {k: [f for f in base[k] if base[k][f] != candidate[k][f]] for k in sorted(base)}
    require(raw[a].keys() == raw[b].keys(), "Different sections")
    differences = {s: diff(raw[a][s], raw[b][s]) for s in raw[a]}
    require(cs.check(study, root)[0] == spec, "Changed capacity binaries")
    return {
        "id": "A12c",
        "pin": spec["lock"],
        "source": spec["source"]["revisions"],
        "scripts": {
            Path(f).relative_to(cs.ROOT).as_posix(): digest(Path(f))
            for f in (__file__, listing.__file__, layout.__file__)
        },
        "images": images,
        "different_sections": differences,
        "file": diff(binary[a], binary[b]),
        "methods": methods,
        "changed": changes,
    }


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("root", type=Path)
    a.add_argument("--verify", action="store_true")
    opts = a.parse_args()
    result = inspect(opts.root)
    path = opts.root / "images.json"
    if not opts.verify:
        cs.q.save(path, result)
    require(result == cs.cap.read(path), "Changed comparison")
    print(digest(path), result["file"])
    print({k: v["different"] for k, v in result["different_sections"].items()})
    for label, rows in result["changed"].items():
        print(label, len(rows), {k: v for k, v in rows.items() if v})
