"""Independent R45e audit. No imports from the measurement pipeline."""

import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
RUN = ROOT / "artifacts/rd07/wire45/e1"
CASES = ("control", "curve")
STAGES = ("shape", "loaded", "held", "tint", "coherent")
TIMES = (200, 400, 600)


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(case):
    proof = json.loads((RUN / "proof.json").read_bytes())["observations"][case]
    earlier = ROOT / "artifacts/rd07/mechanism45/checked" / case / "trace.bin"
    known = json.loads((ROOT / "research/measurements/rd07/mechanism-rebuild.json").read_bytes())
    check(digest(earlier) == known["hashes"][case] == proof["prior"], "R45a")
    # Read the speed and force from R45a. No signal processing on acoustic channels.
    records = np.memmap(earlier, "<f4", mode="r").reshape(176, 3 + 11520 * 13)
    path = RUN / case / "states.f32"
    check(digest(path) == proof["files"]["states.f32"], "states")
    with path.open("rb") as f:
        for i, row in enumerate(records[:96]):
            head = np.fromfile(f, "<f4", 5)
            key, cmd = i // 2 + 21, (12, 111)[i % 2]
            count, n = 1 + (key >= 29) + (key >= 41), int(head[4])
            check(head[:3].tobytes() == row[:3].tobytes(), "R45a launch")
            check(
                head.tolist() == [key, cmd, row[2], count, n] and 1 < n <= 96, "header"
            )
            table = np.fromfile(f, "<f4", 15 * n).reshape(n, 15)
            check(
                np.all(np.diff(table[:, 0]) > 0) and table[-1, 0] >= 4000,
                "band coverage",
            )
            force = np.fromfile(f, "<f4", 1200)
            check(force.min() >= 0 and force.max() > 0, "invalid force")
            prior = row[13 : 3 + 11520 * 11 : 11]
            check(
                force.tobytes() == prior[:1200].tobytes() and not prior[1200:].any(),
                "force",
            )
            state = np.fromfile(f, "<f4", 32 * n).reshape(4, n, 4, 2)
            check(not state[:, :, count:3].any(), "inactive wire")
            yield head, table, force, state
        check(not f.read(1), "trailing bytes")


def response(table, count, force):
    """DTFT at actual modal angles and exponential sum in the coupled eigenbasis."""
    index = [*range(count), 3]
    c = table[:, 7::2][:, index]
    s = table[:, 8::2][:, index]
    # Use v + i omega*q, i.e. counterclockwise motion.
    r = c + 1j * s
    t = np.flatnonzero(force)
    weights = force[t] / force.sum()
    theta = np.arctan2(s, c)
    shape = np.einsum("ijk,k->ij", np.exp(-1j * theta[:, :, None] * t), weights)
    # Per-mode phase is immaterial to the incoherent ratio.
    g = table[:, 1, None]
    shape *= g
    op = np.eye(count + 1) * r[:, None, :]
    op[:, :count, :count] -= table[:, 2, None, None] * r[:, None, :count]
    lam, basis = np.linalg.eig(op)
    check(np.all(np.abs(lam) < 1), "unstable")
    drive = np.linalg.solve(basis, np.ones_like(lam)[:, :, None])[:, :, 0]
    # Each kick at index t has completed N - t steps by stop N.
    powers = np.exp(np.log(lam)[:, :, None] * (1200 - t))
    first = drive * np.einsum("ijk,k->ij", powers, force[t])
    stops = np.array([1200, 9600, 19200, 28800])
    modes = first * lam ** (stops[:, None, None] - 1200)
    actual = g * np.einsum("ijk,tik->tij", basis, modes)
    return shape, actual


def ratio(table, state, tint=False, coherent=False, before=False):
    p, h = table[:, 5:7].T if tint else table[:, 3:5].T
    projected = state * p[:, None]
    projected[:, -1] = state[:, -1] * h
    if before:
        # tx at the bridge tap precedes common loss. Invert its summed action.
        projected[:, :-1] /= 1 - (state.shape[1] - 1) * table[:, 2, None]
    if coherent:
        projected = projected.sum(axis=1, keepdims=True)
    power = projected.real**2 + projected.imag**2
    lo, mid, hi, end = np.searchsorted(table[:, 0], (250, 1500, 2000, 4000))
    return 10 * (
        np.log10(power[max(1, hi) : end].sum())
        - np.log10(power[max(1, lo) : mid].sum())
    )


def metrics(tab, shape, states):
    baseline = [ratio(tab, shape), ratio(tab, states[0])]
    return np.array(
        [
            baseline
            + [
                ratio(tab, z),
                ratio(tab, z, True),
                ratio(tab, z, True, True),
                ratio(tab, z, True, True, True),
                ratio(tab, z, False, True),
            ]
            for z in states[1:]
        ]
    )


def measure(record):
    header, table, force, state = (x.astype(float) for x in record)
    count = int(header[3])
    shape, actual = response(table, count, force)
    native = (state[..., 1] + 1j * state[..., 0])[:, :, [*range(count), 3]]
    err = np.linalg.norm(actual - native, axis=(1, 2)) / np.linalg.norm(
        native, axis=(1, 2)
    )
    instant = ratio(table, table[:, 1, None] * np.ones_like(shape))
    return (
        metrics(table, shape, native),
        metrics(table, shape, actual),
        err.max(),
        instant,
    )


def peak(values):
    return float(np.max(np.abs(values)))


