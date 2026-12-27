"""A12c b1 の保存済み x64 PE/COFF を読み取り、初期化コードと参照先の移動を照合する。"""

import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import images

ROOT = HERE.parents[2] / "artifacts/architecture"
MANIFEST = ROOT / "frame12/b1/images.json"
BINS = [ROOT / f"capacity/a12b-b1-{tag}/bin" for tag in ("base", "other")]
PIANO = Path("tree/engine/atelier_core.dir/Release/piano.obj")
require = images.require


def sections(data):
    """通常の x64 COFF の非空の実行節を、先頭のシンボル名で対応付ける。"""
    machine, count, _, table, n, opt, _ = struct.unpack_from("<HHIIIHH", data)
    require(machine == 0x8664 and not opt, "unexpected COFF")
    names, labels, result = {}, {}, {}
    i = 0
    while i < n:
        name, value, sec, kind, storage, aux = struct.unpack_from("<8sIhHBB", data, table + i * 18)
        if name[:4] == bytes(4):
            start = table + n * 18 + int.from_bytes(name[4:], "little")
            name = data[start:data.index(0, start)]
        # MSVC が無名名前空間につける翻訳単位ごとの識別子だけを比較から外す。
        names[i] = re.sub(r"\?A0x[0-9a-fA-F]+@", "?A@", name.rstrip(b"\0").decode("ascii"))
        if sec > 0 and not value and (kind == 32 or storage == 2):
            labels.setdefault(sec, []).append(names[i])
        i += aux + 1
    for j in range(count):
        _, _, _, size, raw, rel, _, num, _, flags = struct.unpack_from("<8sIIIIIIHHI", data, 20 + 40 * j)
        if not size or not flags & 0x20000000:
            continue
        label, = labels[j + 1]
        require(label not in result and raw + size <= len(data) and num < 65535, "ambiguous section")
        entries = []
        for k in range(num):
            off, symbol, kind = struct.unpack_from("<IIH", data, rel + 10 * k)
            entries.append((off, names[symbol], kind))
        result[label] = data[raw:raw + size], entries
    return result


def objects():
    paths = sorted(p.relative_to(BINS[0]) for p in (BINS[0] / "tree").glob("*/*.dir/Release/*.obj"))
    paths.append(Path("probe/capacity.dir/Release/capacity.obj"))
    require(len(paths) == 14 and PIANO in paths, "unexpected object set")
    for path in paths:
        files = [(root / path).read_bytes() for root in BINS]
        a, b = map(sections, files)
        changed = sorted(name for name in a.keys() | b.keys() if a.get(name) != b.get(name))
        print(path, len(a), len(b), "changed", len(changed))
        if path == PIANO:
            require(list(map(images.sha, files)) == [
                "757aaccf385992c2e6ddd10204e0dc21a28eab07f7842bc60659b4db6f630bad",
                "da606d9a48565957c6c770664430d9ae41dd099404feb85d3408d25ddcf9525b",
            ], "changed piano.obj")
            piano = a, b
            print("common names with differences", sorted(set(changed) & a.keys() & b.keys()))
        else:
            require(not changed, str(path))
    return piano


def find_code(text, code, relocs):
    """REL32～REL32_5 の4バイトだけを除外。複数一致なら判定しない。"""
    parts, pos = [], 0
    for off, _, kind in sorted(relocs):
        require(4 <= kind <= 9 and pos <= off <= len(code) - 4, "unexpected relocation")
        parts.append(re.escape(code[pos:off]))
        pos = off + 4
    parts.append(re.escape(code[pos:]))
    matches = [m.start() for m in re.finditer(b"(?=" + b".{4}".join(parts) + b")", text, re.S)]
    require(len(matches) <= 1, "ambiguous match")
    return 4096 + matches[0] if matches else None


