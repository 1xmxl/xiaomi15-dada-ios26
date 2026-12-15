"""Summarize per-window Metal mesh timings from logs that may overlap."""

import argparse
from pathlib import Path
import re
from statistics import median


FIELD = re.compile(r'([a-z][a-z0-9_]*)=(\d+(?:\.\d+)?)')
LINE = re.compile(r'MESH_WINDOW ((?:[a-z][a-z0-9_]*=\d+(?:\.\d+)? ?)+)')
STAGES = ('encode', 'commit', 'wait', 'total', 'gpu')


def collect(paths):
    windows = {}
    for path in paths:
        text = path.read_bytes().decode('utf-8', errors='replace')
        for match in LINE.finditer(text):
            fields = {key: float(value) for key, value in FIELD.findall(match[1])}
            required = {'draws', 'window', 'frames', 'seconds', 'total_p95_us', 'wait_p95_us',
                        'commit_p95_us', 'encode_p95_us', 'gpu_p95_us'}
            if not required <= fields.keys():
                continue
            key = (int(fields['draws']), int(fields['window']))
            if key in windows and fields != windows[key]:
                raise ValueError(f'Conflicting readings for {key} in {path.name}')
            windows[key] = fields
    return windows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', nargs='+', type=Path)
    args = parser.parse_args()
    windows = collect(args.logs)
    if not windows:
        raise SystemExit('No complete timing windows found')
    print('draws\twindows\tframes\tseconds\t' + '\t'.join(f'{key}_window_median_p95_us' for key in STAGES))
    for draws in sorted({key[0] for key in windows}):
        rows = [value for key, value in windows.items() if key[0] == draws]
        print(draws, len(rows), int(sum(row['frames'] for row in rows)),
              f"{sum(row['seconds'] for row in rows):.3f}",
              *(f"{median(row[stage+'_p95_us'] for row in rows):.1f}" for stage in STAGES), sep='\t')


if __name__ == '__main__':
    main()
