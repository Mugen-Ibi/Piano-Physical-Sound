"""Post hoc robustness test. Fixed onset and broader, nominal frequency bands."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

from research.experiments.voicing07.collect import Batch, field, sources


def ratio(rate, raw, key, t):
    x = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
    frame = x[round(rate*t)+round(rate*.03):round(rate*t)+round(rate*.16)]
    p = np.sum(abs(np.fft.rfft(frame.T*np.hanning(len(frame))))**2, axis=0)
    order = np.fft.rfftfreq(len(frame), 1/rate) / (440*2**((key-69)/12))
    partials = [p[abs(order-n) < .30].sum() for n in range(1, 8)]
    return field.db(sum(partials[5:]))-field.db(sum(partials[:4]))


def main(root, libraries, folder):
    sources(root)
    models = [Batch(libraries/f'{label}.dll') for label in 'JIV']
    rows = json.loads((folder/'details.json').read_bytes())
    data = {(r['source'], r['key'], r['velocity']): r for r in rows}
    out = {}
    for split in ('dev', 'b1'):
        errors = []
        for group, k, v, path, _ in field.entries(split):
            if group not in ('Plath', 'BiVib') or v not in (100, 102) or not 45 <= k <= 66:
                continue
            row = data[group, k, v]
            assert field.sha(path) == row['sha'][0]
            target = ratio(*field.read(path), k, row['values'][0]['t'])
            values = []
            for i, model in enumerate(models, 1):
                digest, y = model.tone(k, v)
                assert digest == row['sha'][i]
                values.append(ratio(48000, y, k, row['values'][1]['t']))
            errors.append(np.abs(np.array(values)-target))
        out[split] = dict(n=len(errors), h67=np.mean(errors, axis=0).round(5).tolist())
    with (folder/'fixed.json').open('x', encoding='utf8') as f:
        json.dump(out, f, allow_nan=False)
        f.write('\n')
    print(out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('libraries', type=Path)
    parser.add_argument('folder', type=Path)
    main(**vars(parser.parse_args()))
