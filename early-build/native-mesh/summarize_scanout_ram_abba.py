"""Compare app counts and scanout latency by matched workload phase."""

import argparse
import csv
from pathlib import Path
import re
from statistics import median
import sys


PLANS = (
    ("scan-scalar1", "scalar", "forward"),
    ("scan-batch1", "batch", "forward"),
    ("scan-batch2", "batch", "reverse"),
    ("scan-scalar2", "scalar", "reverse"),
)
COPY = re.compile(
    r"MiniIOMobileFramebuffer: (\d+) frames shown from the display's buffers, "
    r"(\d+) us a copy \(surface \d+, (\d+) bytes a row\)"
)
WORKERS = re.compile(r"MiniIOMobileFramebuffer: \d+ parallel display copies \((\d+) workers\)")
BATTERY = re.compile(r"Android before Fastboot: battery=(\S+) battery_temp=(\S+)")


def load(prefix):
    with Path(f"{prefix}-foreground.tsv").open(encoding="utf-8-sig", newline="") as timings:
        phases = list(csv.DictReader(timings, delimiter="\t"))
    if [(p["phase"], p["mode"]) for p in phases] != [
        ("1", "sync"), ("2", "async"), ("3", "async"), ("4", "sync")
    ]:
        raise ValueError(f"{prefix} has incomplete foreground phases")
    if any(int(p["app_completed"]) <= 0 or not p["scanout_path_p95_ms"] for p in phases):
        raise ValueError(f"{prefix} is missing frame or scanout timings")
    checkpoints = sorted(prefix.parent.glob(f"{prefix.name}-checkpoint-mesh_stress_phase*.log"))
    checkpoints.append(Path(f"{prefix}-checkpoint-mesh_stress_end.log"))
    copies = set()
    counts = set()
    for capture in checkpoints:
        log = capture.read_text(encoding="utf-8", errors="replace")
        copies.update(tuple(map(int, row)) for row in COPY.findall(log))
        counts.update(map(int, WORKERS.findall(log)))
    if counts != {2} or not copies or len({row[0] for row in copies}) != len(copies):
        raise ValueError(f"{prefix} has missing or conflicting hardware display timings")
    # Each reported timing is the cumulative average since boot. Keep the
    # first and last frame counters so the scope is visible in the output.
    first_count, _, _ = min(copies)
    last_count, last_average, _ = max(copies)
    runner = Path(f"{prefix}-runner.log")
    battery = None
    if runner.exists():
        data = runner.read_bytes()
        encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        battery = BATTERY.search(data.decode(encoding, errors="replace"))
    return phases, first_count, last_count, last_average, battery.group(2) if battery else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("--paired", action="store_true", help="Require both orders")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("label", "variant", "order", "phase", "mode", "app_frames", "app_fps",
                     "compositor_gap_p95_ms", "scanout_path_p95_ms", "over_18_ms",
                     "max_soc_c", "gpu_cap_min_mhz", "copy_counter_first", "copy_counter_last",
                     "copy_cumulative_avg_us", "start_battery_temp"))
    available = {}
    for name, variant, order in PLANS:
        prefix = args.base.with_name(f"{args.base.name}-{name}")
        if not Path(f"{prefix}-foreground.tsv").is_file() and not args.paired:
            continue
        phases, first, last, average, temp = load(prefix)
        available[variant, order] = phases
        for p in phases:
            writer.writerow((name, variant, order, p["phase"], p["mode"], p["app_completed"],
                             f'{int(p["app_completed"]) / float(p["seconds"]):.3f}', p["p95_ms"],
                             p["scanout_path_p95_ms"], p["over_18_ms"], p["max_soc_c"],
                             p["gpu_cap_mhz_min"], first, last, average, temp))
    for order in ("forward", "reverse"):
        baseline = available.get(("scalar", order))
        batch = available.get(("batch", order))
        if baseline and batch:
            a = sum(int(p["app_completed"]) for p in baseline)
            b = sum(int(p["app_completed"]) for p in batch)
            deltas = [float(y["scanout_path_p95_ms"]) - float(x["scanout_path_p95_ms"])
                      for x, y in zip(baseline, batch)]
            print(f"{order}: batch {b}/{a} frames ({(b / a - 1) * 100:+.2f}%), "
                  f"median of matched phase P95 deltas {median(deltas):+.3f} ms to baseline",
                  file=sys.stderr)


if __name__ == "__main__":
    main()
