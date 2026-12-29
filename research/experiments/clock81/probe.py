"""R81. Arrival estimate and complex-amplitude probes. No external audio needed here."""

import numpy as np
from scipy.signal.windows import tukey

from research.experiments.strike48.cohort import require


def arrivals(x, rate, on):
    # Whiten each channel separately. Use the sum for the transfer, L/R for a check.
    pad, before, after = (round(t*rate/1000) for t in (23, 4, 20))
    idx = np.arange(-before-pad, after+pad)
    width = 2*len(idx)
    clips = x[on[:, None]+idx]
    ref = np.zeros_like(clips[0])
    ref[pad:-pad] = clips[0, pad:-pad] * tukey(before+after, .2)[:, None]
    cross = np.fft.rfft(clips*tukey(len(idx), .1)[None, :, None], width, axis=1)
    cross *= np.conj(np.fft.rfft(ref, width, axis=0))
    f = np.fft.rfftfreq(width, 1/rate)
    cross[:, (f < 500) | (f > 13000)] = 0
    mag = abs(cross)
    cross /= mag + .001*mag.max(axis=1, keepdims=True)
    steps = np.arange(-pad, pad+1)
    corr = np.fft.irfft(cross, width, axis=1)[:, steps]
    combined = steps[corr.sum(axis=2).argmax(axis=1)]
    ears = steps[corr.argmax(axis=1)]
    require(combined[0] == 0 and np.isfinite(corr).all(), 'No initial reference')
    return combined, np.max(abs(ears[-6:, 0]-ears[-6:, 1]))*1000/rate


def lines(x, rate, start, key):
    t = start + round(.020*rate)
    q = x[t:t+round(.100*rate)]
    power = np.sum(abs(np.fft.rfft(q*np.hanning(len(q))[:, None], rate, axis=0))**2, axis=1)
    out = []
    for f in 440*2**((key-69)/12)*np.array([1, 2]):
        a, b = round(.95*f), round(1.08*f)
        out.append(int(a + np.argmax(power[a:b])))
    return out


def spread(db):
    return np.sqrt(np.mean(np.diff(db, n=2, axis=0)**2, axis=0)/6)


def features(z):
    level = 10*np.log10(np.sum(abs(z)**2, axis=2))
    return np.column_stack((level[:, 0], level[:, 1]-level[:, 0]))


def analyze(x, rate, on, hz, center, omitted=None):
    """Fit complex gain on the first decay, shared by L/R but separate for H1 and H2."""
    d = round(.001*center*rate)
    j = np.arange(-round(.006*rate), round(.006*rate)+1)
    basis = np.hanning(len(j))*np.exp(-2j*np.pi*np.outer(hz, j)/rate)
    basis /= np.hanning(len(j)).sum()

    def observe(t, audio=x):
        idx = t[:, None]+j
        require(idx.min() >= 0 and idx.max() < len(audio), 'Invalid window')
        return basis @ audio[idx]

    # The separate 11-blow clock test has a much shorter first rest than the MAPS gestures.
    stop = 71 if len(on) == 11 else 201
    train = on[0]+np.rint(np.arange(50, stop, 5)*rate/1000).astype(int)
    require(train[-1]+d+j[-1] < on[1], 'Second strike contaminated training')
    pre, post = observe(train-d), observe(train+d)
    gain = np.sum(np.conj(pre)*post, axis=(0, 2))/np.sum(abs(pre)**2, axis=(0, 2))

    def delta(t):
        return observe(t+d)-gain[None, :, None]*observe(t-d)

    late = on[-6:]
    z = delta(late)
    null = delta(late-round(.025*rate))
    ratio = np.sum(abs(z)**2, axis=2)/np.sum(abs(null)**2, axis=2)
    out = dict(margin=np.median(10*np.log10(ratio), axis=0),
               raw=spread(features(observe(late+d))), estimate=spread(features(z)))
    if omitted is not None:
        exact = features(observe(late+d)-observe(late+d, omitted))
        out.update(exact=spread(exact))
    return out


def selftest():
    # Algebraic oracle: two stationary damped sinusoids, constant H2/H1 and known levels.
    out = []
    for rate in (44100, 48000):
        grid = np.rint(np.r_[.10, .80 + np.arange(6)*.113]*rate).astype(int)
        shifts = np.rint(np.array([0, .002, -.004, .005, -.003, 0, .001])*rate).astype(int)
        on = grid+shifts
        pulses = np.zeros((2*rate, 2))
        x = np.zeros_like(pulses)
        levels = np.array([0, -1, 1, 0, 2, -2, 0])
        rng = np.random.default_rng(81)
        hit = rng.normal(size=(round(.012*rate), 2))
        for t0, db in zip(on, levels, strict=True):
            pulses[t0:t0+len(hit)] = hit
            t = np.arange(len(x)-t0)/rate
            x[t0:] += (10**(db/20)*np.exp(-4*t)*(
                np.cos(2*np.pi*1200*t)+.3*np.sin(2*np.pi*2400*t)))[:, None]
        lag, error = arrivals(pulses, rate, grid)
        require(np.array_equal(lag, shifts) and not error, 'Shift recovery failed')
        for center in (9, 14):
            r = analyze(x, rate, on, [1200, 2400], center)
            err = np.max(abs(r['estimate']-[spread(levels[-6:]), 0]))
            require(err < .01, 'Damped tone oracle failed')
            out.append(err)
    return max(out)
