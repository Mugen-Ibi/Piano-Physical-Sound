"""Derive a local probe from budget07, with explicit soft-pedal and velocity controls."""
from pathlib import Path
import sys


source = (Path(__file__).parents[1] / 'budget07/probe.cpp').read_text(encoding='utf8')
a = source.index('constexpr Case cases[] = {')
b = source.index('};', a)
source = source[:a] + '''constexpr Case cases[] = {
    {96000,21,88,2}, {96000,21,88,1}, {96000,21,88,5}, {96000,21,88,6},
    {96000,21,88,7}, {96000,21,88,8}, {48000,48,8,2}, {48000,48,8,1},
    {48000,48,8,6}, {48000,48,8,9}, {48000,60,1,1}, {96000,21,88,0},
    {96000,21,88,4}, {48000,48,8,3}
''' + source[b:]
a = source.index('            if (test.kind == 2')
b = source.index('            for (unsigned j', a)
source = source[:a] + '''            const int kind = test.kind;
            if (strike && (kind == 2 || kind >= 5)) {
                float soft = kind == 9 ? 67.f : kind == 5 ? 0.f :
                             kind == 6 || kind == 7 || (i/64)%2 ? 127.f : 0.f;
                events[count++] = {0, ATELIER_CONTROL, 67, soft};
            }
            const bool variable = kind == 2 || kind == 5 || kind == 6 || kind == 9;
''' + source[b:]
source = source.replace('float velocity = test.kind == 2 ?', 'float velocity = variable ?')
Path(sys.argv[1]).write_text(source, encoding='utf8')
