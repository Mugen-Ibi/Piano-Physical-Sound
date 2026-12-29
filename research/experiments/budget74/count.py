"""Count work in copies of the AVX2 bank. No timers in these builds."""
from pathlib import Path
import subprocess
import sys


def injected(src, needle, replacement):
    if src.count(needle) != 1:
        raise ValueError(needle)
    return src.replace(needle, replacement)


target = Path(sys.argv[1])
target.mkdir(exist_ok=True, parents=True)
batch = Path('engine/numerics/contact4.h').read_text()
batch = injected(batch, 'F mm =', '''++work.rounds;
            work.idle += 4 - std::popcount(unsigned(_mm_movemask_ps(active)));
            F mm =''')
(target/'four.h').write_text(batch)
for version in ['before', 'after', 'gap']:
    original = subprocess.check_output(['git', 'show', '43b5a7b:engine/physics/strings.cpp']).decode()
    source = original if version == 'before' else Path('engine/physics/strings.cpp').read_text()
    if version == 'after':
        source = injected(source, 'slideLoss == 0 && (compression >= 0 || uniformWeights());', 'slideLoss == 0;')
    source = injected(source, '#include "numerics/contact4.h"', '#include "four.h"')
    source = injected(source, 'return solveContact(input);', '''ContactTrace stats;
        float force = solveContact(input, stats);
        ++work.single;
        work.scalarSteps += stats.iterations;
        return force;''')
    source = injected(source, 'forces = batch.solve', 'work.packed += 4; forces = batch.solve')
    source = injected(source, 'V v = add(z.pulseV, impulse);', '''++work.follow;
                    if (push > 0) ++work.mix;
                    V v = add(z.pulseV, impulse);''')
    (target/(version+'.inc')).write_text(source, encoding='utf8')
