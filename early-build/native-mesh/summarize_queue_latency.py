"""Summarize sampled GPU enqueue, execution, and fence observation durations."""

import argparse
from collections import defaultdict
import csv
from math import ceil
from pathlib import Path
import re
from statistics import median
import sys


SAMPLE = re.compile(
    r"dgpu: lat ring=(\d+) pid=(\d+) ticket=(\d+) source=(fence|collect) "
    r"queue_us=(\d+) gpu_span_us=(\d+) observe_us=(\d+) elapsed_ns=(\d+)"
)
WINDOW = re.compile(r"MESH_WINDOW draws=(64|256) window=(\d+) frames=\d+ seconds=[\d.]+")
REJECTED = re.compile(r"dgpu: lat rejected ring=\d+ ticket=(\d+) ")


def phase_ranges(log):
    windows = defaultdict(dict)
    for mark in WINDOW.finditer(log):
        windows[int(mark[1])].setdefault(int(mark[2]), mark.start())
    return [
        (draws, min(positions.values()), max(positions.values()))
        for draws, positions in windows.items()
    ]


def collect(log):
    ranges = phase_ranges(log)
    groups = defaultdict(list)
    seen = set()
    for sample in SAMPLE.finditer(log):
        ring, pid, ticket = map(int, sample.group(1, 2, 3))
        if ticket in seen:
            continue
        queue, gpu, observed, elapsed_ns = map(int, sample.group(5, 6, 7, 8))
        elapsed = elapsed_ns / 1000
        # The kernel accepts 50 us of clock disagreement. Allow integer conversion.
        if abs(elapsed - queue - gpu - observed) > 53:
            continue
        seen.add(ticket)
        draws = next((draws for draws, first, last in ranges if first <= sample.start() <= last), 0)
        groups[(draws, ring, pid, sample[4])].append((queue, gpu, observed, elapsed))
    return groups, len(seen), len(set(REJECTED.findall(log)))


def percentiles(values):
    ordered = sorted(values)
    return f"{median(ordered):.1f}", f"{ordered[ceil(0.95 * len(ordered)) - 1]:.1f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    stages = ("queue", "gpu_span", "observe", "total")
    writer.writerow((
        "log", "draws", "ring", "pid", "source", "samples",
        *(f"{stage}_{percentile}_us" for stage in stages for percentile in ("p50", "p95")),
        "slow_samples", "slow_queue_median_us", "slow_gpu_span_median_us", "slow_observe_median_us",
    ))
    for path in args.logs:
        log = path.read_bytes().decode("utf-8", errors="replace")
        groups, count, rejected = collect(log)
        if not count:
            raise SystemExit(f"{path.name}: no complete latency records")
        print(f"{path.name}: {count} unique samples, {rejected} rejected", file=sys.stderr)
        for group, rows in sorted(groups.items()):
            slow = [row for row in rows if row[3] >= 1000]
            slow_medians = [f"{median(values):.1f}" for values in list(zip(*slow))[:3]] if slow else [""] * 3
            writer.writerow((
                path.name, *group, len(rows),
                *(value for column in zip(*rows) for value in percentiles(column)),
                len(slow), *slow_medians,
            ))


if __name__ == "__main__":
    main()
