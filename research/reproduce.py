"""Recheck a study after a fresh build, in a separate, append-only ledger.

The reference records the exact original report, executable and finish digests.
A replica must reproduce every scientific field, including every audio hash and
the renderer settings. A different binary, elapsed time or worker count is OK.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from .compare import load_trial
from .framework import provenance as ledger
from .verify import audio_hashes


def canonical(result):
    encoded = json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode("utf8")).hexdigest()


def fingerprint(name, root):
    result, info = load_trial(name, root)
    directory = ledger.location(name, root)
    settings = json.loads((directory/"start.json").read_bytes())["settings"]
    # Only scheduling is allowed to differ. Keep split, method, controls,
    # reference hashes, model revision, patch list and metric code locked.
    settings.pop("workers", None)
    if "variant" in settings:
        settings["variant"].pop("finish_sha256")
    result.pop("engine")
    hashes = audio_hashes(result)
    scope = dict(study=info["study"], split=info["split"], metric=info["metric"],
                 settings=canonical(settings), payload=canonical(result), outputs=len(hashes),
                 wav_hash_list_sha256=sha256("".join(hashes).encode("ascii")).hexdigest())
    return dict(scope=scope, origin={k: info[k] for k in ("engine", "trace", "report")})


def collect(names, root):
    if not names or len(set(names)) != len(names):
        raise ValueError("Require a nonempty set of distinct experiment IDs")
    return dict(schema=1, records={name: fingerprint(name, root) for name in sorted(names)})


def confirm(reference, root):
    if reference.get("schema") != 1 or not isinstance(reference.get("records"), dict):
        raise ValueError("Expected an experiment fingerprint collection")
    replica = collect(list(reference["records"]), root)
    for name, new in replica["records"].items():
        locked = reference["records"][name]
        if new["scope"] != locked["scope"]:
            differences = sorted(k for k in new["scope"].keys() | locked["scope"].keys()
                                 if new["scope"].get(k) != locked["scope"].get(k))
            raise ValueError(f"Replication disagrees in {name} {differences}")
        if new["origin"]["trace"] == locked["origin"]["trace"]:
            raise ValueError(f"Reused the original run for {name}")
    return dict(**replica, reference=canonical(reference), reproduced=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    capture = actions.add_parser("capture")
    capture.add_argument("out", type=Path)
    capture.add_argument("names", nargs="+")
    capture.add_argument("--root", type=Path, default=ledger.RUNS)
    check = actions.add_parser("confirm")
    check.add_argument("reference", type=Path)
    check.add_argument("out", type=Path)
    check.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "capture":
        result = collect(args.names, args.root)
    else:
        result = confirm(json.loads(args.reference.read_bytes()), args.root)
    ledger.write_new(args.out, result)
    print(args.action, len(result["records"]), "runs",
          sum(x["scope"]["outputs"] for x in result["records"].values()), "audio hashes")


if __name__ == "__main__":
    main()
