"""R38h. Keep recording errors, synthetic differences and regression failures separate."""

import json
from pathlib import Path
import re
import xml.etree.ElementTree as et

import numpy as np

from research.experiments.velocity import compare, contrasts, field
from research.experiments.velocity.law import acoustic_metrics
from research.framework import provenance as ledger, regression, variant
from research.reproduce import canonical

from ..instrument import proof, report
from .audio import NAMES, PLAN, instruments, parser, require


def windows(rows, names):
    result = {}
    for source in ("maps", "b1"):
        selected = [r for r in rows if r["set"] == source]
        pairs = contrasts.pairs(selected, *compare.ENDPOINTS[source][0])
        result[source] = {
            band: acoustic_metrics.impulses([(a, b) for a, b in pairs if lo <= a["key"] <= hi], names)
            for band, (lo, hi) in compare.BANDS.items()
        }
    return result


def primary(rows, names, dynamic):
    """Expose both unrounded R38d decisions separately, including when both fail."""
    result = {}
    for source in ("maps", "b1"):
        cohort = [r for r in rows if r["set"] == source]
        pairs = contrasts.pairs(cohort, *compare.ENDPOINTS[source][0])
        out = result[source] = {}
        for field_name in ("level", "bright"):
            width = np.asarray([[a[n][field_name] - b[n][field_name] for n in ("real", *names)]
                                for a, b in pairs])
            errors = np.median(abs(width[:, 1:] - width[:, :1]), axis=0)
            change = errors - errors[0]
            out[field_name] = dict(absolute=errors.tolist(), increase=change.tolist(),
                                   above_limit=(change > 0.10).tolist())
        combined = [any(d["above_limit"][i] for d in out.values()) for i in range(len(names))]
        require(combined == dynamic[source]["holds"], "Disagreement with R38d")
    return result


def difference(pairs):
    """Each pair is (new, reference) for a single strike, never a velocity contrast."""
    def stats(x):
        require(np.isfinite(x).all(), "Non-finite synthetic comparison")
        return dict(n=len(x), median=float(np.median(x)), median_abs=float(np.median(abs(x))),
                    max_abs=float(abs(x).max()))

    def vector(x):
        return [*(x[k] for k in compare.FIELDS), x["attack"] + x["level"], x["peak"], x["own"]]

    fields = (*compare.FIELDS, "strike", "peak", "own")
    delta = np.array([[vector(a), vector(b)] for a, b in pairs])
    out = {k: stats(column) for k, column in zip(fields, (delta[:, 0] - delta[:, 1]).T, strict=True)}
    erb = np.array([[a["erb"], b["erb"]] for a, b in pairs])
    require(erb.shape == (len(pairs), 2, 40), "Missing ERB bands")
    out["erb_mae"] = stats(abs(erb[:, 0] - erb[:, 1]).mean(axis=1))
    out["pcm_equal"] = sum(a["hash"] == b["hash"] for a, b in pairs)
    if "tail" in pairs[0][0]:
        out["tail"] = stats(np.array([a["tail"] - b["tail"] for a, b in pairs]))
        valid = [a["pitch"] - b["pitch"] for a, b in pairs if None not in (a["pitch"], b["pitch"])]
        out["pitch"] = stats(np.array(valid)) if valid else None
    return out


def match(row, prior, original):
    for k in ("set", "id", "key", "sha", "v", "mid", "dyn", "ped", "real", "S", "K"):
        require(row.get(k) == prior.get(k) == original.get(k), "Changed performance")
    require(row["t"] == prior["t"] and row["old"] == prior["old"] == original["B"], "Changed R37d")
    require(row["control"] == prior["control"], "Control waveform or features differ from R38d")
    require(all(row["control"][k] == original["B"][k] for k in original["B"] if k in row["control"]),
            "Control features differ from R37d")
    return dict(row, A1=prior["A1"], A3=prior["A3"])


