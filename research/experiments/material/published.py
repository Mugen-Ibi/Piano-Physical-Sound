"""R36. First-impact reference for the graded set in Stulov, Eqs. 6–16.

The primary solution advances the lag d=x^p-m. The check instead solves
for the exponential memory m. Neither uses the discrete unilateral law.
"""
from dataclasses import dataclass

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import minimize_scalar

from .reference import Reference


@dataclass(frozen=True)
class Hammer:
    number: int
    speed: float
    mass: float
    power: float
    epsilon: float
    tau: float
    f0: float

    def __post_init__(self):
        if (not np.isfinite(list(vars(self).values())).all() or self.power < 1 or not 0 <= self.epsilon < 1
                or min(self.mass, self.speed, self.tau, self.f0) <= 0):
            raise ValueError("Bad hammer parameters")

    @classmethod
    def graded(cls, n, speed=None):
        if type(n) is not int or not 1 <= n <= 88:
            raise ValueError("Expected a one-based piano key number")
        return cls(n, .849-.004*n if speed is None else speed, .001*(11.074-.074*n+.0001*n*n),
                   3.7+.015*n, .9894+.000088*n, 1.e-6*(2.72-.02*n+.00009*n*n),
                   float(15500*np.exp(.059*n)))

    @property
    def stiffness(self):
        return self.f0*(1.-self.epsilon)

    @property
    def length(self):
        return (500*self.mass*self.speed**2*(self.power+1)/self.stiffness)**(1./(self.power+1))

    @property
    def time(self):
        return .001*self.length/self.speed

    def solve(self, check=False):
        p, e, length = self.power, self.epsilon, self.length
        delta, q, ratio = 1.-e, (p+1)/2, self.time/self.tau

        def load(y):
            s = max(0., y[0])**p
            return (s-e*y[2])/delta if check else s + (e/delta)*y[2]

        def dynamics(t, y):
            x, v, m = y
            x = max(0., x)
            change = ratio*(x**p-m) if check else p*(x**(p-1))*v-ratio*m
            return [v, -q*load(y), change]

        def turn(t, y):
            return y[1]

        def detach(t, y):
            # A zero at t=0 is the first touch. Isolate the descending
            # crossing of the signed load by starting after the turn.
            return load(y) if e else y[0]

        turn.direction = detach.direction = -1
        turn.terminal = detach.terminal = True
        options = dict(method="DOP853" if check else "Radau", dense_output=True, max_step=.04,
                       rtol=2.e-11 if check else 2.e-10, atol=1.e-14)

        def advance(start, init, event):
            segment = solve_ivp(dynamics, (start, 30.), init, events=event, **options)
            if not segment.success or len(segment.t_events[0]) != 1:
                raise ValueError("Missing turning point or separation")
            return segment

        before = advance(0., (0., 1., 0.), turn)
        split = before.t[-1]
        after = advance(split, before.y[:, -1], detach)
        stop = after.t[-1]
        if not (stop > split > 0 and load(before.y[:, -1]) > 0 and after.y[1, -1] < 0):
            raise ValueError("Spurious contact interval")

        def solution(t):
            t = np.asarray(t, dtype=float)
            if not t.ndim:
                return (before if t <= split else after).sol(t)
            use = t <= split
            values = np.empty((3, len(t)))
            if use.any():
                values[:, use] = before.sol(t[use])
            if not use.all():
                values[:, ~use] = after.sol(t[~use])
            return values

        # Do not infer the peak from maximum compression. Felt relaxation
        # generally separates the two. Bracket the global sampled maximum.
        times = np.linspace(0., stop, 257)
        forces = np.array([load(y) for y in solution(times).T])
        j = int(np.argmax(forces))
        if j in (0, 256) or min(forces[1:-1]) <= 0:
            raise ValueError("Nonpositive load inside contact")
        peak = minimize_scalar(lambda t: -load(solution(t)), method="bounded",
                               bounds=(times[j-1], times[j+1]), options={"xatol": 1.e-12})
        if not peak.success:
            raise ValueError("Peak search failed")
        restitution = float(-after.y[1, -1])
        values = dict(force=float(-peak.fun*self.stiffness*length**p), restitution=restitution,
                      duration=stop*self.time, impulse=self.mass*self.speed*(1.+restitution),
                      peak_mm=length*before.y[0, -1], end_mm=length*after.y[0, -1])
        return Reference(self, {k: float(v) for k, v in values.items()}, solution)
