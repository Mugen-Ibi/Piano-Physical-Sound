"""Rebuild the four locked R26 mechanisms in isolated, constant-parameter engines.

R22 is the post-extraction, pre-trim engine. Compare its outputs with the
original d2d21c0 dynamic experiments before treating the ports as equivalent.
"""
import argparse
from dataclasses import dataclass
import math
from pathlib import Path

from research.experiments.trim import REV
from research.framework.variant import Edit, build, verify

REVISIONS = {"R22": REV, "R32": "28792b5"}
HEADER = "physics/returns.h"
FRAME = "        tune(i, f, dt, loss, 1 / std::sqrt(1 + f * f / 270000.f), .73f * std::sin(.021f * f));"
BED = "            ring.tune(i, hz, dt, loss, weight, side);"
RATES = (7.55, 14.3, 11.5, 14.5)
HZ = (86.1, 108.3, 67., 130.)


@dataclass(frozen=True)
class Change:
    frame_loss: float
    frame_level: float | None = None  # None uses sqrt(interpolated loss ratio)
    bed_loss: float = 1.
    bed_level: float | None = None  # None matches the integral of squared envelope


CHOICES = {"base": Change(1.), "bottom": Change(.55, .8), "wood": Change(.63, .72, .50, .65),
           "even": Change(.55), "flash": Change(.55, None, .46)}


def energy(rate, hz=None):
    """Integral for one unit bed impulse with a 31/s rise.

    hz=None integrates just the envelope squared, as used in R26c.
    With hz given, also integrate the sine carrier squared, in continuous time.
    """
    if not math.isfinite(rate) or rate <= 0 or (hz is not None and (not math.isfinite(hz) or hz <= 0)):
        raise ValueError("Expected positive finite loss and frequency")

    def integral(q):
        if hz is None:
            return 1/q
        w = 2*math.pi*hz
        return 2*(w/q)*w/(q*q+4*w*w)

    return integral(2*rate) - 2*integral(2*rate+31) + integral(2*rate+62)


def bed_check(treatment):
    out = []
    for rate, hz in zip(RATES, HZ, strict=True):
        new = rate*treatment.bed_loss
        gain = treatment.bed_level
        if gain is None:
            gain = math.sqrt(energy(rate)/energy(new))
        out.append(dict(rate=rate, hz=hz, gain=gain,
                        envelope_db=10*math.log10(gain**2*energy(new)/energy(rate)),
                        impulse_db=10*math.log10(gain**2*energy(new, hz)/energy(rate, hz))))
    return out


def edits(name):
    if name == "base":
        return []
    treatment = CHOICES[name]
    scale = ("std::sqrt(factor)" if treatment.frame_level is None
             else f"mix(1.f, {treatment.frame_level}f, reach)")
    frame = f"""        const float reach = 1 - ease((f - 137.f) / 160.f);
        const float factor = mix(1.f, {treatment.frame_loss}f, reach);
        tune(i, f, dt, loss * factor, {scale} / std::sqrt(1 + f * f / 270000.f), .73f * std::sin(.021f * f));"""
    changes = [Edit(HEADER, FRAME, frame)]
    if treatment.bed_loss == 1.:
        return changes
    if treatment.bed_level is None:
        bed = f"""            auto power = [](float r) {{ return .5f/r + .5f/(r+31) - 2.f/(2*r+31); }};
            const float old = power(loss);
            loss *= {treatment.bed_loss}f;
            weight *= std::sqrt(old/power(loss));"""
    else:
        bed = f"""            loss *= {treatment.bed_loss}f;
            weight *= {treatment.bed_level}f;"""
    changes.append(Edit(HEADER, BED, bed+"\n"+BED))
    return changes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--basis", choices=REVISIONS, default="R22")
    parser.add_argument("--names", choices=CHOICES, nargs="+", default=list(CHOICES))
    args = parser.parse_args()
    for name in args.names:
        target = args.out/name
        build(target, REVISIONS[args.basis], edits(name))
        print(name, verify(target), flush=True)
