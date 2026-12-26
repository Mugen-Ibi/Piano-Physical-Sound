"""Static inventory of a Git tree, optional local sizes without opening inputs."""
import argparse
import ast
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess

ROOT = Path(__file__).resolve().parents[2]
NATIVE = {'.c', '.h', '.hpp', '.cpp', '.inl', '.cu'}
DECISIONS = re.compile(r'\b(?:if|for|while|case|catch)\b|\?|&&|\|\|')
NUMBER = re.compile(r'(?<!\w)(?:0x[\da-fA-F]+|\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?[fFuU]*\b')
WITHIN = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)
WIN = re.compile(r'^\s*#\s*include\s*<(?:windows|mmdeviceapi|d2d1|avrt|audioclient|mmsystem|psapi)\.h>', re.I | re.M)
SITES = {
    'launch': r'\b(?:subprocess\.(?:Popen|run|call|check_output|check_call)|os\.system)\s*\(',
    'temp': r'\b(?:TemporaryDirectory|NamedTemporaryFile|mkstemp|mkdtemp)\s*\(',
    'wav': r'\b(?:wave\.open|wavfile\.read|soundfile\.read|sf\.read)\s*\(',
    'fft': r'\b(?:rfft|fft|fftfreq|rfftfreq)\s*\(',
    'onset': r'\b(?:argmax|flatnonzero)\s*\([^;\n]*(?:[<>]=?|peak)',
    'level': r'\b(?:np\.log10|math\.log10)\s*\(',
}


def tree(revision):
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT)
    commit = git('rev-parse', '--verify', revision+'^{commit}').strip().decode('ascii')
    records = git('ls-tree', '-rzl', commit).split(b'\0')
    entries = []
    for record in records:
        if not record:
            continue
        raw, name = record.split(b'\t', 1)
        mode, kind, oid, size = raw.split()
        if kind == b'blob' and mode != b'120000':
            entries.append((name.decode('utf8'), oid, int(size)))
    return commit, entries


def sources(entries):
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        for name, oid, size in entries:
            suffix = Path(name).suffix
            if suffix not in NATIVE | {'.py'} and Path(name).name != 'CMakeLists.txt':
                continue
            proc.stdin.write(oid+b'\n')
            proc.stdin.flush()
            actual, kind, length = proc.stdout.readline().split()
            if actual != oid or kind != b'blob' or int(length) != size:
                raise ValueError('Unexpected source identity')
            data = proc.stdout.read(size)
            if len(data) != size or proc.stdout.read(1) != b'\n':
                raise ValueError('Short object')
            yield name, suffix, data.decode('utf-8-sig')
        proc.stdin.close()
        if proc.wait() != 0:
            raise ValueError('git cat-file did not complete')


def python_metrics(text, name, fingerprints):
    tree = ast.parse(text, filename=name)
    functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for node in functions:
        if node.end_lineno-node.lineno < 4:
            continue
        body = node.body[1:] if ast.get_docstring(node) is not None else node.body
        fingerprint = sha256(ast.dump(ast.Module(body=body, type_ignores=[])).encode('utf8')).hexdigest()
        fingerprints[fingerprint].append((name, node.lineno, node.name, node.end_lineno-node.lineno+1))
    longest = max(functions, key=lambda n: n.end_lineno-n.lineno, default=None)
    calls = {k: len(re.findall(p, text)) for k, p in SITES.items()}
    return dict(functions=len(functions), longest=longest.name if longest else None,
                longest_lines=longest.end_lineno-longest.lineno+1 if longest else 0,
                calls=calls)


def native_metrics(text):
    # Lexical gauges. These are not expanded compiler paths or cyclomatic complexity.
    s = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', ' ', text, flags=re.S)
    depth = maximum = 0
    for bracket in re.findall(r'[{}]', s):
        depth += 1 if bracket == '{' else -1
        maximum = max(maximum, depth)
    return dict(decision_tokens=len(DECISIONS.findall(s)), max_braces=maximum,
                numbers=len(NUMBER.findall(s)), local_includes=WITHIN.findall(text),
                windows_headers=len(WIN.findall(text)), lane_access=len(re.findall(r'\.m(?:128|256)_f32\b', s)))


def disk(folder):
    """Report logical sizes only. Skip Git metadata and links or reparse points."""
    groups = defaultdict(Counter)
    errors, skipped = 0, 0
    todo = [folder]
    while todo:
        parent = todo.pop()
        try:
            with os.scandir(parent) as stream:
                for entry in stream:
                    if entry.name == '.git':
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if entry.is_symlink() or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                            skipped += 1
                        elif stat.S_ISDIR(info.st_mode):
                            todo.append(Path(entry.path))
                        elif stat.S_ISREG(info.st_mode):
                            parts = Path(entry.path).relative_to(folder).parts
                            group = parts[0] if len(parts) >= 2 else '.'
                            g = groups[group]
                            g['files'] += 1
                            g['bytes'] += info.st_size
                            if entry.name.lower().endswith(('.wav', '.aiff', '.flac', '.aiff.prefix')):
                                g['audio_bytes'] += info.st_size
                    except OSError:
                        errors += 1
        except OSError:
            errors += 1
    return dict(groups=dict(sorted(groups.items())), errors=errors, skipped_links=skipped)


def audit(revision, local=False):
    commit, entries = tree(revision)
    groups, files, dup = defaultdict(Counter), {}, defaultdict(list)
    for name, _, size in entries:
        top = name.split('/')[0] if '/' in name else '.'
        groups[top]['files'] += 1
        groups[top]['bytes'] += size
    for name, suffix, body in sources(entries):
        top = name.split('/')[0] if '/' in name else '.'
        lines = body.splitlines()
        data = dict(lines=len(lines), nonempty=sum(bool(s.strip()) for s in lines))
        if suffix == '.py':
            data.update(python_metrics(body, name, dup))
            groups[top]['python_lines'] += len(lines)
        elif suffix in NATIVE:
            data.update(native_metrics(body))
            groups[top]['native_lines'] += len(lines)
        files[name] = data
    def copies(group):
        return len({r[0] for r in group}) > 1
    duplicated = sorted((g for g in dup.values() if copies(g)), key=lambda g: -g[0][-1])
    result = dict(version=1, revision=commit, tracked=groups, files=files, same_body=duplicated)
    if local:
        result['local_snapshot'] = disk(ROOT)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('revision')
    p.add_argument('out', type=Path)
    p.add_argument('--local', action='store_true')
    args = p.parse_args()
    data = audit(args.revision, args.local)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(data, stream, indent=1, ensure_ascii=False, allow_nan=False)
        stream.write('\n')


if __name__ == '__main__':
    main()