def synthetic(args, start, rows):
    old_start, end, old = proof.audio.load(args.earlier, args.old_sound or args.earlier / "sound1")
    recorded = ledger.ROOT / "research/measurements/rd07/coupled-audio.json"
    saved = proof.read(recorded)
    # R38d added contrasts.py and field.py to the directory after recording
    # its source inventory. Verify every original entry and all current inputs.
    prior, current = old_start["original"], start["original"]
    require(old_start["backend"] == start["backend"]
            and all(prior[k] == current[k] for k in ("sha256", "rows", "summaries"))
            and prior["sources"].items() <= current["sources"].items()
            and current == compare.legacy.verify("velocity", args.original), "Changed reference")
    for name in ("control", "A1", "A3"):
        require(canonical([r[name]["hash"] for r in old]) == saved["audio"][name], "Different R38d PCM")
    original = map(json.loads, (args.original / "rows.jsonl").read_bytes().splitlines())
    joined = [match(*triple) for triple in zip(rows, old, original, strict=True)]
    out = dict(previous=ledger.digest(recorded), rows=end["rows"], matched=len(joined))
    for source in ("maps", "b1"):
        cohort = [r for r in joined if r["set"] == source]
        out[source] = {
            a + law + "-" + b + law: difference([(r[a + law], r[b + law]) for r in cohort])
            for law in ("1", "3") for a, b in (("D", "A"), ("F", "A"), ("F", "D"))
        }
    return out


def failures(xml, issues):
    def message(case):
        text = case.text
        if text:
            # Keep the exceptions and filenames, leave host paths in local JUnit.
            text = re.sub(r"""[a-zA-Z]:[\\/][^'"\n]*[\\/]""", "", text)
        return dict(tag=case.tag, attributes=case.attrib, text=text)

    messages = {}
    for case in et.parse(xml).findall(".//testcase"):
        name = case.attrib["name"]
        if name in issues:
            messages[name] = [
                message(c)
                for c in case if c.tag in ("failure", "error", "skipped", "system-out", "system-err")
            ]
    require(set(messages) == set(issues), "Missing test output")
    return messages


def regression_results(args):
    tests = {}
    settings = set()
    for name in NAMES:
        folder = args.folder / "check" / name
        identity = variant.identity(args.precision / "engines" / name)
        identity.pop("changes")
        data = tests[name] = proof.tests(folder, identity)
        del data["seconds"]
        data["messages"] = failures(folder / "tests.xml", data["issues"])
        start = proof.read(folder / "start.json")
        config, build, ctest = start["commands"]
        junit = ctest.index("--output-junit") + 1
        require(Path(ctest[junit]) == (folder / "tests.xml").resolve(), "Different CTest log")
        ctest[junit] = "tests.xml"
        settings.add(canonical([start["archived"], config, build, ctest, start["inputs"]["tests/hammer.cpp"]]))
    require(len(settings) == 1 and not tests["control"]["issues"], "Changed or failing baseline tests")
    return tests


def flags(dynamic, strike, static, tests, i, name):
    reasons = ["CTest_" + k for k in tests[name]["issues"]]
    for source in ("maps", "b1"):
        if dynamic[source]["holds"][i]:
            reasons.append(source + "_span")
        if strike[source]["high"]["above_half_db"][i]:
            reasons.append(source + "_high_strike")
    for piano, metrics in static["results"][name].items():
        reasons.extend(piano + "_" + flag for flag in metrics["hold"])
    return reasons


def evaluate(args):
    paths, tags = instruments(args)
    start, end, rows = compare.load(args.folder / "sound", "R38h", PLAN, tags)
    require(start["names"] == list(NAMES) and start["control"] == "control", "Changed instrument order")
    comparisons = synthetic(args, start, rows)
    dynamic = contrasts.summarize(rows, NAMES)
    strike = windows(rows, NAMES)
    static = field.study(args.prefix, args.precision / "engines", paths, args.runs)
    require(static["baseline"] == report.R32, "R32 field baseline mismatch")
    tests = regression_results(args)
    holds = {k: flags(dynamic, strike, static, tests, i, k) for i, k in enumerate(NAMES[1:], 1)}
    pcm = {k: canonical([r[k]["hash"] for r in rows]) for k in NAMES}
    require(len(set(pcm.values())) == len(NAMES), "Duplicate PCM")
    return dict(id="R38h", script=ledger.digest(__file__), method=ledger.digest(contrasts.__file__),
                impulse_method=ledger.digest(acoustic_metrics.__file__), regression=ledger.digest(regression.__file__),
                start=start, output=end, audio=pcm, field=static, dynamics=dynamic, absolute_impulse=strike,
                primary=primary(rows, NAMES, dynamic), synthetic=comparisons, ctest=tests, holds=holds)


if __name__ == "__main__":
    p = parser(__doc__)
    p.add_argument("prefix")
    p.add_argument("out", type=Path)
    p.add_argument("--runs", type=Path, default=ledger.RUNS)
    p.add_argument("--old-sound", type=Path)
    args = p.parse_args()
    data = evaluate(args)
    print(data["holds"])
    ledger.write_new(args.out, data)
