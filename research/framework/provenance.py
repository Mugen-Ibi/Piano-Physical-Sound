"""Append-only experiment folders. Keep binary and source identities separate."""
from __future__ import annotations

import datetime
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT/'artifacts/experiments'
CACHE_KEYS = {'CMAKE_GENERATOR', 'CMAKE_GENERATOR_PLATFORM', 'CMAKE_GENERATOR_TOOLSET',
              'CMAKE_BUILD_TYPE', 'CMAKE_CXX_FLAGS', 'CMAKE_CXX_FLAGS_RELEASE',
              'CMAKE_CXX_FLAGS_RELWITHDEBINFO', 'CMAKE_MSVC_RUNTIME_LIBRARY',
              'ATELIER_BUILD_SHARED', 'ATELIER_BUILD_APPS', 'ATELIER_BUILD_BENCHMARKS'}


def digest(p):
    with Path(p).open('rb') as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
        return h.hexdigest()


def write_new(path, payload):
    raw = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True, allow_nan=False)
    with Path(path).open('x', encoding='utf8', newline='\n') as f:
        f.write(raw + '\n')


def timestamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def git(*args):
    try:
        result = subprocess.run(['git', *args], cwd=ROOT, text=True, encoding='utf8',
                                capture_output=True, check=False)
        return result.stdout.strip() if result.returncode == 0 else None
    except FileNotFoundError:
        return None


def source_identity():
    # This is the tree observed at run start. A binary from another build
    # folder must never inherit the checkout's commit as its alleged origin.
    trees = ('engine', 'research')
    files = [p for d in trees for p in (ROOT/d).rglob('*')
             if not p.is_relative_to(ROOT/'research/measurements')
             and p.is_file() and p.suffix in ('.h', '.cpp', '.inc', '.cmake', '.in', '.txt', '.py',
                                             '.tsv', '.cu')]
    files.append(ROOT/'CMakeLists.txt')
    return dict(checkout=git('rev-parse', 'HEAD'), engine_tree=git('rev-parse', 'HEAD:engine'),
                modified=git('status', '--porcelain', '--', 'CMakeLists.txt', *trees,
                             ':(exclude)research/measurements'),
                files={p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(files)})


def build_identity(path):
    binary = path.resolve(strict=True)
    info = dict(file=binary.name, sha256=digest(binary), bytes=binary.stat().st_size)
    for directory in list(binary.parents)[:4]:
        cache = directory/'CMakeCache.txt'
        if cache.is_file():
            config = {}
            for line in cache.read_text(encoding='utf8', errors='replace').splitlines():
                key, _, tail = line.partition(':')
                if key in CACHE_KEYS:
                    config[key] = tail.partition('=')[2]
            for compiler in sorted(directory.glob('CMakeFiles/*/CMakeCXXCompiler.cmake')):
                text = compiler.read_text(encoding='utf8')
                for key, value in re.findall(r'set\((CMAKE_CXX_COMPILER_(?:ID|VERSION)) "([^"]*)"\)', text):
                    config[key] = value
            info.update(cache_sha256=digest(cache), observed_cmake=config,
                        binary_subdirectory=binary.relative_to(directory).parent.as_posix())
            break
    return info


def environment():
    deps = {}
    for name in ('numpy', 'scipy', 'soundfile'):
        try:
            deps[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            deps[name] = None
    return dict(os=platform.platform(), cpu=platform.processor(), arch=platform.machine(),
                logical_cpus=os.cpu_count(), python=sys.version, libraries=deps,
                threads={k: os.getenv(k) for k in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS')})


def location(name, root=RUNS):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,94}[A-Za-z0-9]', name):
        raise ValueError('Use a 2..96 character experiment ID')
    folder = root/name
    if folder.resolve().parent != root.resolve():
        raise ValueError('Experiment directory must be a direct child of the run root')
    return folder


class Trial:
    def __init__(self, name, binary, settings, *, root=RUNS):
        self.folder = location(name, root)
        self.start = dict(schema=1, experiment=name, started=timestamp(), binary=build_identity(binary),
                          checkout=source_identity(), environment=environment(), settings=settings)
        self.folder.mkdir(parents=True, exist_ok=False)
        write_new(self.folder/'start.json', self.start)
        self.timer = time.perf_counter()

    def close(self, *, result=None, error=None):
        record = dict(ended=timestamp(), wall_seconds=time.perf_counter()-self.timer,
                      start_sha256=digest(self.folder/'start.json'))
        if error is not None:
            record.update(status='failed', error=f'{type(error).__name__}: {error}')
        else:
            if not result or not result.resolve().is_relative_to(self.folder.resolve()):
                raise ValueError('A result from inside this run is required')
            record.update(status='measured', output=result.relative_to(self.folder).as_posix(),
                          output_sha256=digest(result))
        write_new(self.folder/'finish.json', record)


def verify(folder):
    end = json.loads((folder/'finish.json').read_bytes())
    if end['start_sha256'] != digest(folder/'start.json') or end['status'] != 'measured':
        raise ValueError('Changed start record or incomplete experiment')
    path = folder/end['output']
    if not path.resolve().is_relative_to(folder.resolve()) or digest(path) != end['output_sha256']:
        raise ValueError('Changed output')
    return end


def decide(name, outcome, reason, *, root=RUNS):
    if outcome not in ('accept', 'reject', 'hold', 'control') or not reason.strip():
        raise ValueError('A decision and its reason are required')
    folder = location(name, root)
    verify(folder)
    write_new(folder/'decision.json', dict(date=timestamp(), outcome=outcome, reason=reason,
                                          finish_sha256=digest(folder/'finish.json')))


def catalog(root=RUNS):
    for path in sorted(root.glob('*/start.json')):
        folder = path.parent
        start = json.loads(path.read_bytes())
        status = 'unfinished'
        outcome = None
        if (folder/'finish.json').exists():
            status = json.loads((folder/'finish.json').read_bytes())['status']
            if status == 'measured':
                verify(folder)
                if (folder/'decision.json').exists():
                    decision = json.loads((folder/'decision.json').read_bytes())
                    if decision['finish_sha256'] != digest(folder/'finish.json'):
                        raise ValueError(f'Changed finish record: {folder.name}')
                    outcome = decision['outcome']
        yield dict(id=folder.name, status=status, decision=outcome, started=start['started'],
                   engine=start['binary']['sha256'], settings=start['settings'])
