"""Frozen A02 input and decision rules. No scores or recordings required."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = ROOT / "artifacts/architecture/languages"
A0 = "3d23db6335c78e36b7970b272bfe7355a397a8d8"
TREE = "cc5e221f02f98a52dac793fc25bda3a645a17324"
CPU = 6
SEED = 261226
BUILD_REPS = 5
# mode, Hz, callback frames, commanded keys or synthetic courses, scenario, blocks
CASES = {
    "one": ("p", 44100, 128, 1, 0, 4096),
    "moving": ("p", 48000, 57, 8, 1, 4096),
    "wet": ("p", 48000, 64, 32, 2, 4096),
    "dense": ("p", 96000, 32, 88, 2, 4096),
    "attack": ("p", 48000, 16, 24, 3, 4096),
    "r1": ("r", 44100, 64, 1, 0, 32768),
    "r31": ("r", 48000, 57, 31, 1, 8192),
    "r88": ("r", 96000, 32, 88, 2, 8192),
    "h1": ("h", 44100, 64, 1, 0, 16384),
    "h8": ("h", 48000, 57, 8, 1, 4096),
    "h88": ("h", 96000, 32, 88, 2, 2048),
}
# Candidate IDs encode the kernel compiler only. Other code is MSVC.
KERNELS = ["ms-cpp", "ms-c", "cl-cpp", "cl-c", "rust"]
VARIANTS = {"A0": ("native", "inline"), "A0-cl": ("native-cl", "inline")}
for kernel in KERNELS:
    VARIANTS["R/" + kernel] = (kernel, "inline")
    VARIANTS["H/" + kernel] = ("native", kernel)
    VARIANTS["RH/" + kernel] = (kernel, kernel)
GROUPS = {
    "p": [*VARIANTS, "repeat"],
    "r": ["A0", "A0-cl", *("R/" + k for k in KERNELS), "repeat"],
    "h": ["A0", *("H/" + k for k in KERNELS)],
}
REPS = {"p": 18, "r": 16, "h": 18}
# No normalization, no mismatch allowed, no outlier removal. Ratios are of
# per-round means at identical stimulus. Both callback and whole-loop cycles
# must clear the gate in >= 80% of paired rounds. See languages.md.
GATE = {
    "float_mismatches_allowed": 0,
    "mean_time_ratio_at_most": .80,
    "mean_cycles_ratio_at_most": .80,
    "paired_success_fraction_at_least": .80,
    "pooled_p99_ratio_at_most": 1.00,
    "more_misses_allowed": 0,
    "primary": {"R": ["r31", "r88", "wet", "dense"], "H": ["h8", "h88", "attack", "dense"],
                "RH": ["r31", "r88", "h8", "h88", "wet", "dense", "attack"]},
    "controls": ["A0", "ms-cpp", "cl-cpp"],
}
