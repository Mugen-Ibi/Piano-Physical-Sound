"""Run the optional plate generator and record machine and transfer metrics."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / "build-plate" / "plate.exe"
QUERY = ["utilization.gpu", "utilization.memory", "memory.used",
         "clocks.current.sm", "clocks.current.memory", "power.draw"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reject_invalid():
    with tempfile.TemporaryDirectory() as root:
        sentinel, target = Path(root)/"existing.bin", Path(root)/"other.bin"
        sentinel.write_bytes(b"keep")
        cases = [[], ["--out"], ["--unknown"], ["--out", sentinel], ["--out", root],
                 ["--out", target, "--rate"], ["--out", target, "--out", sentinel],
                 ["--rate", "48000", "--rate", "96000", "--out", target],
                 ["--out", target, "--bench", "--bench"], ["--out", "--rate"]]
        cases += [["--out", target, "--rate", r] for r in
                  ["0", "-1", "31999", "192001", "48000hz", "44.1", " 48000", ""]]
        for args in cases:
            proc = subprocess.run([EXE, *args], capture_output=True, timeout=4)
            if proc.returncode != 1 or not proc.stderr.startswith(b"plate:"):
                raise AssertionError((args, proc))
            assert sentinel.read_bytes() == b"keep" and not target.exists()
        print(f"rejected {len(cases)} invalid or unsafe invocations")
        return len(cases)


def sample(text):
    try:
        return float(text)
    except ValueError:
        # The dGPU may be asleep at startup. Never substitute a measured zero.
        return None


def run(rate, out):
    with tempfile.TemporaryDirectory() as root:
        log = Path(root)/"gpu.csv"
        with log.open("w") as fd:
            monitor = subprocess.Popen(
                ["nvidia-smi", "--id=0", "--query-gpu="+",".join(QUERY),
                 "--format=csv,noheader,nounits", "-lms", "100"],
                stdout=fd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                time.sleep(.5)
                t = time.perf_counter()
                proc = subprocess.run([EXE, "--bench", "--rate", str(rate), "--out", out],
                                      stdout=subprocess.PIPE, check=True, text=True)
                wall = time.perf_counter() - t
                print(proc.stdout, end="")
                time.sleep(.2)
            finally:
                if monitor.poll() is None:
                    monitor.terminate()
                monitor.wait()
        with log.open() as fd:
            data = [list(map(sample, row)) for row in csv.reader(fd) if len(row) == len(QUERY)]
        if not data:
            raise RuntimeError("nvidia-smi did not return any data")
        print(f"wall_s={wall:.3f}, nvidia-smi samples {len(data)}")
        summary = {}
        for name, values in zip(QUERY, zip(*data)):
            valid = [v for v in values if v is not None]
            if not valid:
                raise RuntimeError(f"No valid nvidia-smi samples for {name}")
            summary[name] = dict(first=valid[0], mean=round(sum(valid)/len(valid), 2),
                                 median=statistics.median(valid), peak=max(valid),
                                 missing=len(data) - len(valid))
            print(name, summary[name])
        sha = digest(out)
        print("sha256", sha)
        return dict(rate=rate, sha256=sha, wall_s=round(wall, 4),
                    generator=proc.stdout.splitlines(), summary=summary,
                    samples_by_column={name: list(values) for name, values in zip(QUERY, zip(*data))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rate", default=48000, type=int)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--repeat", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report and args.report.exists():
        parser.error("report path already exists")
    if args.out and args.out.exists():
        parser.error("output path already exists")
    report = dict(source_sha256=digest(Path(__file__).with_name("plate.cu")),
                  build_script_sha256=digest(ROOT/"research/tools"/"build_plate.ps1"),
                  gpu=subprocess.check_output(
                      ["nvidia-smi", "--id=0", "--query-gpu=name,driver_version,memory.total",
                       "--format=csv,noheader"], text=True).strip(),
                  nvcc=subprocess.check_output(["nvcc", "--version"], text=True).splitlines()[-2:],
                  rejected_cases=reject_invalid(), sample_request_ms=100,
                  metrics_units=["%", "%", "MiB", "MHz", "MHz", "W"], runs=[])
    with tempfile.TemporaryDirectory() as root:
        for i in range(args.repeat):
            dest = (args.out if i == 0 and args.out else Path(root)/f"plate-{i}.bin")
            report["runs"].append(run(args.rate, dest))
    if args.report:
        with args.report.open("x", encoding="utf-8", newline="\n") as f:
            # A single CSV-like list per metric keeps the checked-in trace reviewable.
            text = json.dumps(report, indent=2)
            for row in report["runs"]:
                for values in row["samples_by_column"].values():
                    block = json.dumps(values, indent=2).replace("\n", "\n        ")
                    text = text.replace(block, json.dumps(values))
            f.write(text)
            f.write("\n")
    if len({row["sha256"] for row in report["runs"]}) != 1:
        raise AssertionError("Runs did not agree byte-for-byte")
