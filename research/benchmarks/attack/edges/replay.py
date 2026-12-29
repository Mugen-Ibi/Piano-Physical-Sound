"""Audit R41c saved source identities, both builds and positive controls without running C++."""

import json
from hashlib import sha256
from zipfile import ZipFile

import check

ARCHIVE = check.ROOT / "research/measurements/rd07/first-step-edges.zip"
EXPECTED = "f1e97bd38e506220767167f053172a924d898c3440c42c72e060d2e9fcb57ce4"


def evaluate(archive, phase):
    def raw(name):
        return archive.read(phase + "/" + name)

    sig = json.loads(raw("manifest.json"))
    check.require((sig["base"], sig["tools"]) == (check.BASE, check.TOOLS), "Revision changed")
    for k, d in sig["source"].items():
        check.require(check.digest(check.HERE / k) == d, "Runner changed: " + k)
    for k, d in sig["artifacts"].items():
        check.require(sha256(raw(k)).hexdigest() == d, "Artifact changed: " + k)
    rows = json.loads(raw("rows.json"))
    for width in check.WIDTHS:
        table = check.read_rows(raw(width + ".csv").decode())
        check.validate(table)
        check.require(rows[width] == table, "Summary mismatch")
        ordinary = [r for r in table if r["group"] != "mutant"]
        check.require(
            len(table) == 33 and len(ordinary) == 32 and sum(r["total"] for r in ordinary) == 17600560,
            "Missing test",
        )
    check.require(rows["sse2"] == rows["avx2"], "Divergent counts between builds")
    print(phase, "matched both widths with positive controls")
    state = next(t for t in rows["sse2"] if t["mxcsr"] == "1f80" and t["group"] == "original")
    return state, {k: v for k, v in sig["artifacts"].items() if k.endswith((".cpp", ".h", ".inc"))}


if __name__ == "__main__":
    check.require(check.digest(ARCHIVE) == EXPECTED, "Archive mismatch")
    with ZipFile(ARCHIVE) as archive:
        win, wsrc = evaluate(archive, "trial2")
        linux, lsrc = evaluate(archive, "linux1")
        check.require(wsrc == lsrc, "Different generated code")
        print("Nearest baseline count changes, Linux minus Windows")
        print({k: linux[k] - win[k] for k in ("no_contact", "single", "seven", "stalls", "at_limit", "total")})