def dominance(width):
    parts = np.abs(np.diff(width, axis=-1, prepend=0.0))
    return parts[..., 0] > np.maximum(2.0, parts[..., 1:].max(axis=-1))


def main():
    summary_path = RUN / "report/summary.json"
    summary = json.loads(summary_path.read_bytes())
    receipt = json.loads((RUN / "report/finish.json").read_bytes())
    check(receipt["summary"] == digest(summary_path), "report receipt")
    check(summary["probe"] == digest(RUN / "proof.json"), "probe receipt")
    check(
        summary["source"] == "343395634626770e59993156249754617a36f763", "wrong engine"
    )
    rows = RUN / "report/rows.json"
    check(digest(rows) == summary["rows"], "rows receipt")
    report = json.loads(rows.read_bytes())
    data = {case: list(read(case)) for case in CASES}
    for i, (a, b) in enumerate(zip(*data.values(), strict=True)):
        check(a[1].tobytes() == b[1].tobytes(), "curve changed a coefficient")
        if i % 2:
            check(
                all(x.tobytes() == y.tobytes() for x, y in zip(a, b, strict=True)),
                "strong",
            )
        else:
            check(a[0][2] < b[0][2], "weak speed")
            check(np.array_equal(a[1][:, :5], data["control"][i + 1][1][:, :5]), "base")
            check(
                np.array_equal(a[1][:, 7:], data["control"][i + 1][1][:, 7:]), "motion"
            )

    verification = {"rows_sha256": digest(rows), "strong_equal": 48, "weak_faster": 48}
    widths, spectral_widths = {}, {}
    for case, records in data.items():
        native, spectral, errors, instant = zip(
            *(measure(rec) for rec in records), strict=True
        )
        x, y = np.array(native), np.array(spectral)
        features = report["features"][case]
        observed = np.array(
            [
                [[f["windows"][str(ms)][s] for s in STAGES] for ms in TIMES]
                for f in features
            ]
        )
        check(
            peak(np.array(instant) - [f["impulse"] for f in features]) < 1e-10,
            "impulse",
        )
        pairs = report["pairs"][case]
        w = widths[case] = x[1::2] - x[::2]
        ws = y[1::2] - y[::2]
        spectral_widths[case] = ws
        parts = np.diff(w[:, :, :5], axis=-1, prepend=0.0)
        interaction = w[:, :, 4] - w[:, :, 3] - w[:, :, 6] + w[:, :, 2]
        key, time = np.unravel_index(np.argmax(np.abs(interaction)), interaction.shape)
        check(
            peak(np.diff(np.array(instant).reshape(48, 2))) == 0, "instantaneous width"
        )
        results = {
            "max_state_relative_error": float(max(errors)),
            "max_native_ratio_error_db": peak(x[:, :, :5] - observed),
            "max_spectral_ratio_error_db": peak(y[:, :, :5] - observed),
            "max_spectral_width_error_db": peak(ws[:, :, :5] - w[:, :, :5]),
            "max_pre_loss_ratio_change_db": peak(x[:, :, 5] - x[:, :, 4]),
            "max_pre_loss_width_change_db": peak(w[:, :, 5] - w[:, :, 4]),
            "max_tint_interference_interaction_db": peak(interaction),
            "interaction_peak_key_ms": [int(key) + 21, TIMES[time]],
            "max_bass_200_interaction_db": peak(interaction[:24, 0]),
        }
        for label, value in (("width", w[:, :, :5]), ("part", parts)):
            prior = np.array(
                [
                    [[pairs[str(k)][str(ms)][label][s] for s in STAGES] for ms in TIMES]
                    for k in range(21, 69)
                ]
            )
            results["max_" + label + "_error_db"] = peak(value - prior)
            check(peak(value - prior) < 1e-9, label)
        check(results["max_native_ratio_error_db"] < 1e-9, "ratio")
        check(
            abs(max(errors) - summary["checks"][case]["max_relative_l2"]) < 1e-10, "L2"
        )
        winners = dominance(w[:, :, :5])
        results["not_always_shape"] = (
            21 + np.flatnonzero(~winners.all(axis=1))
        ).tolist()
        check(
            np.array_equal(winners, dominance(ws[:, :, :5])),
            "precision changed priority",
        )
        alt = w[:, :, [0, 1, 2, 6, 4]]
        check(np.array_equal(winners, dominance(alt)), "order changed priority")
        for start, label in ((0, "21-44"), (24, "45-68")):
            q = winners[start : start + 24].sum(axis=0).tolist()
            results[label] = q
            for i, ms in enumerate(TIMES):
                row = summary["models"][case][label][str(ms)]
                check(q[i] == row["largest"]["shape"], "priority")
        verification[case] = results

    delta = widths["curve"] - widths["control"]
    independent = spectral_widths["curve"] - spectral_widths["control"]
    check(
        np.array_equal(np.sign(delta[:, :, :5]), np.sign(independent[:, :, :5])),
        "change sign",
    )
    for j, label in ((0, "21-44"), (24, "45-68")):
        change = delta[j : j + 24, 0]
        flips = j + np.flatnonzero(change[:, 0] * change[:, 4] < 0)
        verification[label] = {
            "median_shape_change_db": float(np.median(change[:, 0])),
            "median_coherent_change_db": float(np.median(change[:, 4])),
            "coherent_shape_sign_disagreement": {
                str(21 + k): [delta[k, 0, 0], delta[k, 0, 4], independent[k, 0, 4]]
                for k in flips
            },
        }
    print(json.dumps(verification, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
