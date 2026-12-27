"""Independent spectral check of the archived R47a response, with no study imports."""

import csv
import gzip
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

SOURCE = Path("artifacts/rd07/duplex47/a1")
DEST = Path("artifacts/rd07/duplexaudit")
DIGEST = "9c9e8a725328fb0a5160f1165c4c8e7bc4f460adad34bccc31d9068a9e572c63"
KEYS = range(62, 109)
MS = [0, 20, 200, 220, 400, 420, 600]
WINDOWS = [(0, 20), (20, 200), (220, 400), (420, 600)]
RATES = [0, 44100, 48000, 88200, 96000]
CENTS = {
    "main": [], "tuned": [], "nominal": [0] * 3, "flat": [-100] * 3,
    "offset": [50] * 3, "sharp": [190] * 3,
    **{arm: [37.5, 50, 62.5] for arm in ("spread", "half", "double")},
}
PEAK_TOL = 1e-11


def checked(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(path)
    return raw


def load():
    report = json.loads(checked(SOURCE / "summary.json", DIGEST))
    inputs = json.loads(checked(SOURCE / "inputs.json", report["inputs"]["inputs"]))
    archive = gzip.decompress(checked(SOURCE / "responses.json.gz", report["archive"]))
    if sha256(archive).hexdigest() != report["responses"]:
        raise ValueError("raw response digest")
    # Round the exported decimal representations back to native single precision.
    notes = {str(k): {} for k in KEYS}
    for table, fields in [("scale", "strings f b length"), ("modes", "n fn wire bridge wire1 wire2 wire3")]:
        raw = checked(SOURCE / "native" / (table + ".csv"), inputs["grid"]["export"][table])
        for row in csv.DictReader(raw.decode("ascii").splitlines()):
            if row["key"] in notes and row.get("n", "2") == "2":
                note = notes[row["key"]]
                for col in fields.split():
                    if col in note:
                        raise ValueError("duplicate key")
                    note[col] = float(np.float32(row[col]))
    data = json.loads(archive)
    if notes != inputs["parameters"] or data.keys() != notes.keys():
        raise ValueError("native parameters or key coverage")
    return notes, data, report


def modes(note, arm):
    f, b, fn = note["f"], note["b"], note["fn"]
    main = [fn * 2 ** (note[f"wire{i}"] / 1200) for i in (1, 2, 3)]
    tails = [fn] * 3 if arm == "tuned" else [2 * f * 2 ** (d / 1200) for d in CENTS[arm]]
    # Solve for the *length fraction* u. Compare M*(frequency/n)^2 with the
    # ideal stiff second partial to avoid introducing native fn rounding twice.
    ideal = 2 * f * np.sqrt((1 + 4 * b) / (1 + b))
    ratios = []
    for freq in tails:
        u = brentq(lambda x: (1 + b) * (freq / f) ** 2 * x**4 - x**2 - b, 0.1, 1.0, xtol=1e-15)
        ratios.append(u * (2 * freq / ideal) ** 2)
    factor = {"half": 0.5, "double": 2}.get(arm, 1)
    loss = np.array([1] * 3 + [factor] * len(tails)) * note["wire"]
    port = np.sqrt(note["bridge"] * np.array([1] * 3 + ratios) / 3)
    return np.array(main + tails), loss, port


def spectrum(freq, loss, port, fs):
    # Collapse identical rear strings onto the only driven direction.
    if len(freq) > 3 and np.ptp(freq[3:]) == 0:
        freq, loss = freq[:4], loss[:4]
        port = np.r_[port[:3], np.linalg.norm(port[3:])]
    z = np.zeros(len(port), complex)
    z[:3] = 1j / np.sqrt(3)
    free = -loss - 2j * np.pi * (freq - freq.mean())
    if fs:
        rotation = np.exp(free / fs)
        g = np.linalg.norm(port)
        axis = port / g
        damping = np.exp(-g**2 / fs)
        step = np.diag(rotation) + (damping - 1) * np.outer(axis, axis * rotation)
        out = np.sqrt(-np.expm1(-2 * g**2 / fs)) * axis * rotation
        wire = -np.expm1(-2 * loss / fs)
    else:
        step = np.diag(free) - np.outer(port, port)
        out, wire = np.sqrt(2) * port, 2 * loss
    roots, vectors = np.linalg.eig(step)
    if fs:
        roots = fs * np.log(roots)
    if not np.all(roots.real < 0):
        raise ValueError("unstable roots")
    coeff = vectors * np.linalg.solve(vectors, z)
    pair = roots.conj()[:, None] + roots
    board = out @ coeff
    heats = np.array([np.outer(board.conj(), board), coeff.conj().T @ (wire[:, None] * coeff)])

    def heat(a, b):
        # Closed interval integral or geometric sum from scratch, including late windows.
        integral = np.exp(pair * a) * np.expm1(pair * (b - a))
        integral /= np.expm1(pair / fs) if fs else pair
        return np.sum(heats * integral, axis=(1, 2)).real

    def state(t):
        energy = abs(coeff @ np.exp(roots * t)) ** 2
        return np.r_[energy[:3].sum(), energy[3:].sum(), heat(0, t)]

    return state, heat, pair, coeff[3:].conj().T @ coeff[3:], np.linalg.cond(vectors)


def peak(pair, weight, stop=0.6):
    """Bound unseen maxima using the linear interpolation remainder on each interval."""
    curvature = np.sum(abs(weight) * abs(pair) ** 2)

    def values(t):
        return (np.exp(np.outer(t, pair)) @ weight.ravel()).real

    width = stop / 64
    x = np.linspace(0, stop, 65)
    y = values(x)
    best = int(np.argmax(y))
    high, when = y[best], x[best]
    left, a, b = x[:-1], y[:-1], y[1:]
    while len(left):
        keep = np.maximum(a, b) + curvature * width**2 / 8 > high + PEAK_TOL
        if not keep.any():
            break
        left, a, b = left[keep], a[keep], b[keep]
        width /= 2
        mid = left + width
        c = values(mid)
        index = int(np.argmax(c))
        if c[index] > high:
            high, when = c[index], mid[index]
        left, a, b = np.r_[left, mid], np.r_[a, c], np.r_[c, b]
    return high, when


def audit():
    notes, archived, report = load()
    peaks, flows, errors = {}, {}, {}
    for fs in RATES:
        tag = str(fs) if fs else "continuous"
        worst = np.zeros(8)
        for key, note in notes.items():
            if archived[key].keys() != CENTS.keys():
                raise ValueError("case coverage")
            for arm in CENTS:
                ref = archived[key][arm]
                inputs = modes(note, arm)
                for field, v in zip(("hz", "loss", "port"), inputs, strict=True):
                    np.testing.assert_allclose(v, ref[field], rtol=1e-13, atol=0)
                state, heat, pair, weight, cond = spectrum(*inputs, fs)
                run = ref["runs"][tag]
                states = np.array([state(t / 1000) for t in MS])
                expected = np.array([run["state"][str(t)][:4] for t in MS])
                flow = np.array([heat(a / 1000, b / 1000)[0] for a, b in WINDOWS])
                target = [run["flow"][f"{a}-{b}"] for a, b in WINDOWS]
                err = np.r_[abs(states - expected).max(axis=0), abs(states.sum(axis=1) - 1).max(),
                            abs(flow - target).max(), abs(10 * np.log10(flow / target)).max(), cond]
                if not np.isfinite(err).all() or err[:6].max() > 1e-8 or err[6] > 1e-5:
                    raise ValueError((tag, key, arm, err))
                worst = np.maximum(worst, err)
                if fs:
                    continue
                flows.setdefault(arm, []).append(flow)
                if arm != "main":
                    high, when = peak(pair, weight)
                    sampled = states[:, 1].max()
                    if high + PEAK_TOL < sampled:
                        raise ValueError("missed peak")
                    peaks.setdefault(arm, {})[key] = dict(peak=high, seconds=when, sampled=sampled)
        names = "main tail bridge wire balance window window_db eigenvector_condition"
        errors[tag] = dict(zip(names.split(), worst, strict=True))
    results = {}
    for arm, rows in peaks.items():
        high, sampled = [np.array([r[field] for r in rows.values()]) for field in ("peak", "sampled")]
        db = 10 * np.log10(np.array(flows[arm]) / flows["main"])
        counts = (abs(db) > 1).sum(axis=0).tolist()
        ref = report["continuous"][arm]["flow_change_db"]
        if counts != [ref[f"{a}-{b}"]["above"] for a, b in WINDOWS]:
            raise ValueError("threshold counts")
        results[arm] = dict(peak_median=np.median(high), sampled_median=np.median(sampled),
                            peak_max=high.max(), peak_key=KEYS[int(high.argmax())],
                            peak_to_sampled_median=np.median(high / sampled),
                            peak_to_sampled_max=max(high / sampled), above_1db=counts)
    late = {}
    for i, key in enumerate(notes):
        a, b = [flows[arm][i][-1] for arm in ("main", "spread")]
        hz = modes(notes[key], "spread")[0]
        late[key] = dict(main=a, spread=b, change=b - a, db=10 * np.log10(b / a),
                         low_tail_cents=1200 * np.log2(hz[3] / hz[1]))
    return dict(source_sha256=DIGEST, max_errors=errors, windows_ms=WINDOWS, results=results,
                peak_tolerance=PEAK_TOL, peaks_0_600ms=peaks, spread_420_600ms=late)


if __name__ == "__main__":
    result = audit()
    DEST.mkdir(parents=True, exist_ok=True)
    path = DEST / "audit.json"
    raw = json.dumps(result, sort_keys=True, allow_nan=False, indent=2).encode("ascii")
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(raw)
    checked(path, sha256(raw).hexdigest())
    print(path, sha256(raw).hexdigest())
