"""Read the paths in the pinned Figure 9. Save derived quantities only.

Optional dependency: pypdf==7.4.2. No network or OCR. Never read or write audio.
"""
import argparse
from pathlib import Path
from statistics import median

import numpy as np

from research.framework import provenance as ledger
from .fixture import EXTRA, PIXELS, Hammer

EXPECTED = "d6dc902d44184abaa7e88e6212937ef710fcfd61c4db21e1a02c374ae1a47ecb"
# Content-stream operator indices in the author's manuscript, PDF page 17.
# The narrow, dashed paths through the measurement markers are double-stroked.
# The thicker solid ones are the author's matched simulations. Key IDs come
# from the printed labels ordered by increasing peak-compression position.
DASHED = {1: 3952, 14: 2173, 32: 6421, 45: 343, 60: 5933, 75: 5172, 88: 7700}
SOLID = {1: 9716, 14: 10159, 32: 10516, 45: 10870, 60: 11416, 75: 11753, 88: 7418}
X0, Y0 = 1942.66, 2520.34
DX, DY = .8 / 1536, 60. / 1654


def combine(ops, start, pieces, duplicates):
    segments = []
    stroke = []
    for args, op in ops[start:]:
        if op == b"m":
            if stroke:
                raise ValueError("Multiple paths in stroke")
            stroke.append(tuple(map(float, args)))
        elif op == b"l":
            stroke.append(tuple(map(float, args)))
        elif op == b"S":
            if not stroke:
                raise ValueError("No stroke")
            segments.append(stroke)
            stroke = []
            if len(segments) == pieces * (2 if duplicates else 1):
                break
        elif op not in (b"re", b"f", b"f*", b"n", b"G"):
            raise ValueError(f"Unexpected graphic operator {op}")
    if duplicates:
        if segments[::2] != segments[1::2]:
            raise ValueError("Repeated strokes differ")
        segments = segments[::2]
    if len(segments) != pieces or any(a[-1] != b[0] for a, b in zip(segments, segments[1:])):
        raise ValueError("Broken curve")
    out = np.array([segments[0][0], *(p for segment in segments for p in segment[1:])], dtype=float)
    if abs(out[0, 0]-X0) > .1 or abs(out[0, 1]-Y0) > 1.1 or abs(out[-1, 1]-Y0) > 3.1:
        raise ValueError("Unexpected endpoints")
    return out


def read_document(path):
    import pypdf

    if pypdf.__version__ != "7.4.2" or ledger.digest(path) != EXPECTED:
        raise ValueError("Expected the pinned pypdf release and author's PDF")
    ops = pypdf.PdfReader(path).pages[16].get_contents().operations
    for start, end, col, origin, span, count in [(220, 240, 0, X0, 1536, 5), (283, 313, 1, Y0, 1654, 7)]:
        ticks = [float(args[col]) for args, op in ops[start:end+1] if op == b"m"]
        if len(ticks) != count or max(abs(ticks - (origin + np.linspace(0., span, count)))) > 1.1:
            raise ValueError("Axis does not match")
    for label, paths in (("marked", DASHED), ("solid", SOLID)):
        last = float("inf")
        for n, index in paths.items():
            measured = label == "marked"
            width = next(float(a[0]) for a, op in reversed(ops[:index]) if op == b"w")
            if width != (1. if measured else 6.578):
                raise ValueError("Unexpected line width")
            curve = combine(ops, index, 2 if measured else 7 if n == 45 else 4, measured)
            xmax = curve[:, 0].max()
            if xmax >= last:
                raise ValueError("Curve ordering differs from labels")
            last = xmax
            yield label, n, curve


def metrics(points, h):
    x = (points[:, 0] - X0) * DX
    f = (points[:, 1] - Y0) * DY
    turns = np.flatnonzero(x == np.max(x))
    j, k = turns[0], turns[-1]
    if not 0 < j <= k < len(x) - 1 or not np.isfinite(points).all():
        raise ValueError("Invalid reversal or nonfinite curve")

    def area(stop):
        return float(np.trapezoid(f[:stop], x[:stop]))

    # Vertical segments at the turn contribute no work. Preserve small
    # excursions in the marked path and report them instead of sorting x.
    work, net = area(j+1), area(len(x))
    inferred = 2 * work / h.speed**2
    # Perturb just the zero of the vertical axis by one drawing unit each
    # way, a sensitivity check, not a bound on the full digitization error.
    return dict(points=len(x), peak_mm=float(x[j]), force_N=float(f.max()),
                force_peak_mm=float(x[np.argmax(f)]), end_mm=float(x[-1]),
                turn_work_Nmm=work, net_work_Nmm=net, effective_g=inferred,
                added_g=inferred - h.mass*1000., speed_for_rig=float(np.sqrt(2 * work / (h.mass*1000. + 37.5))),
                vertical_sensitivity_g=float(2 * DY * (x[j] - x[0]) / h.speed**2),
                width_at_max_N=float(np.ptp(f[j:k+1])),
                spurious_reverse_mm=float(-sum(np.minimum(np.diff(x[:j+1]), 0.))),
                spurious_forward_mm=float(sum(np.maximum(np.diff(x[k:]), 0.))))


def run(pdf, inertia, dest):
    import json
    import pypdf

    d = json.loads(inertia.read_bytes())
    if (d["id"] != "R36b" or d["scripts"]["fixture.py"] != ledger.digest(Path(__file__).with_name("fixture.py"))
            or len(d["cases"]) != len(EXTRA)*len(PIXELS)):
        raise ValueError("Different upstream calculation")
    reference = {(r["number"], r["added_g"]): r["primary"] for r in d["cases"]}
    data = {"marked": {}, "solid": {}}
    for group, n, points in read_document(pdf):
        h = Hammer.graded(n)
        data[group][n] = metrics(points, h)
    scores = {}
    for group, records in data.items():
        scores[group] = {}
        for mass in EXTRA:
            errors = {}
            for k, field in (("peak_mm", "peak_mm"), ("force_N", "force"), ("force_peak_mm", "force_peak_mm"),
                             ("end_mm", "end_mm")):
                diffs = [abs(reference[n, mass][field] - r[k]) for n, r in records.items()]
                errors[k] = dict(median=median(diffs), maximum=max(diffs))
            scores[group][mass] = errors
    ledger.write_new(dest, dict(id="R36b-figure", data=data, scores=scores, inertia=ledger.digest(inertia),
                               document=EXPECTED, page=17, pypdf=pypdf.__version__, numpy=np.__version__,
                               script=ledger.digest(__file__), step_mm=DX, step_N=DY))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("pdf", "inertia", "out"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    run(args.pdf, args.inertia, args.out)
