"""R15 analysis of local, non-musical MAPS ENSTDkCl dev stimuli only.

Run maps_study.py ... dev ... --groups key first. Timing diagnostics below
never retime individual notes. The official MAPS scores are left unchanged.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

import maps_study as ms

# Relative to the first physical key release. The pedal may still
# hold the damper for a pedalled NO, ST or RE.
WINDOWS = [(0, 40), (40, 80), (80, 120), (120, 180)]
RELEASE = (45, 180)


def selection():
    return {p.id: p for p in ms.inventory(('key',)) if p.split == 'dev'}


def validate(data, performances):
    if data['split'] != 'dev' or data['groups'] != ['key'] or data.get('style'):
        raise ValueError('Expected complete MAPS dev key analysis')
    items = {row['id']: row for row in data['rows']}
    if len(items) != len(data['rows']) or items.keys() != performances.keys() or not items:
        raise ValueError('Missing, duplicate or unexpected key stimuli')
    for name, p in performances.items():
        row = items[name]
        if (p.split != 'dev' or p.group != 'key' or p.style not in ('ST', 'NO', 'RE')
                or ms.partition([n[2] for n in p.notes]) != 'dev'
                or p.hashes != dict(wav=row['real'], mid=row['midi'])
                or row['style'] != p.style or p.pressed != row['pedal']):
            raise ValueError(f'Invalid dev row: {name}')
    return items


def attack_proxy(y, rate, notes):
    """Local gain transition, for timing sensitivity only, no SNR exclusion."""
    f = 440 * 2 ** ((notes[0][2] - 69) / 12)
    z = sosfiltfilt(butter(3, max(60, .79*f), 'highpass', fs=rate, output='sos'), y, axis=0)
    w = round(rate * .002)
    energy = (z[:len(z)//w*w]**2).reshape(-1, 2*w).mean(axis=1)
    level = np.convolve(ms.fs.db(energy), np.ones(4)/4, mode='same')
    delay = []
    gains = []
    for t, *_ in notes:
        # This local search is deliberately narrower than an entire
        # inter-note interval. Closely spaced attacks may still overlap.
        j = np.arange(round((t-.040)*rate/w), round((t+.040)*rate/w))
        gain = level[j+2] - level[j-3]
        index = int(np.argmax(gain))
        delay.append((j[index]*w/rate-t)*1000)
        gains.append(gain[index])
    return np.asarray(delay), np.asarray(gains)


def tail_spectrum(x, rate, f0):
    """Stereo power spectrum of a 120 ms window, with zero-padding for peak location."""
    w = np.hanning(len(x))
    n = 65536
    power = np.mean(abs(np.fft.rfft(w[:, None]*x, n=n, axis=0))**2, axis=1)
    if not np.isfinite(power).all() or power.sum() <= 0:
        return None
    hz = np.fft.rfftfreq(n, d=1/rate)
    peak = hz[np.argmax(power)]
    p = power / power.sum()
    return dict(peak=round(float(peak), 1),
                near_f0=round(float(p[abs(hz-f0) <= 15].sum()), 4),
                near_peak=round(float(p[abs(hz-peak) <= 15].sum()), 4),
                below1200=round(float(p[hz < 1200].sum()), 4))


def baseline_reflection_db(hz):
    """1a18877, 48 kHz, Room at 100%, common L/R input, reflected signal only."""
    samples = np.array([821, 1026, 1282, 1537, 1794, 2004, 2286, 2549])
    omega = -2j*np.pi*np.asarray(hz, dtype=float).reshape(-1, 1)/48000
    delay = .58*np.exp(omega*samples)/(1-.42*np.exp(omega))
    feedback = .753*(.25-np.eye(8))
    drive = np.array([1, 1, -1, -1, 1, 1, -1, -1])
    signal = np.linalg.solve(np.eye(8)-delay[..., None]*feedback, (delay*drive)[..., None])[..., 0]
    pickup = np.array([[1, 0, 0, 1, 0, -1, 1, 0], [0, 1, -1, 0, 1, 0, 0, 1]])
    y = 1.3*.086*(signal @ pickup.T)
    return 10*np.log10((abs(y)**2).mean(axis=-1))


def measure(rate, audio, p, offset_ms, *, reference):
    if not (32000 <= rate <= 192000 and audio.ndim == 2 and audio.shape[1] == 2
            and np.isfinite(audio).all() and p.split == 'dev' and p.group == 'key'):
        raise ValueError('Expected finite stereo dev signal')
    y = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), audio, axis=0)
    on, off, key, velocity = p.notes[0]
    offset = offset_ms / 1000
    f = 440 * 2 ** ((key - 69) / 12)

    def level(z, t, a, b):
        return float(ms.fs.db(ms.power(ms.slices(rate, z, t+a/1000, t+b/1000))))

    origin, release = on+offset, off+offset
    anchor = level(y, origin, 5, 35)
    early = level(y, origin, 20, 160)
    noise = level(y, 0, 110, 320)
    if anchor < -145 or early < -145:
        raise ValueError('Silent first strike')
    # No claim of string isolation. On a short note even this early anchor
    # may contain some contribution after note-off.
    local = level(y, release, -135, -35) if p.style != 'ST' else anchor
    curve = np.array([level(y, release, a, b)-local for a, b in WINDOWS])
    result = dict(key_curve=curve, early=early, noise=noise, local=local)
    if reference and p.style == 'ST':
        for ms_shift in (-15, 15):
            off_shift = release+ms_shift/1000
            result[ms_shift] = np.array([level(y, off_shift, a, b)-local for a, b in WINDOWS])
    if key >= 54:
        # Low-frequency power not explained by the nominal fundamental.
        # Keep a gap below the string to suppress filter leakage.
        low = sosfiltfilt(butter(8, (35, min(.68*f, 180)), 'bandpass', fs=rate, output='sos'),
                          y, axis=0)
        result['low'] = level(low, release, *RELEASE) - early
        result['low_snr'] = level(low, release, *RELEASE) - level(low, 0, 110, 320)
        if p.style != 'ST':
            result['low_rise'] = level(low, release, *RELEASE) - level(low, release, -200, -50)
        if p.style == 'NO':
            # Fixed MIDI clock as a sensitivity check for the global onset offset.
            result['low_midi'] = level(low, off, *RELEASE) - early
    if key >= 72 and p.style in ('NO', 'RE'):
        # The next band starts above the case modes, and stays clear
        # of the nominal string by at least a factor of 1.49.
        for name, edges in (('rail', (180, 350)), ('frame', (350, 900))):
            if edges[1] > .67*f:
                continue
            z = sosfiltfilt(butter(6, edges, 'bandpass', fs=rate, output='sos'), y, axis=0)
            post = level(z, release, *RELEASE)
            result[name] = post - early
            result[name+'_rise'] = post - level(z, release, -200, -50)
            result[name+'_snr'] = post - level(z, 0, 110, 320)
        if p.style == 'NO':
            # Centre of the loudest 50 ms low-band window. Keep the same
            # search range in both signals, before nominal pedal release.
            times = range(25, 176, 5)
            result['low_peak_ms'] = max(times, key=lambda t: level(low, release, t-25, t+25))
    if p.style == 'RE':
        if p.notes[1][0]-off >= .220:
            tail = ms.slices(rate, y, release+.100, release+.220)
            result['tail'] = dict(spectrum=tail_spectrum(tail, rate, f),
                                  db=level(y, release, 100, 220)-anchor)

        def levels(a, b):
            return np.array([level(y, t+offset, a, b)-early for t, *_ in p.notes[1:]])
        before, after = levels(-40, -5), levels(5, 50)
        result.update(pre=before, rise=after-before, post=after,
                      # End earlier to reduce sensitivity to a slightly early strike.
                      pre_early=levels(-60, -25))
        if reference:
            peaks, gain = attack_proxy(y, rate, p.notes)
            result.update(gain=gain[1:], lag_ms=peaks[1:]-offset_ms)
    return result


def analyze_one(p, model_folder, row):
    if p.split != 'dev' or p.group != 'key' or ms.partition([n[2] for n in p.notes]) != 'dev':
        raise ValueError('Not dev')

    def load(folder, expected, index):
        path = folder / (p.id+'.wav')
        if ms.fs.sha(path) != expected:
            raise ValueError(f'Waveform hash mismatch: {p.id}')
        rate, data = ms.fs.read(path, seconds=9)
        return measure(rate, data, p, row['offsets_ms'][index], reference=index == 0)
    a = load(ms.maps.ROOT / 'key', p.hashes['wav'], 0)
    b = load(model_folder, row['synth'], 1)
    if any(abs(x['early']-d) > .001 for x, d in zip((a, b), row['early_dbfs'], strict=True)):
        raise ValueError(f'Incorrect onset or level: {p.id}')
    delta = dict(row['delta'])
    delta['key_curve_mae'] = np.mean(abs(b['key_curve']-a['key_curve']))
    for j, (start, _) in enumerate(WINDOWS):
        delta[f'key_{start}'] = b['key_curve'][j]-a['key_curve'][j]
    if p.style == 'ST':
        for ms_shift in (-15, 15):
            delta[f'key_mae_{ms_shift}ms'] = np.mean(abs(b['key_curve']-a[ms_shift]))
    if 'low' in a:
        for field in ('low', 'low_midi', 'low_rise', 'low_peak_ms', 'rail', 'frame',
                      'rail_rise', 'frame_rise'):
            if field in a:
                delta[field] = b[field]-a[field]
        if a['low_snr'] >= 10:
            delta['low_clear'] = delta['low']
    detail = dict(id=p.id, k=p.notes[0][2], v=p.notes[0][3], style=p.style, pedal=p.pressed,
                  flags=row['flags'], delta=delta)
    if p.notes[0][2] >= 54:
        detail['power_db'] = {k: [round(float(x[k]), 3) for x in (a, b)]
                              for k in ('low', 'low_rise', 'low_snr', 'rail', 'rail_rise', 'rail_snr',
                                        'frame', 'frame_rise', 'frame_snr') if k in a}
    if p.style == 'RE':
        if 'tail' in a:
            detail['tail'] = [a['tail'], b['tail']]
        detail['measured_rise_db'] = [x['rise'].round(3).tolist() for x in (a, b)]
        if abs(np.mean(abs(b['rise']-a['rise']))-row['delta']['rise_mae']) > .002:
            raise ValueError('Unexpected repeated-note alignment')
        for metric in ('pre', 'rise', 'post', 'pre_early'):
            d = b[metric]-a[metric]
            delta[metric+'_all'] = np.mean(abs(d))
            delta[metric+'_slow'] = np.mean(abs(d[:5]))
            delta[metric+'_fast'] = np.mean(abs(d[-5:]))
        detail['timing'] = dict(lag_ms=a['lag_ms'].round(2).tolist(),
                                gain_db=a['gain'].round(2).tolist())
    return detail


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        suffix = '-down' if r['pedal'] else '-up'
        register = 'bass' if r['k'] < 48 else 'middle' if r['k'] < 89 else 'open'
        base = r['style']
        for name in (base, base+suffix, base+suffix+'-'+register, base+'-'+register):
            groups[name].append(r)
        if base == 'RE':
            groups[base+suffix+('-P' if '_P_' in r['id'] else '-MF')].append(r)
    return {g: dict(n=len(rr), keys=len({r['k'] for r in rr}), metrics=ms.fs.summary(rr))
            for g, rr in groups.items()}


def report(folder, jobs=2):
    data = json.loads((folder/'results.json').read_text(encoding='utf8'))
    performances = selection()
    rows = validate(data, performances)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(lambda p: analyze_one(p, folder, rows[p.id]), performances.values()))
    wav_sha = hashlib.sha256(''.join(rows[k]['synth'] for k in sorted(rows)).encode('ascii')).hexdigest()
    return dict(engine=data['engine'], options=data['options'], synthesis_sha256=wav_sha,
                windows_ms=WINDOWS, low_window_ms=RELEASE, summary=summarize(results), rows=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--jobs', type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    data = report(args.folder, args.jobs)
    with args.output.open('x', encoding='utf8') as out:
        json.dump(data, out, ensure_ascii=False, indent=1, allow_nan=False)
        out.write('\n')


if __name__ == '__main__':
    main()
