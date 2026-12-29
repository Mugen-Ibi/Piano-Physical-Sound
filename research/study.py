"""Run a repeatable acoustic study with either the CLI or a loaded Atelier library.

python -m research.study run A07-field-dev field dev path/to/atelier_engine.dll
python -m research.study decide A07-field-dev control "Verified against the CLI"
python -m research.study list
"""
import argparse
import json
from pathlib import Path
import sys

from .framework import provenance as log
from .framework import variant
from .framework.render import Batch

# The legacy metric modules keep their standalone entry points.
sys.path.insert(0, str(log.ROOT/'research/tools'))
import field_study
import maps_study
import paired_pedal
import ensemble


STUDIES = {
    'field': (field_study, 'field.json', ('dev', 'check', 'b1')),
    'maps': (maps_study, 'results.json', ('dev', 'check')),
    'paired': (paired_pedal, 'paired.json', ('dev', 'check')),
    'ensemble': (ensemble, 'ensemble.json', ('dev', 'check')),
}


def run(a):
    module, report, available = STUDIES[a.study]
    if a.split not in available:
        raise ValueError(f'Choose an open split from {available}')
    if a.cli and (a.backend != 'auto' or a.control):
        raise ValueError('Native-only backend or controls require a library')
    controls = {}
    for opt in a.control:
        key, sep, number = opt.partition('=')
        if not sep or key in controls:
            raise ValueError('Use unique name=value controls')
        controls[key] = float(number)
    target = a.binary.resolve(strict=True)
    if target.is_dir() and a.cli:
        raise ValueError('A variant directory provides a library')
    binary = variant.verify(target) if target.is_dir() else target
    memory = None if a.cli else Batch(binary, backend=a.backend, controls=controls)
    settings = dict(study=a.study, metric=log.digest(Path(module.__file__)), split=a.split,
                    usage='development' if a.split == 'dev' else 'repeat validation',
                    seed=None, rng='no resampling, deterministic stimuli and initial state',
                    workers=a.workers, options={}, method='cli' if a.cli else 'memory',
                    rendering=memory.descriptor if memory else dict(parameters='product defaults', rate=48000))
    if target.is_dir():
        settings['variant'] = variant.identity(target)
    run = log.Trial(a.id, binary, settings, root=a.root)
    dest = run.folder/'output'
    try:
        if a.study == 'paired':
            module.analyze(binary, dest, a.split, log.ROOT/'build-rd-ref/aalto07', a.workers, memory=memory)
        elif a.study == 'ensemble':
            module.run(binary, a.split, dest, a.workers, memory=memory, root=log.ROOT/'build-grand/ref/pcd')
        else:
            module.run(binary, a.split, dest, a.workers, memory=memory)
        if log.digest(binary) != run.start['binary']['sha256']:
            raise ValueError('Engine file changed during the study')
        if target.is_dir() and settings['variant'] != variant.identity(target):
            raise ValueError('Variant source changed during the study')
    except BaseException as exc:
        run.close(error=exc)
        raise
    run.close(result=dest/report)
    log.verify(run.folder)
    print(run.folder)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest='action', required=True)
    trial = commands.add_parser('run')
    trial.add_argument('id')
    trial.add_argument('study', choices=STUDIES)
    trial.add_argument('split', choices=['dev', 'check', 'b1'])
    trial.add_argument('binary', type=Path, help='Shared library, isolated variant folder, or CLI with --cli')
    trial.add_argument('--cli', action='store_true', help='Render original product WAVs, binary is an executable')
    trial.add_argument('--backend', choices=['sse2', 'avx2', 'auto'], default='auto')
    trial.add_argument('--control', action='append', default=[], help='Dimensionless C parameter, e.g. room=0.5')
    trial.add_argument('--workers', type=int, choices=range(1, 9), default=2)
    decision = commands.add_parser('decide')
    decision.add_argument('id')
    decision.add_argument('outcome', choices=['accept', 'reject', 'hold', 'control'])
    decision.add_argument('reason')
    listing = commands.add_parser('list')
    for command in (trial, decision, listing):
        command.add_argument('--root', type=Path, default=log.RUNS,
                             help='Independent ledger directory, e.g. for a clean replication')
    a = p.parse_args()
    if a.action == 'run':
        run(a)
    elif a.action == 'decide':
        log.decide(a.id, a.outcome, a.reason, root=a.root)
    else:
        for row in log.catalog(a.root):
            print(json.dumps(row, ensure_ascii=False))


if __name__ == '__main__':
    main()
