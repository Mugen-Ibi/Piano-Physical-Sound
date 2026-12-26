"""Independent continuous-time rigid-anvil solution. No discrete solver calls."""
from dataclasses import dataclass

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import minimize_scalar


@dataclass(frozen=True)
class Material:
    mass: float
    K: float
    power: float
    speed: float
    eta: float
    tau: float
    alpha: float = 0.

    def __post_init__(self):
        if (not np.isfinite(list(vars(self).values())).all() or
                min(self.mass, self.K, self.speed, self.tau) <= 0 or self.power < 1 or
                min(self.eta, self.alpha) < 0 or (self.eta and self.alpha)):
            raise ValueError("Expected a physical material and one dissipation model")

    @property
    def length(self):
        return (500*self.mass*(self.power+1)*self.speed**2/self.K)**(1/(self.power+1))

    @property
    def time(self):
        return 1.e-3*self.length/self.speed

    @property
    def force(self):
        return self.K*self.length**self.power

    def solve(self, method="Radau", tolerance=2.e-10):
        """Unit displacement is the lossless penetration, unit speed the incident speed."""
        q = .5*(self.power+1)
        e = self.eta
        r = e/(1+e)
        k = self.time / self.tau if e else 0.
        a = self.alpha*self.speed

        def rhs(t, y):
            x, v, m = y
            x = max(x, 0.)
            if e == 0.:
                force = x**self.power * min(1.9, max(.18, 1.+a*v))
                return [v, -q*force, 0.]
            s = x**q
            f = (1+e)*max(0., s-r*m)*x**(q-1)
            return [v, -q*f, k*(max(s, r*m)-m)]

        def turn(t, y):
            return y[1]

        def detach(t, y):
            return y[0] - max(0., r*y[2])**(1/q)

        turn.direction = detach.direction = -1
        detach.terminal = True
        result = solve_ivp(rhs, (0., 30.), (0., 1., 0.), method=method, dense_output=True,
                           rtol=tolerance, atol=tolerance*.001, max_step=.05, events=(turn, detach))
        if (not result.success or list(map(len, result.t_events)) != [1, 1] or
                result.y[1, -1] >= 0 or np.max(result.y[0]) <= 0):
            raise ValueError("Anvil contact not fully resolved")

        # Bracket the largest resolved force before refinement. Check the
        # end points as well to expose spurious event handling.
        duration = result.t[-1]
        coarse = np.linspace(0., duration, 257)

        def load(t):
            return -self.force*rhs(t, result.sol(t))[1]/q

        peak_index = int(np.argmax([load(t) for t in coarse]))
        if not 0 < peak_index < len(coarse)-1:
            raise ValueError("Unexpected terminal maximum")
        best = minimize_scalar(lambda t: -load(t), method="bounded",
                               bounds=(coarse[peak_index-1], coarse[peak_index+1]),
                               options={"xatol": 1.e-12})
        if not best.success:
            raise ValueError("Peak unresolved")
        restitution = float(-result.y[1, -1])
        values = dict(force=float(-best.fun), restitution=restitution,
                      duration=float(duration*self.time), impulse=self.mass*self.speed*(1+restitution),
                      peak_mm=float(self.length*result.y_events[0][0, 0]),
                      end_mm=float(self.length*result.y[0, -1]))
        return Reference(self, values, result.sol)


@dataclass
class Reference:
    material: Material
    values: dict
    solution: object

    def averaged_force(self, rate, count):
        """Mean force over each audio interval inferred from the velocity integral."""
        if not isinstance(count, int) or count <= 0 or rate <= 0:
            raise ValueError("Invalid integration grid")
        times = np.minimum(np.arange(count+1, dtype=np.float64)/rate, self.values["duration"])
        speed = self.solution(times/self.material.time)[1]
        return -np.diff(speed)*(self.material.mass*self.material.speed*rate)

    def error(self, row, trace):
        actual = self.values
        rate = int(row["rate"])
        reference = self.averaged_force(rate, max(len(trace), int(np.ceil(actual["duration"]*rate))+1))
        diff = reference.copy()
        diff[:len(trace)] -= trace
        return dict(restitution=abs(row["restitution"]-actual["restitution"]),
                    force=abs(row["force"]/actual["force"]-1), impulse=abs(row["impulse"]/actual["impulse"]-1),
                    frames=abs(row["duration"]-actual["duration"])*rate,
                    peak_mm=abs(row["peak_mm"]-actual["peak_mm"]), end_mm=abs(row["end_mm"]-actual["end_mm"]),
                    waveform_l1=float(abs(diff).sum()/rate/actual["impulse"]))
