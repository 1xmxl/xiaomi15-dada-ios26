"""Report directly observed display metrics alongside the combined copy path."""

import argparse
import csv
from pathlib import Path
import re
from statistics import median
import sys

from summarize_foreground import END, PHASE


COPY = re.compile(
    rb'MiniIOMobileFramebuffer: (\d+) frames shown from the display\x27s buffers, '
    rb'(\d+) us a copy \(surface \d+, (\d+) bytes a row\)'
)
LATCH = re.compile(
    rb'ddpu: latch: flip=(\d+) observed_us=(\d+) age_us=(\d+) frame=(\d+) line=(\d+)'
)
STEPS = re.compile(
    rb'MiniIOMobileFramebuffer: scanout steps at_us=(\d+) buffer_us=(\d+) '
    rb'copy_us=(\d+) flip_us=(\d+) workers=(\d+) batch=([01])\b'
)


def matches(blobs, pattern):
    return {tuple(map(int, fields)) for blob in blobs for fields in pattern.findall(blob)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prefix', type=Path)
    args = parser.parse_args()
    prefix = args.prefix
    paths = [*sorted(prefix.parent.glob(f'{prefix.name}-checkpoint-*.log')), Path(f'{prefix}-final.log')]
    logs = [path.read_bytes() for path in paths if path.is_file()]
    if not logs:
        parser.error(f'No loader snapshots for {prefix}')
    with Path(f'{prefix}-foreground.tsv').open(encoding='utf-8-sig', newline='') as table:
        phases = list(csv.DictReader(table, delimiter='\t'))
    if [p['phase'] for p in phases] != ['1', '2', '3', '4']:
        parser.error('Expected a complete foreground run')
    copies = sorted(matches(logs, COPY))
    if not copies or len({frames for frames, *_ in copies}) != len(copies):
        parser.error('No unambiguous cumulative DPU copy records')
    latest_count, latest_average, latest_stride = copies[-1]
    latch = matches(logs, LATCH)
    if len({row[0] for row in latch}) != len(latch):
        parser.error('Conflicting latch samples')
    steps = matches(logs, STEPS)
    if len({row[0] for row in steps}) != len(steps):
        parser.error('Conflicting detailed steps')
    decoded = [blob.decode('utf-8', errors='replace') for blob in logs]
    anchors = sorted({(int(number), int(stamp))
                      for log in decoded for number, _, stamp in PHASE.findall(log)})
    ends = {int(stamp) for log in decoded for stamp in END.findall(log)}
    if [number for number, _ in anchors] != [1, 2, 3, 4] or len(ends) != 1:
        parser.error('Missing foreground anchors for the active display intervals')
    start = anchors[0][1]
    end = ends.pop()
    if any(left[1] >= right[1] for left, right in zip(anchors, anchors[1:])) or end <= anchors[-1][1]:
        parser.error('Invalid foreground timeline')

    writer = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    writer.writerow(('level', 'sample', 'frames_or_samples', 'driver_path_p95_ms',
                     'app_fps', 'frame_gap_p95_ms', 'combined_buffer_copy_avg_us', 'bytes_per_row',
                     'observed_latch_age_median_us', 'observed_latch_age_max_us', 'buffer_wait_median_us',
                     'maintain_copy_join_median_us', 'flip_call_median_us'))
    for phase in phases:
        actual = int(phase['app_completed'])
        seconds = float(phase['seconds'])
        writer.writerow(('foreground', phase['phase'], actual, phase['scanout_path_p95_ms'],
                         f'{actual / seconds:.3f}', phase['p95_ms'], '', '', '', '', '', '', ''))
    writer.writerow(('boot', 'cumulative_copy', latest_count, '', '', '', latest_average, latest_stride,
                     '', '', '', '', ''))
    active_ages = [age for _, observed, age, _, _ in latch if start <= observed - age <= observed < end]
    if active_ages:
        writer.writerow(('foreground', 'observed_flip_age', len(active_ages), '', '', '', '', '', median(active_ages),
                         max(active_ages), '', '', ''))
    if steps:
        settings = {(row[4], row[5]) for row in steps}
        for workers, batch in sorted(settings):
            group = [row for row in steps if row[4:] == (workers, batch)]
            writer.writerow(('boot', f'detailed_workers{workers}_batch{batch}', len(group),
                             '', '', '', '', '', '', '', *(median(row[i] for row in group) for i in (1, 2, 3))))


if __name__ == '__main__':
    main()
