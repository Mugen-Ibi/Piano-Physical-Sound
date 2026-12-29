"""Compare J, W and K on the same 77 development notes (R126–R141)."""
import argparse
import json
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in 'jwk':
        parser.add_argument('--'+label, required=True, type=Path, help='trusted '+label.upper()+' engine DLL')
    parser.add_argument('--sources', required=True, type=Path, help='root of the local development recordings')
    parser.add_argument('--out', required=True, type=Path, help='new output directory')
    args = parser.parse_args()
    for name in ('OPENBLAS', 'OMP', 'MKL', 'BLIS', 'NUMEXPR'):
        os.environ[name + '_NUM_THREADS'] = '1'

    import numpy as np
    import scipy
    from research.experiments.voicing07.collect import field, sources
    from research.framework.render import Batch
    from . import metrics, windows

    sources(args.sources)
    paths = dict(J=args.j, W=args.w, K=args.k)
    if any(p.is_symlink() or not p.is_file() for p in paths.values()):
        parser.error('expected three regular files')
    hashes = {name: field.sha(path) for name, path in paths.items()}
    if len(set(hashes.values())) != 3:
        parser.error('expected distinct J, W, K libraries')
    args.out.mkdir(parents=True, exist_ok=False)
    engines = {label: Batch(path) for label, path in paths.items()}
    descriptor = engines['J'].descriptor
    if descriptor['rate'] != 48000 or any(e.descriptor != descriptor for e in engines.values()):
        raise ValueError('Incompatible renderer settings')

    expected = {('BiVib', k, v) for k in range(34, 41) for v in range(12, 112, 11)}
    expected.update(('Plath', k, 102) for k in (35, 36, 38, 39))
    expected.update(('Iowa', 36, v) for v in (32, 76, 116))
    cases, absolute, levels = [], [], []
    pairs = {'W': [], 'K': []}
    for split in ('dev', 'b1'):
        for src, key, velocity, path, digest in field.entries(split):
            if not 34 <= key <= 40:
                continue
            tag = src, key, velocity
            expected.remove(tag)
            ref_sha = field.sha(path)
            if (digest and digest != ref_sha) or (src == 'BiVib') != (split == 'b1'):
                raise ValueError(tag)
            rate, raw = field.read(path)
            pcm = [engine.tone(key, velocity) for engine in engines.values()]
            checksums = [ref_sha, *(h for h, y in pcm)]
            if len(set(checksums)) != 4:
                raise ValueError(('Identical inputs', tag))
            signals = [(rate, raw), *((48000, y) for h, y in pcm)]
            notes, trajectories = [], []
            for label, (fs, y) in zip(windows.LABELS, signals, strict=True):
                x, start, _ = field.align(fs, y)
                note = metrics.measure(fs, y, x, key)
                notes.append(note)
                if label != 'ref':
                    absolute.append((*tag, label, metrics.absolute(x, key)))
                background = label == 'ref' and note[1]['background'] is not None
                z, centers = windows.measure(fs, y, x, start, key, label, background)
                if label == 'ref':
                    ref_centers = centers
                trajectories.append(z)
                delta = z[[3, 5, 8], 0] - z[0, 0]
                if not np.allclose(delta, note[0]['envelope'][4:7], atol=1e-10, rtol=0):
                    raise ValueError(('Envelope mismatch', tag, label))
            bg = int(notes[0][1]['background'] is not None)
            cases.append((*tag, rate, bg, *(n[0]['onset'] for n in notes), *checksums))
            for label, trial in zip(pairs, notes[2:], strict=True):
                pairs[label].extend((*tag, *r) for r in metrics.compare([*notes[:2], trial]))
            levels.extend(windows.rows(tag, trajectories, ref_centers))
    if expected:
        raise ValueError('Missing development notes')
    metrics.save(args.out/'cases.csv', 'group key velocity rate bg ref_s J_s W_s K_s ref_sha J_sha W_sha K_sha', cases)
    for label, study in [('W', 'r126'), ('K', 'r137')]:
        metrics.report(args.out/study, label, pairs[label])
    metrics.report_absolute(args.out/'r139', absolute)
    windows.report(args.out/'r141', levels)
    info = dict(dll_sha256=hashes, descriptor=descriptor, numpy=np.__version__,
                scipy=scipy.__version__, python=sys.version, references=len(cases), pcm=len(absolute))
    (args.out/'run.json').write_text(json.dumps(info, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
