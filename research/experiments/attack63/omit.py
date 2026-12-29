"""R63. Fixed clock pathway sensitivity. Run with the diagnostic patch only."""
import argparse
import json
import os
import shutil
from pathlib import Path

import numpy as np

from .diagnose import field, Batch, frame


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('h', type=Path)
    p.add_argument('probe', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    keys = range(76, 109)
    labels = 'h verify attack stretch second thirdFourth aboveFourth overtones first'.split()
    raw = []
    for label in range(-1, 8):
        os.environ['R63_OMIT'] = str(label)
        # Each MSVC module captures R63_OMIT independently at load.
        probe = args.output.with_suffix(f'.{label}.dll')
        if label >= 0:
            if probe.exists():
                raise FileExistsError(probe)
            shutil.copyfile(args.probe, probe)
        model = Batch(args.h if label == -1 else probe)
        signals = [model.instance().tone(k, 102, .2).astype(float) for k in keys]
        if label == -1:
            baseline = signals
        if label == 0 and not np.array_equal(signals, baseline):
            raise AssertionError('probe failed to reproduce H')
        raw.append([field.db(frame(x, 48000, k, 3, 48)) for x, k in zip(signals, keys)])
    x = np.array(raw)
    if any(np.array_equal(v, x[0]) for v in x[2:]):
        raise AssertionError([i for i, v in enumerate(x) if np.array_equal(v, x[0])])
    out = {}
    for a, b in [(76, 80), (81, 90), (91, 99), (100, 108), (105, 108)]:
        subset = x[:, a-76:b-75, :].mean(axis=1)
        data = (subset-subset[0]).round(4)
        out[f'{a}-{b}'] = dict(zip(labels[2:], data[2:].tolist()))
        print(a, b, 'level, air, partial, inter', subset[0].round(1), data[2:].round(1))
    args.output.write_text(json.dumps(out, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    main()
