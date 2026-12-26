"""Private preparation and scoring of file-input 2AFC experiments. See docs/rd07/eartrial.md."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from itertools import product
import json
from math import gcd, log, sqrt
from pathlib import Path
import random
import secrets
import sys
import wave

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from scipy.stats import binom


DESIGN = Path(__file__).resolve().parents[1] / "measurements/rd07/eartrial-design.json"
D = json.loads(DESIGN.read_text(encoding="utf-8-sig"))
CELLS = ["-".join(x) for x in product(D["families"], D["registers"], D["dynamics"])]
N = len(CELLS) * D["per_cell"]
SCREEN = D["screen"]
POS = D["positive"]
FORMAT = D["format"]
QUESTIONS = {
    "count": "独立した短い音の数が多い方はどちらですか。",
    "sweep": "音の高さが低い方から高い方へ上がるのはどちらですか。",
    "modulation": "一定の高さの音の音量が周期的に大きくなったり小さくなったりする方はどちらですか。",
    "noise": "澄んだ一定の高さの音よりも、ザーッという雑音に聞こえる方はどちらですか。",
    "left": "左耳だけから音が聞こえる方はどちらですか。",
}
FIELDS = ["trial", "session", "choice", "comment", "run"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    with path.open("x", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2, allow_nan=False)
        fp.write("\n")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path, mandatory):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        fields = reader.fieldnames or []
        require(set(mandatory) <= set(fields) and len(fields) == len(set(fields)),
                f"missing or duplicate columns in {path}: expected {mandatory}")
        data = list(reader)
    require(data and all(None not in r and None not in r.values() for r in data),
            f"empty or malformed CSV: {path}")
    return [{k: v.strip() for k, v in r.items()} for r in data]


def guard_range(kind, n):
    lower = D["guards"][kind]
    return lower, n - lower


def radius(n):
    return sqrt(log(1 / D["alpha"]) / (2 * n))


def primary(k, n):
    p = k / n
    r = radius(n)
    lo, hi = max(0., p - r), min(1., p + r)
    return {"hits": k, "n": n, "accuracy": p, "ci90": [lo, hi],
            "inside": lo > D["chance"] - D["equivalence_margin"]
            and hi < D["chance"] + D["equivalence_margin"]}


def plan():
    """Union bound across overlapping gates; no assumption of independence between gates."""
    p = D["power_assumptions"]
    accepted = [k for k in range(N + 1) if primary(k, N)["inside"]]
    screen_n = SCREEN["repeats"] * len(SCREEN["tasks"])
    require(screen_n + N + POS["n"] == D["max_sessions"], "session cap mismatch")
    fail = {"primary": 2 * binom.cdf(min(accepted) - 1, N, p["target"]),
            "screen": binom.cdf(SCREEN["min_hits"] - 1, screen_n, p["screen"]),
            "positive": binom.cdf(POS["min_hits"] - 1, POS["n"], p["positive"])}
    limits = {}
    for kind, m in [("family", len(D["families"])), ("register_dynamic", N // D["per_cell"] // len(D["families"])),
                    ("cell", len(CELLS)), ("choice_A", 1)]:
        n = N // m
        lo, hi = guard_range(kind, n)
        limits[kind] = [m, n, lo, hi]
        fail[kind] = m * 2 * binom.cdf(lo - 1, n, p.get(kind, p["target"]))
    return {"primary_n": N, "primary_hits": [min(accepted), max(accepted)], "half_width": radius(N),
            "guards_groups_n_lo_hi": limits, "failure_upper": fail,
            "full_power_lower": max(0., 1 - sum(fail.values())),
            "screen_chance_pass": binom.sf(SCREEN["min_hits"] - 1, screen_n, .5),
            "positive_chance_pass": binom.sf(POS["min_hits"] - 1, POS["n"], .5)}


def read_clip(path, start, fmt):
    rate, x = wavfile.read(path)
    require(x.ndim in (1, 2) and (x.ndim == 1 or x.shape[1] in (1, 2)),
            "expected mono or stereo WAV")
    require(rate > 0 and np.isfinite(start) and start >= 0, "bad sample rate or start")
    a, n = round(start * rate), round(fmt["seconds"] * rate)
    x = x[a:a+n]
    require(len(x) == n, f"short WAV: {path}")
    if x.dtype.kind == "u":
        x = x.astype(float) - 128
    elif x.dtype.kind in "if":
        x = x.astype(float)
    else:
        raise ValueError("unsupported WAV encoding")
    require(np.isfinite(x).all(), "non-finite WAV")
    x = x.reshape(n, -1)
    channels = x.shape[1]
    if fmt["mono"]:
        x = x.mean(axis=1, keepdims=True)
    elif x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    g = gcd(rate, fmt["rate"])
    if rate != fmt["rate"]:
        x = resample_poly(x, fmt["rate"] // g, rate // g, axis=0)
    return x[:round(fmt["seconds"] * fmt["rate"])], [rate, n, channels]


def normalized(x, fmt):
    x = x.copy()
    require(len(x) == round(fmt["seconds"] * fmt["rate"]), "short clip after resampling")
    require(np.std(x, axis=0).max() > 1e-12, "silent or DC-only clip")
    # Only suppress clicks at the two cut points. Preserve background noise, stereo and release.
    ramp = np.linspace(0, 1, round(fmt["rate"] * .002))[:, None]
    x[:len(ramp)] *= ramp
    x[-len(ramp):] *= ramp[::-1]
    return x / np.sqrt(np.mean(x**2))


def encode(path, a, b, fmt):
    gap = np.zeros((round(fmt["gap"] * fmt["rate"]), a.shape[1]))
    pair = np.concatenate([a, gap, b])
    pcm = np.rint(pair * (30000 / np.max(np.abs(pair)))).astype("<i2")
    require(not np.array_equal(pcm[:len(a)], pcm[-len(a):]), "identical A/B signals")
    with wave.open(str(path), "wb") as fp:
        fp.setparams((a.shape[1], 2, fmt["rate"], 0, "NONE", "not compressed"))
        fp.writeframes(pcm.tobytes())


def screening(task, fmt, rng):
    t = np.arange(round(fmt["seconds"] * fmt["rate"])) / fmt["rate"]
    u = t / fmt["seconds"]
    f = rng.uniform(350, 700)
    sine = np.sin(2 * np.pi * f * t)
    if task == "count":
        def bursts(n):
            return sine * np.sin(np.pi * np.minimum(1., (u * n % 1) * 2)) ** 2
        a, b = bursts(4), bursts(2)
    elif task == "sweep":
        a, b = (np.sin(2 * np.pi * f * t * r) for r in (.5 + .75*u, 2 - .75*u))
    elif task == "modulation":
        a, b = sine * (.51 + .49 * np.cos(2*np.pi*6*u)), sine
    elif task == "noise":
        a, b = np.random.default_rng(rng.getrandbits(64)).normal(size=len(t)), sine
    elif task == "left":
        require(not fmt["mono"], "left/right requires stereo")
        x = np.column_stack([sine, np.zeros_like(t)])
        return x, x[:, ::-1]
    else:
        raise ValueError("unknown task")
    return tuple(np.repeat(x[:, None], 1 if fmt["mono"] else 2, axis=1) for x in (a, b))


def degraded(x, fmt):
    # Deliberately conspicuous periodic dropouts. Never part of the primary sample.
    u = np.arange(len(x)) / fmt["rate"]
    return x * ((u * 7 % 1) < .55)[:, None]


def format_for(args):
    fmt = dict(FORMAT, rate=args.rate, mono=args.mono, seconds=args.seconds)
    require(.5 <= args.seconds <= 30, "seconds must be 0.5..30")
    return fmt


def build(folder, mode, fmt, entries, provenance):
    require(entries, "no trials")
    folder.mkdir(parents=True, exist_ok=False)
    public, private = folder/"public", folder/"private"
    public.mkdir()
    private.mkdir()
    seed = secrets.randbits(256)
    rng = random.Random(seed)
    rng.shuffle(entries)
    run = secrets.token_hex(16)
    key = {"mode": mode, "format": fmt, "seed": seed, "run": run,
           "provenance": provenance, "trials": {}}
    questions, seen = [], set()
    for i, entry in enumerate(entries, 1):
        label = f"{i:03d}"
        kind = entry["kind"]
        if kind == "screen":
            x, y = screening(entry["stratum"], fmt, rng)
            questions.append([label, QUESTIONS[entry["stratum"]]])
        else:
            pair = []
            for side in (["real", "synth"] if kind == "target" else ["real"]):
                path = Path(entry[side])
                x, source = read_clip(path, entry[side+"_start"], fmt)
                source_digest = digest(path)
                if mode == "confirm":
                    require(entry[side+"_sha256"] == source_digest, "source changed after registration")
                entry[side+"_sha256"] = source_digest
                entry[side+"_source"] = source
                if mode == "confirm":
                    require(source[0] == fmt["rate"] and source[2] == 2,
                            "confirm requires native stereo 48 kHz sources")
                    sample_hash = sha256(np.rint(normalized(x, fmt) * 1e6).astype("<i8").tobytes()).hexdigest()
                    for token in [entry[side+"_sha256"], sample_hash]:
                        require(token not in seen, "reused material in confirm")
                        seen.add(token)
                pair.append(x)
            x, y = pair if kind == "target" else (pair[0], degraded(pair[0], fmt))
        x, y = normalized(x, fmt), normalized(y, fmt)
        correct = rng.choice("AB")
        if correct == "B":
            x, y = y, x
        path = public/(label+".wav")
        encode(path, x, y, fmt)
        key["trials"][label] = dict(entry, correct=correct, audio_sha256=digest(path))
    if questions:
        with (public/"questions.csv").open("x", encoding="utf-8", newline="") as fp:
            csv.writer(fp).writerows([["trial", "question"], *questions])
    with (folder/"responses.csv").open("x", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(FIELDS)
        writer.writerows([label, "", "", "", run] for label in key["trials"])
    write_json(private/"key.json", key)
    lock = {"run": run, "mode": mode, "n": len(entries), "design": digest(DESIGN),
            "tool": digest(Path(__file__)), "key": digest(private/"key.json")}
    if questions:
        lock["questions"] = digest(public/"questions.csv")
    write_json(folder/"commitment.json", lock)
    return lock


def check_rows(data):
    ids = [r["unit"] for r in data]
    require(all(ids) and len(set(ids)) == len(ids), "empty or duplicate unit")
    require(all(r["stratum"] and r["real"] for r in data), "missing stratum or recording")


def manifest_entries(path, confirm, ledger=None):
    data = rows(path, ["unit", "stratum", "real", "synth"])
    check_rows(data)
    if confirm:
        require(ledger is not None, "exclusion ledger required")
        exclusions = rows(ledger, ["group", "sha256"])
        require(all(r["group"] and is_digest(r["sha256"]) for r in exclusions),
                "invalid exclusion ledger")
        excluded_groups = {r["group"].casefold() for r in exclusions}
        excluded_sources = {r["sha256"] for r in exclusions}
    result = []
    for r in data:
        kind = r.get("kind", "target")
        require(kind == "target" or (confirm and kind == "positive"), "bad trial kind")
        item = {"unit": r["unit"], "stratum": r["stratum"], "kind": kind}
        if confirm:
            require(r.get("split") == "unseen" and r.get("group"), "missing held-out provenance")
            item["group"] = r["group"].casefold()
            require(item["group"] not in excluded_groups, "excluded group")
        for side in (["real", "synth"] if kind == "target" else ["real"]):
            require(r[side], "missing source path")
            item[side] = str((path.parent / r[side]).resolve(strict=True))
            item[side+"_start"] = float(r.get(side+"_start") or 0)
            if confirm:
                token = r.get(side+"_sha256", "")
                require(is_digest(token) and token not in excluded_sources, "missing or excluded source")
                item[side+"_sha256"] = token
        result.append(item)
    if confirm:
        require(len({r["group"] for r in result}) == len(result), "reused group")
        require(Counter(r["stratum"] for r in result if r["kind"] == "target") ==
                Counter({s: D["per_cell"] for s in CELLS}), "unbalanced target strata")
        require(len(result) == N + POS["n"], "wrong positive count")
    return result


def screen(args):
    require(args.repeats > 0, "positive repeat count required")
    tasks = SCREEN["tasks"] + (["left"] if args.stereo else [])
    entries = [{"kind": "screen", "stratum": task} for task in tasks * args.repeats]
    fmt = format_for(args)
    provenance = {}
    if args.registration is not None:
        require(fmt == FORMAT and args.repeats == SCREEN["repeats"] and not args.stereo,
                "registered screen must use default settings")
        provenance["registration"] = registration(args.registration)
    return build(args.folder, "screen", fmt, entries, provenance)


def is_digest(token):
    return isinstance(token, str) and len(token) == 64 and all(c in "0123456789abcdef" for c in token)


def registration(path):
    reg = read_json(path)
    require(reg.get("design") == digest(DESIGN) and reg.get("tool") == digest(Path(__file__)),
            "registration mismatch")
    for field in ["manifest", "candidate", "exclusion_ledger", "custody_plan"]:
        token = reg.get(field, "")
        require(is_digest(token), f"missing SHA-256: {field}")
    require(reg.get("listener") == D["listener"] and reg.get("attempt") == 1,
            "wrong listener or attempt")
    return reg


def prepare(args):
    fmt = format_for(args)
    confirm = args.registration is not None
    entries = manifest_entries(args.manifest, confirm, args.ledger)
    provenance = {"manifest": digest(args.manifest)}
    if confirm:
        require(fmt == FORMAT and args.controls is None, "confirm format or controls changed")
        reg = registration(args.registration)
        require(reg["manifest"] == provenance["manifest"], "manifest changed")
        require(reg["exclusion_ledger"] == digest(args.ledger), "exclusion ledger changed")
        require(args.screen_dir is not None, "screen required")
        evidence = screen_evidence(args.screen_dir, reg)
        provenance.update(registration=reg, screen=evidence)
    else:
        require(args.screen_dir is None and args.ledger is None, "pilot cannot claim confirm evidence")
        controls = 2 if args.controls is None else args.controls
        require(controls >= 0, "negative controls")
        pool = random.SystemRandom().sample(entries, len(entries))
        for i in range(controls):
            src = pool[i % len(pool)]
            entries.append({**{k: src[k] for k in ["unit", "stratum", "real", "real_start"]},
                            "kind": "positive"})
    return build(args.folder, "confirm" if confirm else "pilot", fmt, entries, provenance)


def load_run(folder):
    lock = read_json(folder/"commitment.json")
    path = folder/"private/key.json"
    require(lock["key"] == digest(path), "key changed")
    key = read_json(path)
    require(lock["run"] == key["run"] and lock["mode"] == key["mode"]
            and lock["n"] == len(key["trials"]), "commitment mismatch")
    if key["mode"] == "screen":
        require(lock["questions"] == digest(folder/"public/questions.csv"), "questions changed")
    if key["mode"] == "confirm":
        require(lock["design"] == digest(DESIGN) and lock["tool"] == digest(Path(__file__)),
                "design/tool changed")
    for label, item in key["trials"].items():
        require(item["audio_sha256"] == digest(folder/"public"/(label+".wav")), "audio changed")
    responses = rows(folder/"responses.csv", FIELDS)
    require(Counter(r["trial"] for r in responses) == Counter(list(key["trials"])),
            "incomplete or duplicate trial")
    for r in responses:
        require(r["run"] == key["run"], "wrong run")
        require(r["session"] and r["choice"] in ("A", "B"), "missing session or invalid choice")
        if key["mode"] == "confirm":
            require(r["comment"], "missing qualitative evidence")
    return key, responses


def screen_evidence(folder, reg):
    lock = read_json(folder/"commitment.json")
    key, responses = load_run(folder)
    require(lock["design"] == digest(DESIGN) and lock["tool"] == digest(Path(__file__)),
            "screen protocol mismatch")
    require(key["provenance"].get("registration") == reg, "pilot screen or different registration")
    require(key["mode"] == "screen" and key["format"] == FORMAT and
            Counter(t["stratum"] for t in key["trials"].values()) ==
            Counter(SCREEN["tasks"] * SCREEN["repeats"]), "wrong screen design")
    sessions = [r["session"] for r in responses]
    require(len(set(sessions)) == len(sessions) and all(r["comment"] for r in responses),
            "screen needs isolated sessions and comments")
    hits = sum(r["choice"] == key["trials"][r["trial"]]["correct"] for r in responses)
    require(hits >= SCREEN["min_hits"], "screen failed")
    return {"commitment": digest(folder/"commitment.json"), "responses": digest(folder/"responses.csv"),
            "hits": hits, "sessions": sessions}


def summary(observations):
    n = len(observations)
    hits = sum(observations)
    return {"hits": hits, "n": n, "accuracy": hits / n if n else None}


def group_summary(data):
    sums = defaultdict(list)
    for name, hit in data:
        sums[name].append(hit)
    return {k: summary(v) for k, v in sorted(sums.items())}


def confirmatory(targets, controls, choices):
    require(Counter(k for k, _ in targets) == Counter({s: D["per_cell"] for s in CELLS})
            and len(controls) == POS["n"] and len(choices) == N, "invalid confirm counts")
    main = primary(sum(hit for _, hit in targets), N)
    groups = {"family": group_summary((s.split("-", 1)[0], h) for s, h in targets),
              "register_dynamic": group_summary((s.split("-", 1)[1], h) for s, h in targets),
              "cell": group_summary(targets),
              "choice_A": {"all": summary([c == "A" for c in choices])}}
    failures = []
    if not main["inside"]:
        failures.append("primary")
    if sum(controls) < POS["min_hits"]:
        failures.append("positive")
    for kind, buckets in groups.items():
        for name, counts in buckets.items():
            lo, hi = guard_range(kind, counts["n"])
            if not lo <= counts["hits"] <= hi:
                failures.append(f"{kind}/{name}")
    return {"primary": main, "guards": groups, "failures": failures,
            "decision": "inconclusive" if failures else "numerical_gates_met_pending_external_audit"}


def score(args):
    folder = args.folder
    key, responses = load_run(folder)
    mode = key["mode"]
    sessions = {r["session"] for r in responses}
    out = {"run": key["run"], "mode": mode, "sessions": len(sessions),
           "responses_sha256": digest(folder/"responses.csv"),
           "commitment_sha256": digest(folder/"commitment.json")}
    targets, controls, choices = [], [], []
    for r in responses:
        t = key["trials"][r["trial"]]
        hit = r["choice"] == t["correct"]
        if t["kind"] == "positive":
            controls.append(hit)
        else:
            targets.append((t["stratum"], hit))
            choices.append(r["choice"])
    out["observed"] = summary([h for _, h in targets])
    out["strata"] = group_summary(targets)
    out["A_choices"] = choices.count("A")
    if mode == "screen":
        out["decision"] = "screen_only"
        if key["format"] == FORMAT and Counter(k for k, _ in targets) == Counter(SCREEN["tasks"] * SCREEN["repeats"]):
            out["screen_threshold_met"] = out["observed"]["hits"] >= SCREEN["min_hits"]
    else:
        out["positive"] = summary(controls)
        if mode == "pilot":
            out["decision"] = "pilot_only"
        else:
            require(args.screen_dir is not None, "screen evidence required")
            evidence = screen_evidence(args.screen_dir, key["provenance"]["registration"])
            require(evidence == key["provenance"]["screen"], "screen changed")
            require(len(sessions) == len(responses) and sessions.isdisjoint(evidence["sessions"]),
                    "session reuse")
            out.update(confirmatory(targets, controls, choices))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan")
    for cmd in ("screen", "prepare", "score"):
        p = sub.add_parser(cmd)
        if cmd == "prepare":
            p.add_argument("manifest", type=Path)
            p.add_argument("--controls", type=int)
            p.add_argument("--ledger", type=Path)
        if cmd in ("prepare", "screen"):
            p.add_argument("--registration", type=Path)
        if cmd == "screen":
            p.add_argument("--repeats", type=int, default=SCREEN["repeats"])
            p.add_argument("--stereo", action="store_true", help="add left/right task")
        else:
            p.add_argument("--screen-dir", type=Path)
        p.add_argument("folder", type=Path)
        if cmd != "score":
            p.add_argument("--rate", type=int, choices=[16000, 24000, 32000, 44100, 48000], default=FORMAT["rate"])
            p.add_argument("--mono", action="store_true")
            p.add_argument("--seconds", type=float, default=FORMAT["seconds"])
    args = parser.parse_args()
    try:
        if args.command == "plan":
            result = plan()
        else:
            result = {"screen": screen, "prepare": prepare, "score": score}[args.command](args)
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError, wave.Error) as exc:
        sys.exit(f"INVALID: {exc}")


if __name__ == "__main__":
    main()
