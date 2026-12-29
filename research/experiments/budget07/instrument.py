"""Compile an instrumented copy of each string bank, separate from timing."""
from pathlib import Path
import subprocess
import sys

folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
for ref, name in zip(sys.argv[2:4], ('base', 'trial')):
    s = subprocess.check_output(['git', 'show', ref+':engine/physics/strings.cpp']).decode()
    if name == 'base':
        marker = 'const float force = solveContact(input);'
        assert s.count(marker) == 1
        s = s.replace(marker, marker + '\n        record(midi, life, contact, freeCompression, force);')
    else:
        marker = 'return solveContact(input);'
        assert s.count(marker) == 1
        s = s.replace(marker, '''const float force = solveContact(input);
        record(midi, life, contact, freeCompression, force);
        return force;''')
        marker = 'forces = batch.solve(_mm_load_ps(free), pack([](Key &x) { return x.compression; }));'
        assert s.count(marker) == 1
        s = s.replace(marker, marker + '''
                for (int j = 0; j < 4; ++j)
                    record(k[j]->midi, k[j]->life, k[j]->contact, free[j], simd::get(forces,j));
                batched += 4;''')
    (folder / (name+'.inc')).write_text(s, encoding='utf8')

# Reuse R41's same one-million-input distribution, including the six edge families.
pilot = Path(__file__).parents[2]/'benchmarks/attack/next/solver.cpp'
s = pilot.read_text(encoding='utf8')
s = s.replace('#include "baseline.h"', '#include "numerics/contact4.h"')
start = s.index('    piano::reference::ContactTrace a{};')
end = s.index('    ++samples;', start)
s = s[:start]+'''    using namespace piano::physics;
    static Contact items[4];
    static unsigned cursor{};
    items[cursor++] = x;
    if (cursor < 4)
        return true;
    cursor = 0;
    auto pack = [](float Contact::*member) {
        return _mm_setr_ps(items[0].*member, items[1].*member, items[2].*member, items[3].*member);
    };
    ContactBatch batch{pack(&Contact::compliance),pack(&Contact::dt),pack(&Contact::stiffnessN),
                       pack(&Contact::power),pack(&Contact::hysteresis)};
    auto forces = batch.solve(pack(&Contact::freeCompression),pack(&Contact::compression));
    for (int j=0; j<4; ++j) {
        ContactTrace b{};
        const float old = solveContact(items[j], b);
        const float value = piano::simd::get(forces,j);
        if (!std::isfinite(value) || std::bit_cast<unsigned>(old)!=std::bit_cast<unsigned>(value)) {
            std::fprintf(stderr, "Mismatch at %llu: %g, %g", samples, old, value);
            return false;
        }
''' + s[end:].replace('    return true;', '    }\n    return true;', 1)
(folder/'solver.cpp').write_text(s, encoding='utf8')