def inspect(side, root, manifest, piano):
    meta, raw = images.pe((root / "Release/capacity.exe").read_bytes())
    require(meta == manifest["images"][side] and meta["sections"][".text"]["rva"] == 4096, "wrong PE")
    text = raw[".text"]
    pdata = [(start, end) for start, end, _ in struct.iter_unpack("<III", raw[".pdata"])]
    print(side, "size", meta["size"], "raw/virtual", {
        key: (s["raw"], s["virtual"]) for key, s in meta["sections"].items() if key in (".text", ".rdata")
    })
    for name, (code, reloc) in piano.items():
        if not name.startswith(("??0Action@", "?init@KeyProjection@", "?init@ActionDrive@",
                                "?init@DamperReturn@", "?next@Action@", "?strike@Action@", "?late@Room@")):
            continue
        rva = find_code(text, code, reloc)
        print(name.split("@physics")[0], len(code), rva)
        if name.startswith("??0Action@"):
            calls = [(off, sym) for off, sym, _ in reloc if sym.startswith(("?init@KeyProjection@", "?init@ActionDrive@"))]
            for off, sym in calls:
                pos = rva - 4096 + off
                target = rva + off + 4 + struct.unpack_from("<i", text, pos)[0]
                require(text[pos - 1] == 0xe8 and target == find_code(text, *piano[sym]), "wrong call")
                print("call", sym, target)
            require(len(calls) == 1, "unexpected initialization")
            for off, sym, kind in reloc:
                if sym.startswith(("?frameHz@", "__xmm@")):
                    target = rva + off + kind + struct.unpack_from("<i", text, rva - 4096 + off)[0]
                    if (side == "parent" and 1848 <= off <= 1966) or sym.startswith("?frameHz@"):
                        print("table/constant", target, sym)
    for backend, folder in (("sse2", "atelier_core"), ("avx2", "atelier_wide")):
        obj = (root / f"tree/engine/{folder}.dir/Release/strings.obj").read_bytes()
        ref = manifest["methods"][side][backend]
        require(images.sha(obj) == ref["object"] and images.code_targets(text, 4096, obj) == ref["records"],
                "changed render")
    return text, pdata


def compare(manifest):
    piano = objects()
    sides = ("parent", "candidate")
    (x, a), (y, b) = [inspect(*args) for args in zip(sides, BINS, [manifest] * 2, piano)]
    require(len(a) == len(b) == 903, "pdata count")
    print("pdata ordinal deltas", Counter((j - i, v - u) for (i, u), (j, v) in zip(a, b)))
    print("different lengths", [(i, j) for i, j in zip(a, b) if i[1]-i[0] != j[1]-j[0]])
    for lo, hi, shift in [(4096, 11072, 0), (16928, 36496, 432), (36496, 38416, 1344), (39824, 437192, -64)]:
        i, j = lo - 4096, hi - 4096
        print("RVA", lo, hi, shift, "differences before/after",
              [images.diff(x[i:j], y[i+d:j+d])["different"] for d in (0, shift)])
    for backend in ("sse2", "avx2"):
        src, dst = [manifest["methods"][side][backend]["records"] for side in sides]
        counts, changed = Counter(), Counter()
        require(src.keys() == dst.keys(), "specializations")
        for key, old in src.items():
            new = dst[key]
            require(all(old[k] == new[k] for k in ("length", "src", "offsets"))
                    and new["rva"] == old["rva"] - 64, key)
            i, j, n = old["rva"] - 4096, new["rva"] - 4096, old["length"]
            left, right = bytearray(x[i:i+n]), bytearray(y[j:j+n])
            for off, t, u in zip(old["offsets"], old["targets"], new["targets"]):
                counts[u-t] += 1
                changed[u-t] += images.diff(left[off:off+4], right[off:off+4])["different"]
                left[off:off+4] = right[off:off+4] = bytes(4)
            require(left == right, "non-relocation difference")
        print(backend, len(src), "target shifts", counts, "changed bytes", changed)


if __name__ == "__main__":
    data = MANIFEST.read_bytes()
    require(images.sha(data) == "6316b4cf426e611ff0acc57ce4b2ed3fb7a96663d553134115744300664278ec", "wrong b1")
    compare(json.loads(data))
