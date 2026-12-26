"""Reuse the frozen loop and audit, reject any upstream drift."""
import hashlib
import sys
from pathlib import Path

base, build = map(Path, sys.argv[1:])
source = (base / 'probe.cpp').read_bytes()
assert hashlib.sha256(source).hexdigest() == '6344ff962a83c7378a7799f9325e0724e4e09c5624d79f194d6354f4de9c9a89'
s = source.decode().replace('\r\n', '\n')
head, loop = s.split('template<Wire method>\nvoid impact')
(build / 'base.h').write_text(head + '}\n')
loop = '    const Design' + loop.split('    const Design')[1].split('    pressures.write')[0]
for before, after in [
    ('p.speed * p.speed;', 'p.speed * p.speed + start.energy;'),
    ('.025f', '.100f'),
    ('Stored z{};', 'Stored z = start;'),
    ('double x = 0,', 'double x = z.position,'),
    ('const double d = 1.f - extra;', 'losses.update(i, key, rail, extra);'),
    ('string.predict<method>(d)', 'losses.predict<method>()'),
    ('string.advance<method>(d, f)', 'monitor.advance<method>(losses,key,f,v)'),
    ('z = state;', 'monitor.observe(key, i, f, x, v, nextX, nextV, compression, wh, u, losses);\n        z = state;'),
]:
    assert loop.count(before) == 1
    loop = loop.replace(before, after)
tail = "    csv << t.rate" + s.split("    csv << t.rate")[1].split("    csv << '\\n';")[0]
(build / 'loop.inc').write_text(loop + tail)
(build / 'header.inc').write_text('csv << std::setprecision' + s.split('csv << std::setprecision')[1].split('    for (int rate')[0].replace('rise\\n', 'rise'))

