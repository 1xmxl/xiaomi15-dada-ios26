"""Compare matching Metal targets and vertex bindings with shared baselines."""

import argparse
import csv
from pathlib import Path
import re
import sys

from summarize_mesh_trilayer import THERMAL, phase_rows, text


PHASE = re.compile(r'argv\[1\] = METAL_TARGET_([1-5])_BEGIN\b(.*?)argv\[1\] = METAL_TARGET_\1_END\b', re.S)
META = re.compile(r'MESH_TARGET mode=(shared|private) bind=(rebind|offset) readback=blit bytes=(\d+) depth=(store|discard)\b')
ORDERS = {
    'private-first': ('shared', 'private', 'discard-depth', 'offset', 'shared'),
    'offset-first': ('shared', 'offset', 'discard-depth', 'private', 'shared'),
}


def workload(path, expected, phase):
    records = [body for number, body in PHASE.findall(text(path)) if number == str(phase)]
    if len(records) != 1:
        raise ValueError(f'{path.name}: expected one complete phase {phase}')
    body = records[0]
    actual = META.findall(body)
    storage, bind, depth = {
        'shared': ('shared', 'rebind', 'store'),
        'private': ('private', 'rebind', 'store'),
        'offset': ('shared', 'offset', 'store'),
        'discard-depth': ('shared', 'rebind', 'discard'),
    }[expected]
    if actual != [(storage, bind, str(2560 * 1440 * 4), depth)] or 'MESH_TARGET_FAIL' in body:
        raise ValueError(f'{path.name}: invalid or missing {expected} target and binding')
    timed = list(phase_rows('METAL', body))
    thermal = [(int(gpu), int(cap), float(soc)) for _, _, gpu, cap, soc, _ in THERMAL.findall(body)]
    if not thermal:
        raise ValueError(f'{path.name}: missing thermal samples')
    return timed, (len(thermal), min(t[0] for t in thermal), min(t[1] for t in thermal), max(t[2] for t in thermal))


def compare_boot(order, prefix):
    rows = []
    for phase, variant in enumerate(ORDERS[order], 1):
        path = Path(f'{prefix}-checkpoint-metal_target_{phase}_end.log')
        timings, thermal = workload(path, variant, phase)
        rows.extend((phase, variant, data, thermal) for data in timings)
    for draw in (64, 256):
        subset = [entry for entry in rows if entry[2][0] == draw]
        hashes = {entry[2][-4:] for entry in subset}
        if len(hashes) != 1:
            raise ValueError(f'{prefix.name}: mismatched pixels for {draw} draws')
        control = [entry[2] for entry in subset if entry[1] == 'shared']
        render = sum(row[5] for row in control) / 2
        cpu = sum(row[6] for row in control) / 2
        full_gpu = all(entry[2][2] == entry[2][9] and entry[2][11] >= 0 for entry in subset)
        gpu = sum(row[10] for row in control) / 2 if full_gpu else None
        for phase, name, row, thermal in subset:
            count, clock, cap, hottest = thermal
            yield (
                order, phase, name, draw, row[2], row[9], row[5], row[6], row[10], row[13], row[16],
                render, cpu, gpu, row[5] - render, row[6] - cpu,
                None if gpu is None else row[10] - gpu,
                abs(control[0][5] - control[1][5]), row[-4], count, clock, cap, hottest,
            )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--private-first', type=Path, required=True)
    cli.add_argument('--offset-first', type=Path, required=True)
    args = cli.parse_args()
    try:
        rows = list(compare_boot('private-first', args.private_first))
        rows += list(compare_boot('offset-first', args.offset_first))
    except (OSError, ValueError) as error:
        cli.exit(2, f'{error}\n')
    if any(len({row[18] for row in rows if row[3] == draw}) != 1 for draw in (64, 256)):
        cli.exit(3, 'Pixel fingerprints differ across orders\n')
    writer = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    writer.writerow(('order', 'phase', 'variant', 'draws', 'frames', 'gpu_samples', 'render_us',
        'encode_us', 'gpu_us', 'encode_thread_cpu_us', 'blit_readback_us', 'shared_render_us',
        'shared_encode_us', 'shared_gpu_us', 'render_delta_us', 'encode_delta_us', 'gpu_delta_us',
        'shared_render_drift_us', 'pixel_hash', 'thermal_samples', 'gpu_clock_min_mhz', 'gpu_cap_min_mhz', 'max_soc_c'))
    writer.writerows(tuple(f'{value:.3f}' if isinstance(value, float) else value for value in row) for row in rows)


if __name__ == '__main__':
    main()
