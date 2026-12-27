"""Verify and compare A10k binary32 words without floating-point equality."""

from argparse import ArgumentParser
import json

import numpy as np

from . import run
from research.framework import observation, provenance

MODES = 88 * 8 * 2
PHASE = MODES + 88 + 3
ROW = PHASE + 3
X8 = (88 - 21) * 16 + 14
SIGN = 0x80000000
MAG = SIGN - 1


def require(test, reason):
    if not np.all(test):
        raise ValueError(reason)


def compare(a, b):
    """One count per observation time. Predicates are diagnostics, not state."""
    require(a.shape == b.shape and a.shape[-1] == ROW, "layout")
    left, right = a[..., :PHASE], b[..., :PHASE]
    changed = left != right
    numeric = changed & (((left | right) & MAG) != 0)
    dimensions = tuple(range(changed.ndim - 2))
    return dict(
        cases=changed.any(-1).sum(axis=dimensions).tolist(),
        words=changed.sum(-1).sum(axis=dimensions).tolist(),
        numeric=numeric.sum(-1).sum(axis=dimensions).tolist(),
        phase=(a[..., PHASE] != b[..., PHASE]).sum(axis=dimensions).tolist(),
    )


def read(root, name, previous):
    info = run.config(root, name)
    proof = observation.verify(**info)
    path = info["target"]
    coeff = np.fromfile(path / "coeff.bin", "<f4").reshape(len(run.RATES), 2, 88, 8, 3)
    require(np.isfinite(coeff), "coefficients")
    raw = np.memmap(path / "lanes.bin", "<u4", mode="r").reshape(len(run.RATES), 2, -1, ROW)
    require(np.isfinite(raw[..., :PHASE].view("<f4")), "nonfinite")
    i = len(run.RENDER) * 4
    j = i + len(run.INJECT) * 2
    main = raw[:, :, :i].reshape(len(run.RATES), 2, len(run.RENDER), 4, ROW)
    injected = raw[:, :, i:j].reshape(len(run.RATES), 2, len(run.INJECT), 2, ROW)
    released = raw[:, :, j:].reshape(len(run.RATES), 2, len(run.RELEASE), 4, ROW)
    if previous:
        old = previous / name
        files = json.loads((old / "finish.json").read_bytes())["outputs"]["lanes"]["files"]
        require(provenance.digest(old / "lanes.bin") == files["lanes.bin"], "old digest")
        reference = np.memmap(old / "lanes.bin", "<u4", mode="r").reshape(raw[:, :, :j].shape)
        require(reference == raw[:, :, :j], "k2 replication")
    return (main, injected, released), coeff, proof["result"]["outputs"]["lanes"]["files"]


def validate(name, recordings, coeff):
    main, injected, released = recordings
    fixed = name.endswith("36")
    times = np.array([0, 1, 9, 73])
    for samples, grid in ((main, run.RENDER), (released, run.RELEASE)):
        require((samples[..., 0, :PHASE] & MAG) == 0, "nonzero before note")
        require(((samples[..., 1, :MODES] & MAG) != 0).any(-1), "no first drive")
        phase = (np.array([g[0] for g in grid])[:, None] + times) % 64
        require(samples[..., PHASE] == (phase if fixed else 64), "phase")
    expected = (coeff[..., 0] < 0) & (coeff[..., 1] > 0) & (coeff[..., 2] > 0)
    if name != "off":
        expected[:, :, :89 - 21] = False
    if name.startswith("entry"):
        expected[:] = False
    first = main[:, :, run.RENDER.index((1, 0, -1, 0, 1)), 0, :MODES]
    require(first[..., ::2] == 0, "x at rest")
    require(first[..., 1::2] == np.where(expected, SIGN, 0).reshape(first[..., 1::2].shape), "v sign")
    require(injected[:, 0] == injected[:, 1], "receiver-only backend change")
    for i, (phase, cut, axis, bits, flush) in enumerate(run.INJECT):
        before, after = injected[:, :, i, 0], injected[:, :, i, 1]
        require(before[..., X8 + axis] == bits, "injection changed")
        require(injected[:, :, i, :, PHASE] == (phase if fixed else 64), "injection phase")
        require(before[..., PHASE + 1] == (bits == 0 if name == "zero" else True), "silent")
        require(before[..., PHASE + 2] == ((bits & MAG) == 0 if fixed else 2), "atRest")
        # A closed base skips the update, retaining even subnormal bits.
        # Fixed-clock retirement at 0, 51 or 1 occurs only at zero lift.
        retained = bool(bits & MAG) and (
            (name in ("entry", "base") and cut == 64)
            or (not flush and not (fixed and (-phase) % 64 < cut))
        )
        require(((after[..., :MODES] & MAG) != 0).any(-1) == retained, "unexpected subnormal")
    present = ((injected[..., 1, :MODES] & MAG) != 0).any(-1)
    delta = main[:, 0, ..., :PHASE].view("<f4").astype("f8") - main[:, 1, ..., :PHASE].view("<f4")
    return dict(
        first_negative=expected[:, 0].sum(axis=(1, 2)).tolist(),
        tuned=(coeff[:, 0, ..., 2] != 0).sum(axis=(1, 2)).tolist(),
        widths=compare(main[:, 0], main[:, 1]),
        widths_peak=float(np.abs(delta).max()),
        nonzero_injected_after=present.sum(axis=(0, 1)).reshape(3, 3, 2, 6, 2).sum(axis=(2, 3)).tolist(),
    )


def study(root, previous=None):
    banks, models, pairs = {}, {}, {}
    reference = None
    for name in run.NAMES:
        banks[name], coeff, files = read(root, name, previous)
        if reference is None:
            reference = files["coeff.bin"]
        require(reference == files["coeff.bin"], "changed coefficients")
        models[name] = dict(files=files, **validate(name, banks[name], coeff))
    for left, right in zip(run.NAMES[::2], run.NAMES[1::2], strict=True):
        main, injected, released = banks[left]
        other, trial, extra = banks[right]
        data = dict(main=compare(main, other), released=compare(released, extra), injected=compare(injected, trial))
        for label in ("main", "released", "injected"):
            require(not any(data[label]["numeric"] + data[label]["phase"]), f"{left} {label}")
        if right.startswith("entry"):
            # On reclosure the MIDI 88 course stays asleep unless struck.
            for index, row in enumerate(run.RELEASE):
                if row[3] != 88:
                    require(released[0, :, index, :, X8 + 1] == SIGN, "lost negative zero")
                    require(extra[0, :, index, :, X8 + 1] == 0, "lost positive zero")
            require(data["released"]["words"][1:] == [8, 8, 8], "unexpected release difference")
            require(data["main"]["words"][1:] == [0, 0, 0], "unexpected first-drive difference")
        else:
            require((main[..., :PHASE] != other[..., :PHASE]).sum() ==
                    (main[..., X8 + 1] != other[..., X8 + 1]).sum(), "difference outside MIDI 88 v8")
        pairs[left + "/" + right] = data
    return dict(rates=run.RATES, models=models, pairs=pairs, replicated=previous is not None,
                check=provenance.digest(__file__))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--previous")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    root = run.destination(args.name)
    result = study(root, run.destination(args.previous) if args.previous else None)
    if args.save:
        provenance.write_new(root / "summary.json", result)
    print(json.dumps(result["pairs"], indent=1))
