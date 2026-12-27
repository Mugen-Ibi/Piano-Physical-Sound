"""Read-only cross-check of known k1 / o1 traces. Run from the repository root."""

import hashlib
import json
from pathlib import Path

import numpy as np


ROOT = Path("artifacts/rd07/trace41")
K, O = ROOT / "k1", ROOT / "o1"
HOP, BLOWS, MIDI = 257, 127, 53
END = HOP * BLOWS


def checked(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(path)
    return path


def first(mask):
    i = int(np.flatnonzero(mask)[0])
    return [i, i // HOP + 1, i % HOP]


def side(raw, detail):
    # Old frame 256 -> new frame 0. A missing last contact row is not a zero gap.
    x = raw.reshape(BLOWS, HOP, 14)
    nxt = x[1:, 0].astype(float)
    old = x[:-1, -1].astype(float)
    active = old[:, 3] > 0
    dt = float(np.float32(1 / 48000))
    np.testing.assert_array_equal(nxt[:, 3], dt)
    np.testing.assert_array_equal(nxt[:, 1], 0)
    u = nxt[:, 9] - nxt[:, 0] / dt
    for name, values in [
        ("live", active), ("final_force", old[:, 7]), ("new_speed", nxt[:, 9]),
        ("new_point_speed", u), ("new_first_force", nxt[:, 7]),
        ("new_second_force", x[1:, 1, 7]),
    ]:
        np.testing.assert_array_equal(values, detail[name])

    # Compare the implied end penetration to observed next compression within blows.
    c = x[:, :, 0].astype(float) - x[:, :, 2].astype(float) * x[:, :, 7]
    err = np.abs(c[:, :-1] - x[:, 1:, 1])[x[:, 1:, 3] > 0].max()
    end = c[:-1, -1]
    f = np.float32
    mass = f(.012) + (f(.0037) - f(.012)) * (f(MIDI - 21) / f(87))
    vh = x[:-1, :, 9]
    after = vh - x[:-1, :, 3] * x[:-1, :, 7] / mass
    work = dt * np.sum((vh.astype(float) + after) * x[:-1, :, 7], axis=1) / 2
    np.testing.assert_allclose(work, detail["work_J"], atol=1e-16, rtol=1e-14)
    return dict(first_work_J=float(work[0]), first_end_J=detail["end_J"][0],
                max_inside_error_m=float(err),
                unloaded_positive_end=[int(i + 1) for i in np.flatnonzero(
                    active & (old[:, 7] == 0) & (end > 0))],
                boundaries={str(i + 1): dict(last_loaded_offset=detail["last_positive"][i],
                    end_mm=float(end[i] * 1000) if active[i] else None,
                    old_N=float(old[i, 7]), new_m_s=float(nxt[i, 9]), point_m_s=float(u[i]),
                    first_N=float(nxt[i, 7]), second_N=float(x[i + 1, 1, 7]))
                    for i in (90, 123)})


def prefix(data, n):
    rows = {}
    for key, d in data.items():
        u, v, loaded = (np.asarray(d[name][:n]) for name in ("new_point_speed", "new_speed", "loaded"))
        rows[key] = dict(R=float(np.sqrt(np.sum(u**2) / np.sum(v**2))),
                         loaded=int(loaded.sum()), joint=int(np.count_nonzero(loaded & (u < -v))))
    return {key: dict(**rows[key], rank_R=1 + sum(a["R"] > rows[key]["R"] for a in rows.values()))
            for key in ("52", "53", "54", "65")}


def pair(w, l):
    diff = np.abs(w[:, 7].astype(float) - l[:, 7])
    events = {str(t): first(diff > t) for t in (0, .001, .1, 1, 10)}
    for k, name in ((0, "free"), (8, "xh"), (9, "vh"), (12, "drive")):
        events[name] = first(w[:, k] != l[:, k])
    events["active"] = first(w[:, 3] != l[:, 3])
    events["positive"] = first((w[:, 7] > 0) != (l[:, 7] > 0))
    np.testing.assert_array_equal(w[::HOP, 9], l[::HOP, 9])
    same = np.all(w[:, :7].view("<u4") == l[:, :7].view("<u4"), axis=1)
    np.testing.assert_array_equal(diff[same], 0)
    d = diff.reshape(BLOWS, HOP)
    return dict(events=events, first_diff_N=float(diff[events["0"][0]]),
                peak=first(diff == diff.max()), peak_N=float(diff.max()),
                previous_peak_offset=int(d[123].argmax()), previous_peak_N=float(d[123].max()),
                first_two_share=float(np.sum(d[:, :2]**2) / np.sum(d**2)))


def audit():
    meta = json.loads(checked(O / "summary.json",
        "c99e61f4fe40c972ae5f7c94aee5077b1d625ad1afae1f61b2635897aa16d899").read_bytes())
    k1 = json.loads(checked(K / "summary-v2.json", meta["inputs"]["reference"]).read_bytes())
    traces = {}
    result = {}
    for os in ("win", "linux"):
        path = checked(K / os / "control/observed.bin", meta["inputs"]["observers"][os])
        traces[os] = np.memmap(path, mode="r", dtype="<f4").reshape(2, -1, 88, 14)[:, :END, MIDI - 21]
    for i, width in enumerate(meta["inputs"]["widths"]):
        report = pair(traces["win"][i], traces["linux"][i])
        for os in traces:
            name = f"{os}-{width}"
            data = json.loads(checked(O / (name + ".json"), meta["files"][name]).read_bytes())
            report[os] = side(traces[os][i], data["53"])
            if os == "win":
                report["prefix"] = {n: prefix(data, n) for n in (71, 126)}
        report["pcm_max"] = {mode: v["all"]["maximum"] for mode, v in k1["pcm"][width].items()}
        report["force_max"] = {r["midi"]: r["fields"]["F"]["maximum"]
                               for r in k1["trace"][width]["rows"] if r["midi"] in (52, 53, 54, 65)}
        result[width] = report
    return result


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
