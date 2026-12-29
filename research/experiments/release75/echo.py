"""Post-hoc J diagnostic. Trace the opening and closing E2 in the bundled score."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np

from research.framework.native import Event
from research.framework.render import Batch, frame_at, schedule
from .shape import shape


def probe(build):
    score = Path('examples/echo.piano')
    timeline = [json.loads(line) for line in
                subprocess.check_output([build / 'atelier.exe', 'events', score]).splitlines()]
    batch = Batch(build / 'atelier_engine.dll', backend='avx2')
    rate = batch.descriptor['rate']
    events = [(Event.off(frame_at(t), k) if kind == 0 else
               Event.on(frame_at(t), k, v) if kind == 1 else Event.cc(frame_at(t), k, v))
              for t, kind, k, v in timeline]
    count = rate * 58
    engine = batch.instance()

    def render(omit, resonance=1):
        engine.set_parameters(resonance=resonance)
        engine.reset()
        track = [event for i, event in enumerate(events) if i not in omit]
        result = schedule(engine, count, track)
        if not np.isfinite(result).all() or abs(result).max() >= 1:
            raise ValueError('Nonfinite or full-scale samples')
        return result

    # Removing only the first and final E2 also changes coupled and pedal responses.
    e2 = [i for i, (_, kind, key, _) in enumerate(timeline) if kind in (0, 1) and key == 40]
    if len(e2) != 14:
        raise ValueError('Unexpected E2 events')
    first, final = e2[:2], e2[-2:]
    release = next(i for i, (_, kind, k, v) in enumerate(timeline) if (kind, k, v) == (2, 66, 0))
    sweep = next(i for i, (_, kind, k, v) in enumerate(timeline)
                 if i > final[1] and kind == 2 and k == 64 and v <= 64)
    end = next(i for i, (_, kind, k, v) in enumerate(timeline)
               if i > final[1] and kind == 2 and k == 64 and v == 0)
    full = render([])
    no_resonance = render([], 0)
    rows = []
    for omit, landmarks in [(first, [('first_off', first[1]), ('sostenuto_up', release)]),
                            (final, [('final_off', final[1]), ('cc64_cross_64', sweep), ('pedal_up', end)])]:
        diff = full - render(omit)
        muted = no_resonance - render(omit, 0)
        residual = diff - muted
        for label, i in landmarks:
            event = events[i].frame
            # Adjacent-sample step at each landmark against ordinary nearby steps.
            local = np.diff(full[event - 240:event + 240], axis=0)
            ratio = abs(local[239]).max() / np.max(abs(local))
            metrics = shape(rate, diff, event / rate, 40)
            wide = shape(rate, full, event / rate, 40)
            # Reference at -60 ms and 80 ms rectangular windows. These are
            # E2-associated signal ratios, not perceptual loudness or audibility.
            def energy(signal, ms):
                middle = event + round(rate * ms / 1000)
                width = round(rate * .04)
                return np.mean(np.square(signal[middle - width:middle + width], dtype=float))

            def rel(p, q):
                return round(float(10 * np.log10(p / q)), 4)

            response = {}
            for ms in (-60, 150, 400):
                present = energy(diff, ms)
                response[ms] = dict(
                    db_vs_mix=rel(present, energy(full, ms)),
                    db_vs_pre=rel(present, energy(diff, -60)),
                    resonance_change=rel(present, energy(muted, ms)),
                    resonance_residual=rel(energy(residual, ms), present),
                )
            rows.append(dict(event=label, seconds=round(event / rate, 6), response=response,
                             jump_ratio=round(float(ratio), 4), mix_drop=round(float(wide['drop']), 4),
                             **{k: round(float(v), 4) for k, v in metrics.items()}))
    return dict(score=sha256(score.read_bytes()).hexdigest(),
                full_float32=sha256(full.astype('<f4').tobytes()).hexdigest(), rows=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = probe(args.build)
    with args.output.open('x', encoding='utf-8', newline='\n') as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write('\n')
    print(result)
