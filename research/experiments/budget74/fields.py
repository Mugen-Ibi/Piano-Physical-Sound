"""Check explicit trace fields separately from PCM. Keep each whole-run cycle count."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys


def summarize(directory):
    versions = ['before', 'after', 'gap']
    result = {}
    for extension in ('pcm', 'bin'):
        data = [(directory/f'explicit-{version}.{extension}').read_bytes() for version in versions]
        if not data[0] or not data[0] == data[1] == data[2]:
            raise ValueError(extension)
        result[extension] = dict(bytes=len(data[0]), sha256=sha256(data[0]).hexdigest())
    result['cycles'] = {}
    for version in versions:
        with (directory/f'explicit-{version}.csv').open() as file:
            rows = [list(map(int, x)) for x in csv.reader(file)]
        if len(rows) != 24:
            raise ValueError(version)
        for test, name in enumerate(('prism', 'spindle', 'chords')):
            case = result['cycles'].setdefault(name, {})
            blocks = rows[8*test:8*test+8]
            case[version] = {}
            for i, (index, length, step, trace, traces, cycles) in enumerate(blocks):
                if (index != test or i != step or trace != (i%4 in (1,2)) or
                        length != (65536 if test==2 else 192000) or traces != trace*[16,13,12][test]):
                    raise ValueError(version)
                case[version].setdefault('on' if trace else 'off', []).append(cycles)
    return result


if __name__ == '__main__':
    source, target = map(Path, sys.argv[1:])
    target.write_text(json.dumps(summarize(source), indent=2)+'\n', encoding='utf8')
