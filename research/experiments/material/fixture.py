"""R36b. Resolve the inertia of a rigid hammer rig separately from the piano.

Primary solution: dimensionless lag, Radau. Second solution: SI-compatible
mm, ms, g, N force derivative, DOP853. The drawing is an approximate reading.
"""
import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

from research.framework import provenance as ledger
from .published import Hammer

# Horizontal readings on the author's Figure 9. (x at turn, x at peak force).
PIXELS = {1: (494, 486), 14: (465, 456), 32: (434, 428), 45: (419, 411),
          60: (401, 395), 75: (385, 381), 88: (378, 372)}
MM_PER_PIXEL = .8 / (519 - 290)
EXTRA = (0., 4.5, 33., 37.5)
LIMITS = {"force": 1e-4, "peak_mm": 1e-5, "force_peak_mm": 1e-5, "end_mm": 1e-5,
          "duration_ms": 1e-5, "restitution": 1e-5, "energy_ratio_error": 1e-6}


def graded_rig(n, added):
    h = Hammer.graded(n)
    if not np.isfinite(added) or added < 0:
        raise ValueError("Negative or non-finite fixture mass")
    return replace(h, mass=h.mass + added / 1000.)


def independent(h):
    """Advance signed force until falling through zero. Time unit is ms."""
    mass, tau = 1000. * h.mass, 1000. * h.tau
    start_energy = .5 * mass * h.speed**2

    def dynamics(t, state):
        x, v, f, work = state
        x = max(x, 0.)
        fp = h.f0 * h.power * x**(h.power - 1.) * v + (h.stiffness * x**h.power - f) / tau
        return v, -f / mass, fp, f * v

    def turn(t, y):
        return y[1]

    def maximum(t, y):
        return dynamics(t, y)[2]

    def detach(t, y):
        return y[2]

    turn.direction = maximum.direction = detach.direction = -1
    turn.terminal = detach.terminal = True

    def advance(t, y, events):
        s = solve_ivp(dynamics, (t, 100.), y, method="DOP853", events=events,
                      rtol=2e-11, atol=2e-13, max_step=.005)
        if not s.success or any(len(e) != 1 for e in s.t_events):
            raise ValueError("Missing or ambiguous force peak, turn or separation")
        return s

    up = advance(0., (0., h.speed, 0., 0.), (turn, maximum) if h.epsilon else (turn,))
    down = advance(up.t[-1], up.y[:, -1], (detach,))
    xt, _, ft, wt = up.y[:, -1]
    xf, _, ff, _ = up.y_events[-1][0]
    xe, ve, _, we = down.y[:, -1]
    # In the elastic limit the two maxima coincide. With vanishingly small
    # memory, their height difference can be below floating-point resolution.
    if not (down.t[-1] > up.t[-1] >= up.t_events[-1][0] > 0 and min(ft, ff, xt, xf) > 0 and ve < 0):
        raise ValueError("Invalid unilateral contact")
    if h.epsilon and (ff < ft - 1e-10 or xf > xt + 1e-12):
        raise ValueError("Peak precedes reversal but has a smaller force or greater displacement")
    err = max(abs(wt - start_energy), abs(we + .5 * mass * ve**2 - start_energy)) / start_energy
    result = dict(force=ff, force_peak_mm=xf, peak_mm=xt, end_mm=xe, restitution=-ve / h.speed,
                  duration_ms=down.t[-1], energy_ratio_error=err, energy_Nmm=start_energy,
                  turn_work_Nmm=wt, net_work_Nmm=we)
    return {k: float(v) for k, v in result.items()}


def test_case(n, extra):
    h = graded_rig(n, extra)
    ref = h.solve()
    primary = dict(ref.values)
    # Acceleration at the peak does not vanish. Find the contact state again
    # with the primary solver's dense output and independent peak locator.
    from scipy.optimize import minimize_scalar
    end = primary.pop("duration") / h.time

    def negative(t):
        x, _, lag = ref.solution(t)
        return -h.f0 * ((1 - h.epsilon) * max(0., x)**h.power + h.epsilon * lag) * h.length**h.power

    peak = minimize_scalar(negative, method="bounded", bounds=(0., end), options={"xatol": 1e-12})
    if not peak.success or abs(-peak.fun - primary["force"]) > 1e-6:
        raise ValueError("Different peak bounds gave different maxima")
    primary.update(force_peak_mm=float(h.length * ref.solution(peak.x)[0]), duration_ms=end * h.time * 1000.)
    check = independent(h)
    errors = {k: abs(check[k] - primary.get(k, 0.)) for k in LIMITS}
    if any(not np.isfinite(v) or v > LIMITS[k] for k, v in errors.items()):
        raise ValueError(f"Reference discrepancy for {n}, {extra}: {errors}")
    xt, xf = [(p - 290) * MM_PER_PIXEL for p in PIXELS[n]]
    d = dict(force_N=primary["force"] - 57., outside_N=max(0., abs(primary["force"] - 57.) - 1.),
             turn_mm=primary["peak_mm"] - xt, force_peak_mm=primary["force_peak_mm"] - xf)
    return dict(number=n, added_g=extra, hammer=vars(h), primary=primary, independent=check,
                energy_bound_mm=h.length, errors=errors, reading_error=d)


def run(out):
    start = ledger.timestamp()
    results = [test_case(n, extra) for n in PIXELS for extra in EXTRA]
    by_mass = {mass: [r for r in results if r["added_g"] == mass] for mass in EXTRA}
    scores = {}
    for m, rows in by_mass.items():
        def absolute(metric):
            return [abs(r["reading_error"][metric]) for r in rows]

        scores[str(m)] = {k: dict(median=float(np.median(absolute(k))), maximum=max(absolute(k)))
                          for k in rows[0]["reading_error"]}
    counts = {k: sum(abs(a["reading_error"][k]) < abs(b["reading_error"][k])
                     for a, b in zip(by_mass[37.5], by_mass[0.], strict=True))
              for k in ("force_N", "turn_mm", "force_peak_mm")}
    max_errors = {k: max(r["errors"][k] for r in results) for k in LIMITS}
    files = [Path(__file__).with_name(name) for name in ("reference.py", "published.py", "fixture.py")]
    files.append(ledger.ROOT / "docs/rd07/fixture-plan.md")
    result = dict(id="R36b", started=start, ended=ledger.timestamp(), host=ledger.environment(),
                  scripts={p.name: ledger.digest(p) for p in files}, pixels=PIXELS, mm_per_pixel=MM_PER_PIXEL,
                  masses_g=EXTRA, tolerances=LIMITS, max_errors=max_errors, absolute=scores, improved=counts,
                  cases=results)
    ledger.write_new(out, result)
    print(counts, max_errors)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    run(p.parse_args().out)
