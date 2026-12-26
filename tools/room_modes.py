"""Analyze a two-channel, eight-delay early reflection network without recordings.

The transfer includes each fractional allpass and path lowpass. The hall,
pick-up color in Room.reflect, and direct piano response are outside this
network. The 'port' realization derives from an orthogonal scattering matrix.
"""
import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path

import numpy as np
from scipy.linalg import hadamard

LENGTHS = (821, 1026, 1282, 1537, 1794, 2004, 2286, 2549)
INPUT = np.array([[-1., 0], [0., -1], [1., 0], [0., 1]] * 2)
OUTPUT = 1.30*.086*np.array([[1, 0, 0, 1, 0, -1, 1, 0], [0, 1, -1, 0, 1, 0, 0, 1]])
I8 = np.eye(8)
I2 = np.eye(2)
BASIS = INPUT/2.
COMMON = np.array([1., 1.]) / np.sqrt(2.)
DIFFERENCE = np.array([1., -1.]) / np.sqrt(2.)
EPSILON = 1.e-15


@dataclass(frozen=True)
class Network:
    mode: str = 'house'
    order: tuple = tuple(range(1, 9))
    lengths: tuple = LENGTHS
    t60: float = 0.
    direct: float = 1.
    turn: float = 0.

    def matrices(self):
        """Feedback A and stereo readout C from path outputs before feedback."""
        if (sorted(abs(i) for i in self.order) != list(range(1, 9))
                or not all(isinstance(i, int) for i in self.order)
                or len(self.lengths) != 8 or any(not isinstance(i, int) or i < 3 for i in self.lengths)
                or not np.isfinite(self.turn) or not np.isfinite(self.t60) or self.t60 < 0
                or self.mode not in ('house', 'walsh', 'port', 'rotate')):
            raise ValueError('invalid room geometry or feedback')
        base = (.25-I8) if self.mode in ('house', 'rotate') else hadamard(8) / np.sqrt(8.)
        permutation = np.array([I8[abs(i)-1]*np.sign(i) for i in self.order])
        if self.mode == 'rotate':
            if not np.array_equal(permutation, -permutation.T):
                raise ValueError('signed permutation must be skew symmetric')
            theta = np.radians(self.turn)
            permutation = np.cos(theta)*I8+np.sin(theta)*permutation
        elif self.turn != 0:
            raise ValueError('angle applies only to paired rotations')
        orth = permutation@base
        loss = (np.full(8, .753) if self.t60 == 0 else
                np.exp(-np.log(1000.)*np.asarray(self.lengths)/(48000*self.t60)))
        if np.max(loss) >= 1:
            raise ValueError('every reflection needs loss')
        if self.mode == 'port':
            g = self.direct
            if not 0 < g < 1:
                raise ValueError('direct path gain must be in (0,1)')
            feedback = (I8-(1.-g)*(BASIS@BASIS.T))@orth
            pickup = -(1.-g*g)/(2*g) * BASIS.T@orth
            return feedback*loss, pickup*loss
        if self.direct != 1.:
            raise ValueError('direct gain applies only to the port network')
        return orth*loss, OUTPUT


def paths(net, rate, frequencies):
    """Exact read response of Delay, excluding floating point roundoff."""
    f = np.asarray(frequencies, dtype=float)
    if (rate < 44100 or rate > 96000 or f.ndim != 1 or f.size == 0 or not np.isfinite(f).all()
            or np.min(f) < 0 or np.max(f) > rate/2):
        raise ValueError('expected physical frequencies on the supported grid')
    z = np.exp(-2j*np.pi*f[:, None]/rate)
    length = np.asarray(net.lengths)*(rate/48000)
    whole = np.floor(length+.5)-1
    d = length-whole
    a = (1.-d)/(1.+d)
    alpha = .58/(.58+.42*rate/48000)
    return (np.exp((-2j*np.pi/rate)*f[:, None]*whole) * (a+z)/(1+a*z)
            * alpha/(1-(1.-alpha)*z))


def transfer(net, rate, frequencies, delay=None):
    """Map dry L/R to the reflected L/R pair (no direct sound)."""
    a, c = net.matrices()
    d = paths(net, rate, frequencies) if delay is None else delay
    if d.shape != (len(frequencies), 8):
        raise ValueError('different frequency grid')
    # q = D (A q + B u). The two right-hand sides excite L and R separately.
    return c @ np.linalg.solve(I8-d[:, :, None]*a, d[:, :, None]*INPUT)


def norm2(m):
    """Maximum squared singular value of a batch of 2 by 2 matrices."""
    trace = np.sum(abs(m)**2, axis=(1, 2))
    det = m[:, 0, 0]*m[:, 1, 1]-m[:, 0, 1]*m[:, 1, 0]
    return .5*(trace + np.sqrt(np.maximum(0., trace**2-4*abs(det)**2)))


def db(x):
    return 10*np.log10(np.maximum(x, EPSILON))


def describe(early):
    def mixture(signal):
        wet = early@signal
        power = np.sum(abs(wet)**2, axis=1)
        total = db(np.sum(abs(wet+signal)**2, axis=1))
        side = np.mean(abs(wet@DIFFERENCE)**2)
        return dict(wet_db=float(db(np.mean(power))),
                    side_db=float(db(side/np.mean(power))),
                    flatness_db=float(np.mean(db(power))-db(np.mean(power))),
                    wet_spread_db=float(np.std(db(power))),
                    total_spread_db=float(np.std(total)),
                    total_percentiles_db=np.percentile(total, [.1, 1, 50, 99, 99.9]).tolist())
    worst = db(norm2(early+I2))
    return dict(mid=mixture(COMMON), side=mixture(DIFFERENCE),
                peak_db=float(np.max(worst)), p999_db=float(np.percentile(worst, 99.9)))


def impulse(net, rate=48000, duration=1., source=COMMON):
    """Inverse unit-circle samples. Use a duration much longer than the decay."""
    n = round(rate*duration)
    if n < rate:
        raise ValueError('insufficient IR length')
    freq = np.fft.rfftfreq(n, 1/rate)
    h = np.concatenate([transfer(net, rate, f)@source for f in np.array_split(freq, 1+len(freq)//4096)])
    return np.fft.irfft(h, n, axis=0)


def decay(x, rate):
    """Relative reflected energy and sample participation, in fixed windows."""
    curves = {}
    for a, b in ((0, 80), (80, 160), (160, 320), (320, 600), (600, 1000)):
        y = x[round(a*.001*rate):round(b*.001*rate)]
        energy = np.mean(y*y, axis=1)
        # 1/n for one occupied sample, 1 for uniform energy.
        participation = np.mean(energy)**2/max(float(np.mean(energy**2)), 1.e-50)
        curves[f'{a}-{b}'] = dict(db=float(db(energy.sum())), participation=float(participation))
    return curves


def evaluate(net, rate):
    bands = {}
    for lo, hi in ((30, 300), (300, 1800), (1800, 4000), (4000, 10000)):
        freq = np.arange(lo, hi, .5)
        bands[f'{lo}-{hi}'] = describe(transfer(net, rate, freq))
    return dict(rate=rate, network=asdict(net), bands=bands,
                decay=decay(impulse(net, rate, 2., np.ones(2)), rate))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--network', type=json.loads, default={})
    parser.add_argument('--rate', type=int, default=48000)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    result = evaluate(Network(**args.network), args.rate)
    if args.out:
        with args.out.open('x', encoding='utf8') as f:
            json.dump(result, f, indent=2, allow_nan=False)
            f.write('\n')
    else:
        print(json.dumps(result, indent=2, allow_nan=False))
