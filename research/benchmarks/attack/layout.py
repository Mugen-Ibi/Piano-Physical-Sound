"""R31s. Compare emitted SSE2 renders and locate them in both linked binaries."""
import argparse
import hashlib
import re
import subprocess as sp
from pathlib import Path

import confirm
from a11 import build, require, save


def digest(x):
    return hashlib.sha256(x).hexdigest()


def extract(dump):
    """Use the COFF assembler labels. Ignore uncalled old non-general instantiations."""
    result = {}
    for section in dump.split("Disassembly of section "):
        label = re.search(r"^0+ <(\?\?\$render@\$0([012])\$0A@(?:\$0A@)?@Key@.+)>:", section, re.M)
        if not label:
            continue
        count = 1 + int(label[2])
        raw, relocs, inst = bytearray(), [], []
        for line in section.splitlines():
            ins = re.match(r"^\s*([\da-f]+):\s+((?:[\da-f]{2} )*[\da-f]{2})\s+([a-z][a-z0-9]+)\b", line)
            if ins:
                require(int(ins[1], 16) == len(raw), f"Non-contiguous instructions {line}")
                raw.extend(bytes.fromhex(ins[2]))
                inst.append(ins[3])
            loc = re.match(r"^\s*([\da-f]+):?\s+(IMAGE_REL_AMD64_\S+)\s+(.*)", line)
            if loc:
                require(loc[2] in {"IMAGE_REL_AMD64_REL32", "IMAGE_REL_AMD64_REL32_1", "IMAGE_REL_AMD64_REL32_2",
                                   "IMAGE_REL_AMD64_REL32_3", "IMAGE_REL_AMD64_REL32_4", "IMAGE_REL_AMD64_REL32_5"},
                        f"Check relocation width for {line}")
                relocs.append((int(loc[1], 16), loc[2]))
        require(count not in result and relocs and len(raw) > 100 and inst, "Bad render section")
        require(not any(op.startswith("v") for op in inst), "AVX inside baseline render")
        result[count] = bytes(raw), relocs, inst
    require(set(result) == {1, 2, 3}, "Unexpected number of SSE2 render instantiations")
    return result


def locate(image, raw, offsets):
    """Require a unique full-code match in .text, ignoring only 4-byte relocations."""
    fragments = []
    start = 0
    for offset in offsets:
        require(start <= offset <= len(raw) - 4, "Invalid relocation")
        fragments.append(raw[start:offset])
        start = offset + 4
    fragments.append(raw[start:])
    pattern = re.compile(b".{4}".join(map(re.escape, fragments)), re.DOTALL)
    positions = [m.start() for m in pattern.finditer(image)]
    require(len(positions) == 1, f"Render did not match uniquely: {positions}")
    return positions[0]


def inspect(name, path):
    obj = build.WORK / name / "bin/tree/engine/atelier_core.dir/Release/strings.obj"
    dump = sp.check_output(["llvm-objdump", "-d", "-r", "--x86-asm-syntax=intel", obj], text=True)
    exe = sp.check_output(["llvm-objdump", "-h", path], text=True)
    text = re.search(r"^\s*\d+\s+\.text\s+([0-9a-f]+)\s+([0-9a-f]+)\s+TEXT", exe, re.M)
    require(text is not None, "Missing .text")
    size, addr = (int(v, 16) for v in text.groups())
    # Read only the file-backed bytes of the linked code section. Keep the
    # original executable untouched and cross-check its address with objdump.
    import struct
    image = path.read_bytes()
    pe, = struct.unpack_from("<I", image, 0x3c)
    require(image[pe:pe+4] == b"PE\0\0", "Bad PE signature")
    sections, = struct.unpack_from("<H", image, pe+6)
    optional, = struct.unpack_from("<H", image, pe+20)
    image_base, = struct.unpack_from("<Q", image, pe+24+24)
    headers = [pe + 24 + optional + 40*i for i in range(sections)]
    h, = (k for k in headers if image[k:k+8].rstrip(b"\0") == b".text")
    virtual, rva, length, start = struct.unpack_from("<4I", image, h+8)
    require(addr == image_base + rva and size == min(virtual, length), "PE section mismatch")
    code = image[start:start+size]
    require(len(code) == size, "Incorrect .text extraction")
    records = {}
    for count, (raw, relocs, inst) in extract(dump).items():
        offsets = [t for t, _ in relocs]
        at = locate(code, raw, offsets)
        records[count] = dict(length=len(raw), relocations=len(relocs), instructions=len(inst),
                              object_bytes=digest(raw), reloc_positions=digest(str(relocs).encode()),
                              mnemonics=digest(" ".join(inst).encode()), linked=hex(at + addr),
                              mod64=(at + addr) % 64, mod4096=(at + addr) % 4096)
    return dict(object=build.digest(obj), exe=build.digest(path), renders=records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    paths, _ = confirm.binaries()
    result = {n: inspect(n, paths[n]) for n in confirm.REVISIONS}
    save(args.out, dict(version=sp.check_output(["llvm-objdump", "--version"], text=True).splitlines()[:3],
                        script=build.digest(Path(__file__)), records=result))
