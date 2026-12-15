"""Compare the profiled phases of the two Turnip timing runs."""

import argparse
import csv
from itertools import product
from pathlib import Path
import sys


ORDERS = ('metal-first', 'vulkan-first')


def read_profiled(path, fields, expected):
    with path.open(encoding='utf-8-sig', newline='') as file:
        rows = [row for row in csv.DictReader(file, delimiter='\t') if row['mode'] == 'profiled']
    keyed = {tuple(row[name] for name in fields): row for row in rows}
    if len(rows) != len(expected) or keyed.keys() != expected:
        raise ValueError(f'Missing or duplicate profiled phases in {path}')
    return keyed


def gmem_share(row):
    counts = [int(row[name]) for name in ('gmem', 'auto_sysmem', 'other_sysmem')]
    if min(counts) < 0 or sum(counts) == 0:
        raise ValueError('Invalid GMEM and SYSMEM frame counts')
    return f'{100 * counts[0] / sum(counts):.2f}'


def compare(control, candidate):
    grid = set(product(ORDERS, ('720P', '1440P'), ('64', '256')))
    sponza = set(product(ORDERS, ('1', '2', '3')))
    variants = (
        ('mesh', '-gpu-split.tsv', ('order', 'resolution', 'draws'), grid,
         ('pixel_hash', 'gpu_mhz', 'gpu_cap_mhz'), 'max_soc_c',
         ('render_wall_us', 'gpu_through_pass_us', 'max_window_gpu_p95_us')),
        ('sponza', '-sponza-comparison.tsv', ('order', 'phase'), sponza,
         ('pixel_hash', 'width', 'height', 'distinct', 'changed', 'phase_gpu_mhz', 'phase_gpu_cap_mhz'),
         'phase_max_soc_c', ('wall_p50_us', 'wall_p99_us', 'gpu_p50_us')),
    )
    for scene, suffix, fields, expected, match, thermal, metrics in variants:
        before, after = (read_profiled(Path(f'{prefix}{suffix}'), fields, expected)
                         for prefix in (control, candidate))
        for key, base in before.items():
            trial = after[key]
            if any(not base[name] or base[name] != trial[name] for name in match):
                raise ValueError(f'{scene} {key}: output, workload, or GPU clocks differ')
            mode = '/'.join(key[1:])
            if scene == 'mesh':
                routes = (gmem_share(base), gmem_share(trial))
            else:
                routes = ('', '')
            for name in metrics:
                original, updated = float(base[name]), float(trial[name])
                if not (0 < original < float('inf') and 0 < updated < float('inf')):
                    raise ValueError(f'{scene} {key}: invalid {name}')
                yield (scene, key[0], mode, name, f'{original:.3f}', f'{updated:.3f}',
                       f'{(updated / original - 1) * 100:.2f}', *routes, base[thermal], trial[thermal],
                       base['pixel_hash'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('control', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    try:
        rows = list(compare(args.control, args.candidate))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f'{error}\n')
    writer = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    writer.writerow(('scene', 'order', 'phase', 'metric', 'control_us', 'candidate_us', 'change_pct',
                     'control_gmem_pct', 'candidate_gmem_pct', 'control_max_soc_c', 'candidate_max_soc_c',
                     'pixel_hash'))
    writer.writerows(rows)


if __name__ == '__main__':
    main()
