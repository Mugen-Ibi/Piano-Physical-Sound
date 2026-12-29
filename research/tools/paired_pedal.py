"""R26. Compare recorded single notes on the same piano, with and without pedal.

The source places a synthetic example between two measured takes.
Parse only takes one and three.
Do not redistribute audio. See docs/rd07/paired-pedal-plan.md.
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import argparse
import json
import subprocess
from urllib.request import urlopen

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt
from scipy.signal.windows import blackmanharris

from acoustics import estimate_partials

ROOT = Path(__file__).resolve().parents[2]
SITE = 'https://research.spa.aalto.fi/publications/papers/jasa-piano-pedal/sounds2/'
GROUPS = {'dev': (36, 48, 60, 74, 84, 93), 'check': (54, 69, 80)}
DIGEST = {
    36: '04e3792d662a6829ec0e57f1ec9cd1678585ffa6b94bb3a624165cba831a88fd',
    48: 'ef203f588acb04979fd6a3656c6330fc545c6a8793e20c080d603f3cd5cf311f',
    54: '45c94e87e03f9c3ed8ccb27cf92c20d5d84fc2e1f7515fdda2241d4be9c18c15',
    60: 'fed0709e3d475c61dfbd4a5e099dc93293c670492a27a7ba473ba1c99b2199ef',
    69: '670d56030f4eb469ab8dabaa8fd0d4e7fb2fe5d0aa20de0008afe04865a89450',
    74: 'eaebf2f92c4db9cb460d85c7a5abc0c580d8d0dae8a75c4046d5cf5b64ebb4eb',
    80: '249729a7187fd004302e00e9b2953c15c022e2d58ed691fc8566e2b2aee073c0',
    84: '4b1c058eb9f7dfa817cc93bdc3ccac50311a7f16562d9b0abd1cb728813c9df3',
    93: '91bfe79eb485ab00723a19bf0322f75007a626979fedd7cee8c95a60ac487d7e',
}
EDGES = (40, 100, 200, 300, 400, 510, 630, 770, 920, 1080, 1270, 1480, 1720, 2000, 2320, 2500)
WINDOWS = ((110, 1110), (110, 610), (610, 1110), (1110, 2110), (2110, 3110), (3110, 4110))
BROAD = ((40, 160), (160, 350), (350, 1100), (1100, 2500))
PROBES = ('off', 'total', 'on', 'ratio', 'beat')
VELOCITIES = (64, 76, 88)


def db(x):
    return 10*np.log10(np.maximum(1.e-15, x))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def split_examples(rate, pcm):
    """Official comparison files have exact 1 s separators and outer silences."""
    if rate != 44100 or pcm.dtype != np.int16 or pcm.ndim != 1:
        raise ValueError('Expected a mono 16-bit comparison')
    length, extra = divmod(len(pcm)-4*rate, 3)
    if extra or length not in (5*rate, 5*rate//2):
        raise ValueError('Unexpected comparison duration')
    if any(pcm[i*(rate+length):i*(rate+length)+rate].any() for i in range(4)):
        raise ValueError('Expected four literal 1 s silences')
    a, b = pcm[rate:rate+length], pcm[-rate-length:-rate]
    if not a.any() or not b.any():
        raise ValueError('Missing comparison take')
    return np.stack((a, b)).astype(np.float64) / 32768.


def references(cache, key, fetch=False):
    name = f'Key{key-20}_F_esim.wav'
    path = cache/name
    if key not in DIGEST:
        raise ValueError('This group has not been opened')
    expected = DIGEST[key]
    if fetch and not path.is_file():
        with urlopen(SITE+name, timeout=40) as stream:
            data = stream.read(2_000_001)
        if len(data) > 2_000_000 or sha256(data).hexdigest() != expected:
            raise ValueError(f'Invalid published example {name}')
        cache.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(data)
    if digest(path) != expected:
        raise ValueError(f'Changed comparison file {name}')
    rate, pcm = wavfile.read(path)
    return rate, split_examples(rate, pcm)


def parts(hz, f, b, width):
    """Distance from the stiff-string series. No per-bin tracking of the data."""
    if not (20 <= f <= 5000 and 0 <= b <= .1 and 0 < width <= 4):
        raise ValueError('Invalid mask')
    orders = np.arange(1, int(hz[-1]/f)+2)
    poles = f*orders*np.sqrt((1+b*orders**2)/(1+b))
    index = np.searchsorted(poles, hz)
    delta = np.minimum(np.abs(poles[np.maximum(index-1, 0)]-hz), np.abs(poles[index]-hz))
    return delta > width*np.maximum(9., .008*hz)


def power(x, rate):
    """One-sided mean square in integer Hz bins. Ignore DC and Nyquist."""
    if x.ndim != 1 or len(x) < .18*rate or len(x) > rate:
        raise ValueError('Bad window length')
    weight = blackmanharris(len(x), sym=False)
    p = (2/(rate*(weight@weight)))*np.abs(np.fft.rfft(x*weight, n=rate))**2
    p[0] = 0
    if rate % 2 == 0:
        p[-1] = 0
    return p


def readout(p, outside, norm, mask, hz):
    on = mask & ~outside
    off = mask & outside
    a, b = p[on].sum(), p[off].sum()
    return dict(off=db(b/norm), total=db((a+b)/norm), on=db(a/norm), ratio=db(b/max(a+b, 1.e-30)),
                broad=[db(p[off & (hz >= lo) & (hz < hi)].sum()/norm) for lo, hi in BROAD],
                bands=[db(p[off & (hz >= lo) & (hz < hi)].sum()/norm) for lo, hi in zip(EDGES, EDGES[1:])])


def measure(rate, wave, k):
    if (not 32000 <= rate <= 192000 or not 21 <= k <= 108 or wave.ndim != 1
            or len(wave) < 2.2*rate or not np.isfinite(wave).all()):
        raise ValueError('Invalid take')
    y = sosfiltfilt(butter(3, 20, fs=rate, btype='highpass', output='sos'), wave)
    peak = abs(y).max()
    if peak < 1.e-7:
        raise ValueError('Silent take')
    onset = int(np.argmax(abs(y) > .06*peak))

    def section(a, b):
        start = onset+round(rate*a/1000)
        end = start+round(rate*(b-a)/1000)
        if not 0 <= start < end <= len(y):
            raise ValueError('Take too short')
        return y[start:end]

    pitch = 440*2**((k-69)/12)
    fit = section(0, 1200)
    f, stiffness, found = estimate_partials(np.column_stack((fit, fit)), rate, pitch)
    if not f or (not stiffness and 2*f < EDGES[-1]+100):
        raise ValueError(f'Inharmonicity not identified at MIDI {k}')
    if abs(1200*np.log2(f/pitch)) >= 50:
        raise ValueError(f'Note mismatch at MIDI {k}')
    # For an isolated top note only F1 enters the analysis band.
    # Keep stiffness unknown in the report when no reliable fit was possible.
    b = 0. if stiffness is None else stiffness
    norm = np.mean(section(20, 160)**2)
    if norm <= 1.e-14:
        raise ValueError('Unusable level')
    hz = np.arange(rate//2+1)
    mask = (hz >= EDGES[0]) & (hz < EDGES[-1])
    outside = parts(hz, f, b, 1.)
    data = {}
    for a, end in WINDOWS:
        if onset+round(end*rate/1000) > len(y)-1:
            continue
        x = section(a, end)
        row = readout(power(x, rate), outside, norm, mask, hz)
        frames = np.array_split(x, (end-a)//50)
        s = db(np.array([np.mean(frame**2) for frame in frames]))
        row['beat'] = float(np.mean(np.abs(s[4:]-2*s[2:-2]+s[:-4])))
        data[f'{a}-{end}'] = row
    if '1110-2110' not in data:
        raise ValueError('Short measured sustain')
    sensitivity = {}
    for slide, width in [(0, .75), (0, 1.5), (-10, 1.), (10, 1.)]:
        p = power(section(110+slide, 1110+slide), rate)
        level = np.mean(section(20+slide, 160+slide)**2)
        sensitivity[f'{slide}/{width}'] = db(p[parts(hz, f, b, width) & mask].sum()/level)
    noise = None
    if onset >= .30*rate:
        noise = readout(power(section(-280, -40), rate), outside, norm, mask, hz)
    return dict(rate=rate, origin_ms=1000*onset/rate, pitch=f, B=stiffness, n_fit=found,
                level=db(norm), peak=db(peak**2), noise=noise, data=data, sensitivity=sensitivity)


def rounded(obj):
    if isinstance(obj, dict):
        return {k: rounded(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, np.ndarray)):
        return [rounded(v) for v in obj]
    if isinstance(obj, (float, np.floating)):
        return round(float(obj), 9)
    if isinstance(obj, np.integer):
        return int(obj)
    return obj


def render(exe, dest, key, velocity, pedal):
    depth = 127 if pedal else 0
    base = dest/f'{key}-{velocity}-{depth}'
    score, out = base.with_suffix('.piano'), base.with_suffix('.wav')
    score.write_text(f'piano 1\ntempo 0 60\npedal 0 {depth}\nn 0.4 {key} 4.4 {velocity}\n'
                     'pedal 4.8 0\nend 5\n', encoding='ascii')
    subprocess.run([exe, 'render', score, out], stdout=subprocess.DEVNULL, check=True)
    rate, pcm = wavfile.read(out)
    if rate != 48000 or pcm.ndim != 2 or pcm.shape[1] != 2 or pcm.dtype.kind != 'i':
        raise ValueError('Expected stereo PCM')
    x = pcm.mean(axis=1) / 2**(pcm.itemsize*8-1)
    return dict(**measure(rate, x, key), sha256=digest(out))


def comparisons(rows):
    """Retain all pairs. The above-background view uses only the two recorded takes."""
    out = {}
    for a, b in WINDOWS:
        name = f'{a}-{b}'
        entries = []
        for row in rows:
            if not all(name in x['data'] for x in row['real']+row['model']):
                continue
            x = np.array([[[take['data'][name][m] for m in PROBES] for take in row[label]]
                          for label in ('real', 'model')])
            clear = all(take['noise'] is not None and take['data'][name]['off'] >= take['noise']['off']+10
                        for take in row['real'])
            entries.append((row['key'], x, clear))
        for select in ('all', 'clear'):
            keep = [(k, x) for k, x, ok in entries if select == 'all' or ok]
            if not keep:
                continue
            x = np.stack([v for _, v in keep])
            ped = x[:, :, 1]-x[:, :, 0]
            delta = x[:, 1]-x[:, 0]
            result = dict(keys=[int(k) for k, _ in keep], real=ped[:, 0].mean(axis=0),
                          model=ped[:, 1].mean(axis=0), mae=np.abs(ped[:, 1]-ped[:, 0]).mean(axis=0),
                          dry_mae=abs(delta[:, 0]).mean(axis=0), wet_mae=abs(delta[:, 1]).mean(axis=0))
            out.setdefault(name, {})[select] = result
    return out


def analyze(exe, out, split, cache, workers=2, fetch=False, velocities=VELOCITIES, *, memory=None):
    exe = exe.resolve(strict=True)
    if memory is not None:
        memory.check(exe, ())
    keys = GROUPS[split]
    out.mkdir(parents=True, exist_ok=False)
    real = {}
    for k in keys:
        rate, takes = references(cache, k, fetch)
        real[k] = [measure(rate, wave, k) for wave in takes]

    def run(item):
        k, v, engaged = item
        if memory is not None:
            from research.framework.native import Event
            from research.framework.render import frame_at
            # The score's pedal release precedes note-off at the same frame.
            events = [Event.cc(0, 64, 127 if engaged else 0), Event.on(frame_at(.4), k, v),
                      Event.cc(frame_at(4.8), 64, 0), Event.off(frame_at(4.8), k)]
            checksum, raw = memory.performance(5, events)
            return dict(**measure(memory.descriptor['rate'], raw.mean(axis=1), k), sha256=checksum)
        return render(exe, out, k, v, engaged)
    tasks = [(k, v, p) for v in velocities for k in keys for p in (False, True)]
    with ThreadPoolExecutor(workers) as pool:
        synth = dict(zip(tasks, pool.map(run, tasks), strict=True))
    reports = {}
    for v in velocities:
        rows = [dict(key=k, source=DIGEST[k], real=real[k], model=[synth[k, v, p] for p in (False, True)]) for k in keys]
        a = comparisons(rows)
        reports[v] = dict(rows=rows, summary=a)
        print(v, 'primary', np.round(a['110-1110']['all']['mae'], 2), 'wet',
              np.round(a['110-1110']['all']['wet_mae'], 2), flush=True)
    trial = dict(version=1, engine=digest(exe), split=split, probes=PROBES, broad=BROAD, bands=EDGES, reports=reports)
    if memory is not None:
        trial['render'] = memory.descriptor
    with (out/'paired.json').open('x', encoding='utf8') as f:
        json.dump(rounded(trial), f, allow_nan=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--split', choices=GROUPS, default='dev')
    parser.add_argument('--cache', type=Path, default=ROOT/'build-rd-ref/aalto07')
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--workers', type=int, default=2, choices=(1, 2, 3, 4))
    parser.add_argument('--primary', action='store_true', help='Only use velocity 76')
    args = parser.parse_args()
    analyze(args.exe, args.out, args.split, args.cache, args.workers, args.fetch, (76,) if args.primary else VELOCITIES)
