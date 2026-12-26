"""Emit an isolated unified diff. Does not change engine sources or run tools."""
import argparse
import difflib
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEADER = Path("engine/physics/axial.h")
ANCHOR = "    template <bool single> ATELIER_FORCE_INLINE float run() {"
HELPER = """#ifdef ATELIER_WIDE
    // The low half of bridge holds a[4..7], the high half holds b[0..3].
    // PALIGNR concatenates independently in each 128-bit half.
    template <int offset> static inline V shifted(V a, V bridge) {
        static_assert(offset >= 1 && offset <= 3);
        return _mm256_castsi256_ps(_mm256_alignr_epi8(
            _mm256_castps_si256(bridge), _mm256_castps_si256(a), 4 * offset));
    }
#endif
"""
OLD = """            b = add(b, sub(mul(u, load(x + i + 1)), mul(w, load(v + i + 1))));
            if constexpr (!single) {
                d = add(d, sub(mul(u, load(x + i + 2)), mul(w, load(v + i + 2))));
                e = add(e, sub(mul(u, load(x + i + 3)), mul(w, load(v + i + 3))));
            }
"""
NEW = """#ifdef ATELIER_WIDE
            if constexpr (USE_SHIFT) {
                // Match capture's 32-byte stores. The last group reads the
                // existing eight-float padding. No subsequent time step is used.
                static_assert(lanes == 8 && size % lanes == 0);
                static_assert(sizeof(x) >= (size + lanes) * sizeof(float));
                static_assert(sizeof(v) >= (size + lanes) * sizeof(float));
                const V ux = _mm256_permute2f128_ps(u, _mm256_load_ps(x + i + lanes), 0x21);
                const V wx = _mm256_permute2f128_ps(w, _mm256_load_ps(v + i + lanes), 0x21);
                b = add(b, sub(mul(u, shifted<1>(u, ux)), mul(w, shifted<1>(w, wx))));
                if constexpr (!single) {
                    d = add(d, sub(mul(u, shifted<2>(u, ux)), mul(w, shifted<2>(w, wx))));
                    e = add(e, sub(mul(u, shifted<3>(u, ux)), mul(w, shifted<3>(w, wx))));
                }
            } else
#endif
            {
                b = add(b, sub(mul(u, load(x + i + 1)), mul(w, load(v + i + 1))));
                if constexpr (!single) {
                    d = add(d, sub(mul(u, load(x + i + 2)), mul(w, load(v + i + 2))));
                    e = add(e, sub(mul(u, load(x + i + 3)), mul(w, load(v + i + 3))));
                }
            }
"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("variant", choices=("multi", "all"))
    cli.add_argument("--root", type=Path, default=HERE.parents[2])
    args = cli.parse_args()
    original = (args.root / HEADER).read_text(encoding="utf-8")
    for expected in (ANCHOR, OLD, "alignas(32) float x[size + 8]{}, v[size + 8]{};"):
        if original.count(expected) != 1:
            raise SystemExit(f"Unexpected axial source: {expected!r}")
    guard = "!single" if args.variant == "multi" else "true"
    revised = original.replace(ANCHOR, HELPER + ANCHOR).replace(OLD, NEW.replace("USE_SHIFT", guard))
    patch = difflib.unified_diff(original.splitlines(True), revised.splitlines(True),
                                 "a/" + HEADER.as_posix(), "b/" + HEADER.as_posix())
    target = HERE / f"axial-{args.variant}.patch"
    target.write_bytes("".join(patch).encode("utf-8"))
    print(target)


if __name__ == "__main__":
    main()
