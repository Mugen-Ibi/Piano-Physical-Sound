"""A03 migration control. No sound device, no reference recordings.

Compare binary32 buffers directly, then separately compare complete CLI files.
Both binaries must be Release builds from the same toolchain on the same CPU.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import wave

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'research/tools'))
from performance import digest, profile


def cases():
    for rate in (44100, 48000, 88200, 96000):
        for mode, voices in [('chord', 1), ('chord', 16), ('wet', 32), ('wet', 64), ('chord', 88),
                             ('moving', 8), ('sse', 32), ('avx', 32), ('plate', 0)]:
            for block in ((31, 64) if mode in ('sse', 'avx') else (32, 64, 192) if mode == 'plate'
                          else (32, 64, 128, 192, 256, 512, 1024) if mode == 'moving' else (64,)):
                yield mode, rate, block, voices, math.ceil(.75*rate/block)


def run_probes(exe, folder):
    out = []
    for mode, rate, block, voices, n in cases():
        case = (mode, rate, block, voices, n)
        raw = folder/('-'.join(map(str, case))+'.f32')
        try:
            timing, sha = profile(exe, case, raw)
        except subprocess.CalledProcessError as err:
            if mode != 'avx' or err.returncode != 77:
                raise
            out.append(dict(case=list(case), skipped='unsupported'))
            continue
        size = raw.stat().st_size
        if size != n*block*(16 if mode in ('avx', 'sse') else 8) or timing['new_calls']:
            raise ValueError(f'Missing output or realtime allocation {case}')
        out.append(dict(case=list(case), bytes=size, sha256=sha, timing=timing))
    print('Floating-point buffers', len(out), sum(r.get('bytes', 0) for r in out), flush=True)
    return out


def file_digest(path):
    with path.open('rb') as stream:
        result = hashlib.sha256()
        for block in iter(lambda: stream.read(1048576), b''):
            result.update(block)
    return result.hexdigest()


def render_examples(exe, folder, scores):
    records = []
    for score in sorted(scores.glob('*.piano')):
        dest = folder/score.stem
        audio, midi = dest.with_suffix('.wav'), dest.with_suffix('.mid')
        for cmd, target in [('midi', midi), ('render', audio)]:
            subprocess.run([exe, cmd, score, target], cwd=ROOT, stdout=subprocess.DEVNULL, check=True)
        with wave.open(str(audio)) as stream:
            if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (48000, 2, 3):
                raise ValueError('Unexpected demo format')
            frames = stream.getnframes()
        records.append(dict(score=score.name, input=digest(score), wav=file_digest(audio), midi=digest(midi),
                            frames=frames, bytes=audio.stat().st_size))
        print('Demo', score.name, frames, flush=True)
    if not records:
        raise ValueError('No local scores')
    return records


def compare(base, current):
    if base['version'] != current['version'] or base['fixture'] != current['fixture']:
        raise ValueError('Control version changed')
    if base['examples'] != current['examples']:
        raise ValueError('Demo content changed')
    def signal(items):
        return [{k: v for k, v in row.items() if k != 'timing'} for row in items]
    a, b = [signal(d['buffers']) for d in (base, current)]
    if a != b:
        changed = [x['case'] for x, y in zip(a, b) if x != y]
        raise ValueError(f'Raw signal mismatch {changed}, sizes {len(a)} and {len(b)}')
    print('Exact matches', len(a), 'probe cases including skips,', len(base['examples']), 'demo pairs')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('bin', type=Path, help='Release binaries')
    p.add_argument('folder', type=Path)
    p.add_argument('--scores', type=Path, default=ROOT/'examples')
    p.add_argument('--compare', type=Path)
    p.add_argument('--probes-only', action='store_true')
    a = p.parse_args()
    folder = a.folder.resolve()
    if not folder.is_relative_to(ROOT):
        raise ValueError('Place snapshots inside the project')
    folder.mkdir(parents=True)
    perf, cli = [(a.bin/s).resolve(strict=True) for s in ['perf.exe', 'atelier.exe']]
    info = dict(version=1, cli=digest(cli), probe=digest(perf), fixture=digest(Path(__file__)),
                buffers=run_probes(perf, folder), examples=[])
    if not a.probes_only:
        info['examples'] = render_examples(cli, folder, a.scores.resolve())
    with (folder/'snapshot.json').open('x', encoding='utf8', newline='\n') as f:
        json.dump(info, f, allow_nan=False, indent=1)
        f.write('\n')
    if a.compare:
        compare(json.loads(a.compare.read_bytes()), info)


if __name__ == '__main__':
    main()
