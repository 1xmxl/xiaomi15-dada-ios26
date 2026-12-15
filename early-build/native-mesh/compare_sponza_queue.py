"""Verify two equal Sponza workloads and compare bounded queue throughput."""

import argparse
import csv
from pathlib import Path
import re
import sys


QUEUE = re.compile(
    r"\bSPONZA_QUEUE depth=(\d+) width=(\d+) height=(\d+) frames=(\d+) total_ns=(\d+)\b"
)


def read(prefix, depth):
    report = Path(f"{prefix}-sponza.tsv")
    checkpoint = Path(f"{prefix}-checkpoint-sponza_end.log")
    with report.open(encoding="utf-8-sig", newline="") as table:
        phases = list(csv.DictReader(table, delimiter="\t"))
    log = checkpoint.read_bytes().decode("utf-8", errors="replace").replace("\0", "\n")
    lines = [tuple(map(int, row)) for row in QUEUE.findall(log)]
    if len(phases) != 3 or len(lines) != len(phases):
        raise ValueError(f"Expected three complete Sponza queue windows in {prefix}")
    for window, (mode, width, height, frames, elapsed) in zip(phases, lines):
        if (mode, width, height, frames) != (depth, *(int(window[k]) for k in ("width", "height", "frames"))):
            raise ValueError(f"Queue data and image verification disagree in {prefix}")
        if elapsed <= 0:
            raise ValueError(f"Missing elapsed time in {prefix}")
        yield window, frames * 1e9 / elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sync", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--candidate-depth", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    one = list(read(args.sync, 1))
    two = list(read(args.candidate, args.candidate_depth))
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("phase", "width", "height", "pixel_hash", "candidate_depth", "fps_base", "fps_candidate",
                     "delta_pct", "wall_p95_us_base", "wall_p95_us_candidate", "gpu_p95_us_base",
                     "gpu_p95_us_candidate", "encode_p95_us_base", "encode_p95_us_candidate",
                     "cpu_p95_us_base", "cpu_p95_us_candidate"))
    for (base, base_fps), (candidate, candidate_fps) in zip(one, two):
        keys = ("phase", "width", "height", "frames", "draws", "triangles", "pixel_hash", "distinct", "changed")
        if any(base[k] != candidate[k] for k in keys):
            raise SystemExit("Queue depth changed the Sponza workload or output")
        writer.writerow((base["phase"],base["width"],base["height"],base["pixel_hash"],args.candidate_depth,
                         f"{base_fps:.3f}",f"{candidate_fps:.3f}",f"{(candidate_fps / base_fps - 1) * 100:.2f}",
                         base["wall_p95_us"],candidate["wall_p95_us"],
                         base["gpu_p95_us"],candidate["gpu_p95_us"],base["encode_p95_us"],candidate["encode_p95_us"],
                         base["cpu_p95_us"],candidate["cpu_p95_us"]))


if __name__ == "__main__":
    main()
