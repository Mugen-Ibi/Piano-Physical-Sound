"""Compare reproducibility across Windows builders. Never launches or edits a PE."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET


def sections(path):
    """Section names, raw sizes and raw hashes for an MSVC x64 executable."""
    data = path.read_bytes()
    pe, = struct.unpack_from("<I", data, 60)
    if data[:2] != b"MZ" or data[pe:pe + 6] != b"PE\0\0\x64\x86":
        raise ValueError(f"Not a Windows x64 binary: {path.name}")
    count, = struct.unpack_from("<H", data, pe + 6)
    size, = struct.unpack_from("<H", data, pe + 20)
    pos = pe + 24 + size
    result = {}
    for i in range(count):
        name, _, _, length, start = struct.unpack_from("<8sIIII", data, pos + 40 * i)
        key = name.rstrip(b"\0").decode("ascii")
        if key in result or start + length > len(data):
            raise ValueError(f"Invalid section: {key}")
        result[key] = [length, hashlib.sha256(data[start:start + length]).hexdigest()]
    return result


def tools(build):
    """Identify the actual CMake compiler, linker and static C++ runtime."""
    project = ET.parse(build / "applications/Piano.vcxproj")
    result = {"sdk": project.findtext(".//{*}WindowsTargetPlatformVersion")}
    config, = (build / "CMakeFiles").glob("*/CMakeCXXCompiler.cmake")
    line = re.search(r'set\(CMAKE_CXX_COMPILER "([^"]+)"', config.read_text(encoding="utf8"))
    if not line:
        raise ValueError("Missing compiler path")
    directory = Path(line[1]).parent
    result["msvc"] = directory.parents[2].name
    libraries = directory.parents[2] / "lib/x64"
    for folder, names in [
        (directory, ("cl.exe", "c1xx.dll", "c2.dll", "link.exe")),
        (libraries, ("libcpmt.lib", "libcmt.lib", "libvcruntime.lib")),
    ]:
        for name in names:
            result[name] = hashlib.sha256((folder / name).read_bytes()).hexdigest()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    build = parser.parse_args().build
    print("Atelier-tools", json.dumps(tools(build)))
    for exe in ("Piano.exe", "atelier.exe"):
        print("Atelier-sections", exe, json.dumps(sections(build / "Release" / exe)))
