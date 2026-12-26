"""R25a unit test of the lossy bridge step in energy-normalized coordinates."""
import argparse
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger


def trial(seed=250712, count=100000):
    rng = np.random.default_rng(seed)
    wires = 3
    beta = rng.uniform(.003, .66, count)
    c = np.sqrt(1-beta)
    h = np.sqrt(wires*beta)
    theta = np.deg2rad(rng.uniform(-24., 24., count))
    angle = rng.uniform(-2., 2., count)
    dtb = rng.uniform(.1, 50, count)/rng.choice([44100., 48000., 96000.], count)
    a = rng.normal(size=(count, wires+1)) + 1j*rng.normal(size=(count, wires+1))
    rho = np.exp(-dtb)
    f = rho*np.exp(-1j*angle*dtb)
    y = np.column_stack((c[:, None]*a[:, :wires], h*a[:, wires]))
    w = np.column_stack((np.repeat((np.cos(theta)/np.sqrt(wires))[:, None], wires, axis=1), np.sin(theta)))
    d = (y*w).sum(axis=1)
    z = y - ((1-f)*d)[:, None]*w
    expected = (1-rho*rho)*abs(d)**2
    e = (abs(y)**2).sum(axis=1)
    p = (abs(z)**2).sum(axis=1)
    if not np.max(abs(p+expected-e)/e) < 5e-15:
        raise ArithmeticError("Dense projection violates energy identity")

    def evaluate(real, complex_type):
        x = a.astype(complex_type)
        r = np.exp(-dtb.astype(real))
        ph = (angle*dtb).astype(real)
        b, t = beta.astype(real), theta.astype(real)
        factor = np.cos(t)**2/wires
        k = factor*((1-r*np.cos(ph))+1j*r*np.sin(ph))
        ratio = np.sqrt(b/(1-b))
        entry = wires*ratio*np.tan(t)
        back = np.tan(t)/ratio
        leak = k*(x[:, :wires].sum(axis=1)+entry*x[:, wires])
        v = np.column_stack((x[:, :wires]-leak[:, None], x[:, wires]-back*leak))
        u = np.column_stack((c[:, None]*v[:, :wires], h*v[:, wires]))
        e1 = (abs(u)**2).sum(axis=1)
        influence = (abs(u-z)**2).sum(axis=1)
        out = dict(precision=real.__name__, energy_increase=float(np.max(np.maximum(0, e1-e)/e)),
                   max_abs_energy_defect=float(np.max(abs(e1+expected-e)/e)),
                   rms_error=float(np.sqrt(influence.sum()/e.sum())),
                   worst_projection_error=float(np.sqrt((influence/e).max())))
        threshold = 2.e-6 if real == np.float32 else 6.e-15
        if not (out["worst_projection_error"] < threshold and out["max_abs_energy_defect"] < threshold):
            raise ArithmeticError(out)
        return out

    # Vary the normal-string contact weights and shape signs independently.
    weights = rng.uniform(0, 1.7, (count, wires))
    shape = rng.uniform(-1., 1., count)
    vertical, lateral = (1-beta)*abs(shape)/wires, beta*abs(shape)
    post = z/np.column_stack((np.repeat(c[:, None], wires, axis=1), h))
    expansion = abs((post[:, :wires]*weights).sum(axis=1))*vertical + abs(post[:, wires])*lateral
    bound = np.sqrt((vertical*(abs(a[:, :wires])**2).sum(axis=1) + lateral*abs(a[:, wires])**2)
                    * (vertical*(weights**2).sum(axis=1)+lateral))
    if not np.all(bound >= expansion):
        raise ArithmeticError("Projected motion exceeds contact bound")
    return dict(seed=seed, pairs=count, method="normalized dense versus scalar projection",
                max_bound_use=float(np.max(expansion/bound)),
                precision=[evaluate(np.float32, np.complex64), evaluate(np.float64, np.complex128)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    ledger.write_new(args.out, trial())
