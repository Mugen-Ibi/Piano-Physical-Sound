"""Keep compiled R10/R16 observers compatible with both source layouts."""
import hashlib
from pathlib import Path
import re
import shutil


def prepare(include: Path, directory: Path):
    """Snapshot the exact input headers used by a temporary, isolated native probe."""
    root = include.parent
    headers = {Path("strings.h"): include / "strings.h"}
    if (root / "platform/simd.h").is_file():
        for component in ("physics", "platform", "numerics", "parameters", "dsp"):
            for path in (root / component).rglob("*.h"):
                headers[path.relative_to(root)] = path
        geometry = root / "include/atelier/mechanism.h"
        if geometry.is_file():
            headers[geometry.relative_to(root)] = geometry
    for name, path in headers.items():
        target = directory / name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, target)
    return {p.as_posix(): hashlib.sha256((directory / p).read_bytes()).hexdigest() for p in sorted(headers)}


def observer(text, source):
    """Translate the historical observer only. Never rewrite the measured equations."""
    if '#include "platform/simd.h"' in source or '#include "physics/modes.h"' in source:
        text = text.replace("lane(", "piano::simd::get(")
    if "HammerDesign felt" in source:
        text = re.sub(r"\bk\.(mass|power|hysteresis)\b", r"k.felt.\1", text)
    return text
