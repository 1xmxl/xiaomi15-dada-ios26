"""Compare complete 1440p runs without counting GPU time twice."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
import re
from statistics import median
import sys

from summarize_foreground import THERMAL
from summarize_gpu_probes import load_paired_phases, mesh_measurements
from summarize_mesh_wall_time import WALL, memory_summary, wall_summary


DETAIL = re.compile(
    r'MESH_FRAME_DETAIL draws=(64|256) window=(\d+) frames=(\d+) encode_ns=(\d+) '
    r'commit_ns=(\d+) wait_ns=(\d+) gpu_samples=(\d+) gpu_ns=(\d+) gpu_host_ns=(\d+) '
    r'cpu_samples=(\d+) sampled_encode_ns=(\d+) thread_cpu_ns=(\d+)\b'
)
PIXELS = re.compile(
    r'MESH_FRAME_PIXELS draws=(64|256) width=(\d+) height=(\d+) black=(\d+) '
    r'dark=(\d+) bright=(\d+) other=(\d+) hash=([a-f\d]{16})\b'
)
P95 = {
    name: re.compile(rf'\b{name}_n=(\d+) {name}_p50_us=([\d.]+) {name}_p95_us=([\d.]+)\b')
    for name in ('encode', 'commit', 'wait', 'gpu')
}
HEADER = re.compile(r'MESH_WINDOW draws=(64|256) window=(\d+) frames=(\d+) seconds=[\d.]+([^\r\n]*)')
ANDROID_RUN = re.compile(r'^ANDROID_MESH_BEGIN (\d+) [^\r\n]+\r?\n([\s\S]*?)^ANDROID_MESH_END \1 ', re.M)
ADRENO = re.compile(r'MESH_VK_DEVICE name=.*Adreno.* vendor=0x5143 driver=0x[\da-f]+ api=\d+\.\d+ timestamp_bits=(\d+)')
ANDROID_BATTERY = re.compile(r'^\s*temperature:\s*(-?\d+)\s*$', re.M)
ANDROID_GPU_CLOCK = re.compile(r'^frequency (/sys/class/kgsl/kgsl-3d0/\S+) (\d+)\s*$', re.M)
ANDROID_CLOCK_WINDOW = re.compile(r'^ANDROID_CLOCK time_s=([\d.]+)\n(.*?)(?=^ANDROID_CLOCK|\Z)', re.M | re.S)
ANDROID_RENDER_UPTIME = re.compile(r'^ANDROID_RENDER_UPTIME_(BEGIN|END) ([\d.]+)$', re.M)


def text(path):
    return path.read_bytes().decode('utf-8', errors='replace').replace('\r\n', '\n').replace('\x00', '\n')


def write_deltas(path, rows, images):
    columns = ('encode', 'commit', 'complete_wait', 'gpu', 'non_gpu_submit_to_done', 'readback', 'wall')
    indices = (9, 10, 11, 13, 14, 19, 7)
    pairs = (('android-vulkan', 'ios-vulkan'), ('ios-vulkan', 'ios-metal'))
    with path.open('w', encoding='ascii', newline='') as output:
        writer = csv.writer(output, delimiter='\t', lineterminator='\n')
        writer.writerow(('draws', 'baseline', 'candidate', 'pixel_match', *(field + '_delta_us' for field in columns)))
        for draws in (64, 256):
            for base, candidate in pairs:
                group = [[row for row in rows if row[0] == label and row[3] == draws]
                         for label in (base, candidate)]
                exact = len(images[draws]) == 1
                deltas = []
                for column, index in zip(columns, indices):
                    usable = exact and all(row[index] != '' for sample in group for row in sample)
                    if column in ('gpu', 'non_gpu_submit_to_done'):
                        usable = usable and all(row[12] == row[5] and row[14] >= 0
                                               for sample in group for row in sample)
                    if not usable:
                        deltas.append('')
                    elif base == 'ios-vulkan':
                        deltas.append(f'{median(b[index] - a[index] for a, b in zip(*group)):.3f}')
                    else:
                        deltas.append(f'{median(row[index] for row in group[1]) - median(row[index] for row in group[0]):.3f}')
                writer.writerow((draws, base, candidate, 'exact' if exact else 'different_raster', *deltas))


def unique_rows(pattern, phase, label):
    rows = {}
    for fields in pattern.findall(phase):
        key = tuple(map(int, fields[:2]))
        if key in rows:
            raise ValueError(f'Duplicate {label} for {key}')
        rows[key] = fields[2:]
    return rows


def phase_rows(api, phase, dimensions=(2560, 1440)):
    wall_summary_rows = {row[0]: row for row in wall_summary(api, phase, True, dimensions)}
    wall_rows = unique_rows(WALL, phase, 'wall window')
    detail = unique_rows(DETAIL, phase, 'frame detail')
    p95_rows = unique_rows(HEADER, phase, 'percentiles')
    if wall_rows.keys() != detail.keys() or wall_rows.keys() != p95_rows.keys():
        raise ValueError(f'{api}: missing or extra timing windows')
    images = {}
    for draws, w, h, black, dark, bright, other, digest in PIXELS.findall(phase):
        draw_key = int(draws)
        counts = tuple(map(int, (black, dark, bright, other)))
        if (draw_key in images or (int(w), int(h)) != dimensions
                or sum(counts) != dimensions[0] * dimensions[1] or counts[3] or min(counts[:3]) <= 0):
            raise ValueError(f'{api}: invalid first frame pixels for {draws} draws')
        images[draw_key] = digest, *counts[:3]
    if images.keys() != {64, 256}:
        raise ValueError(f'{api}: missing image fingerprints')
    driver = ('', '', '', '') if api == 'METAL' else memory_summary(phase, False)
    by_draws = defaultdict(list)
    for key, fields in detail.items():
        (frames, encode, commit, wait, gpu_count, gpu, gpu_host,
         cpu_count, sampled_encode, cpu) = map(int, fields)
        wall_frames, _, _, _, render, *_ = map(int, wall_rows[key])
        _, stats = p95_rows[key]
        stage_samples = {}
        for name, pattern in P95.items():
            match = pattern.search(stats)
            if match:
                measured, center, tail = match.groups()
                if int(measured) != (gpu_count if name == 'gpu' else frames) or not 0 <= float(center) <= float(tail):
                    raise ValueError(f'{api} {key}: inconsistent {name} samples')
                stage_samples[name] = float(tail)
        if (frames != wall_frames or encode + commit + wait != render
                or not 0 <= gpu_count <= frames or not 0 <= gpu_host <= commit + wait
                or bool(gpu_count) != bool(gpu) or bool(gpu_count) != bool(gpu_host)
                or not 0 <= cpu_count <= (frames + 15) // 16 + 1
                or not 0 <= sampled_encode <= encode or cpu > sampled_encode + cpu_count * 10_000
                or (not cpu_count and (sampled_encode or cpu))
                or set(stage_samples) != ({'encode', 'commit', 'wait', 'gpu'} if gpu_count else {'encode', 'commit', 'wait'})):
            raise ValueError(f'{api} {key}: inconsistent frame timing')
        by_draws[key[0]].append((tuple(map(int, fields)), stage_samples))
    for draws, rows in sorted(by_draws.items()):
        (frames, en, co, wait, gpu_count, gpu, gpu_host,
         cpu_count, sampled_encode, cpu) = map(sum, zip(*(r[0] for r in rows)))
        _, _, windows, wall_frames, fps, whole, render, query, readback, verify, other = wall_summary_rows[draws]
        assert frames == wall_frames
        tails = tuple(median([r[1][name] for r in rows if name in r[1]])
                      if any(name in r[1] for r in rows) else '' for name in P95)
        yield (draws, windows, frames, fps, whole, render, en / frames / 1000, co / frames / 1000,
               wait / frames / 1000, gpu_count, gpu / gpu_count / 1000 if gpu_count else '',
               (gpu_host - gpu) / gpu_count / 1000 if gpu_count else '', cpu_count,
               cpu / cpu_count / 1000 if cpu_count else '',
               (sampled_encode - cpu) / cpu_count / 1000 if cpu_count else '',
               query, readback, verify, other, *tails, *driver, *images[draws])


def android_rows(path, heat):
    log = text(path)
    runs = ANDROID_RUN.findall(log)
    if [int(index) for index, _ in runs] != [1, 2] or not re.search(r'^ANDROID_BUILD .+', log, re.M):
        raise ValueError('Android log must identify one build and contain both complete run markers')
    for index, body in runs:
        device = ADRENO.findall(body)
        if len(device) != 1 or int(device[0]) == 0:
            raise ValueError(f'Android run {index} did not identify a timed Adreno workload')
        battery = [int(value) / 10 for value in ANDROID_BATTERY.findall(body)]
        sample_group = body.partition('ANDROID_CONCURRENT_CLOCKS_BEGIN\n')[2].partition(
            'ANDROID_CONCURRENT_CLOCKS_END')[0]
        clocks = defaultdict(list)
        marker = ANDROID_RENDER_UPTIME.findall(body)
        if [name for name, _ in marker] == ['BEGIN', 'END']:
            begin, end = (float(value) for _, value in marker)
            for stamp, sample in ANDROID_CLOCK_WINDOW.findall(sample_group):
                if begin <= float(stamp) <= end:
                    for node, frequency in ANDROID_GPU_CLOCK.findall(sample):
                        if int(frequency):
                            clocks[node].append(int(frequency))
        selected = next((values for node, values in sorted(clocks.items()) if node.endswith('/cur_freq')),
                        next(iter(clocks.values()), []))
        heat.append(('android-vulkan', index, battery[0] if battery else '', battery[-1] if len(battery) > 1 else '',
                     len(selected), min(selected, default=''), max(selected, default=''), '', ''))
        yield from (('android-vulkan', index, 'VULKAN', *row) for row in phase_rows('VULKAN', body))


def ios_rows(forward, reverse, heat):
    for label, pair in (('metal-first', forward), ('vulkan-first', reverse)):
        for boot, phases in load_paired_phases(pair, True):
            expected = 'METAL' if label == 'metal-first' else 'VULKAN'
            if phases[0][0] != expected:
                raise ValueError(f'Wrong phase order for {boot}')
            for api, body in phases:
                if api == 'VULKAN' and not ADRENO.search(body):
                    raise ValueError(f'{boot}: direct Vulkan did not use Adreno')
                samples = [(int(gpu), int(cap), float(hot)) for _, _, gpu, cap, hot, _ in THERMAL.findall(body)]
                heat.append(('ios-' + api.lower(), boot, '', '', len(samples),
                             min((row[0] * 1_000_000 for row in samples), default=''),
                             max((row[0] * 1_000_000 for row in samples), default=''),
                             min((row[1] for row in samples), default=''),
                             max((row[2] for row in samples), default='')))
                yield from (('ios-' + api.lower(), boot, expected, *row) for row in phase_rows(api, body))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--android', type=Path)
    cli.add_argument('--metal-first', nargs=2, type=Path, metavar=('METAL_CHECKPOINT', 'VULKAN_CHECKPOINT'))
    cli.add_argument('--vulkan-first', nargs=2, type=Path, metavar=('VULKAN_CHECKPOINT', 'METAL_CHECKPOINT'))
    cli.add_argument('--thermal-out', type=Path, help='Save available telemetry without imputing missing clocks')
    cli.add_argument('--delta-out', type=Path, help='Save deltas only for matching frames and available timings')
    args = cli.parse_args()
    if not all((args.android, args.metal_first, args.vulkan_first)):
        cli.error('Provide the Android log and both complete iOS orders')
    try:
        temperatures = []
        rows = list(android_rows(args.android, temperatures)) + list(ios_rows(args.metal_first, args.vulkan_first, temperatures))
        images = defaultdict(set)
        for row in rows:
            images[row[3]].add(row[-4:])
        out = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
        out.writerow(('route', 'run', 'first_api', 'draws', 'windows', 'frames', 'wall_fps', 'wall_us',
                      'render_path_us', 'encode_us', 'commit_us', 'complete_wait_us', 'gpu_samples', 'gpu_us',
                      'submit_to_done_excluding_gpu_us', 'cpu_samples', 'encode_thread_cpu_us', 'sampled_encode_minus_cpu_us',
                      'timestamp_query_us', 'readback_us', 'pixel_verify_us', 'unattributed_host_us',
                      'encode_window_p95_median_us', 'commit_window_p95_median_us', 'wait_window_p95_median_us',
                      'gpu_window_p95_median_us', 'vulkan_readback_flags', 'cached_memory_available', 'cached_readback_selected',
                      'vulkan_cpu_staging', 'pixel_hash', 'black', 'dark', 'bright', 'pixel_match', 'timing_status'))
        for row in rows:
            state = 'exact' if len(images[row[3]]) == 1 else 'different_raster'
            # A negative remainder or partial sample coverage cannot identify queue or callback time.
            status = 'timed' if row[12] == row[5] and row[14] >= 0 else 'gpu_scope_or_coverage'
            out.writerow((*(f'{value:.3f}' if isinstance(value, float) else value for value in row), state, status))
        if args.thermal_out:
            with args.thermal_out.open('w', encoding='ascii', newline='') as output:
                heat = csv.writer(output, delimiter='\t', lineterminator='\n')
                heat.writerow(('route', 'run', 'battery_start_c', 'battery_end_c', 'gpu_clock_samples',
                               'min_observed_gpu_hz', 'max_observed_gpu_hz', 'min_ios_gpu_cap_mhz', 'max_ios_soc_c'))
                heat.writerows(temperatures)
        if args.delta_out:
            write_deltas(args.delta_out, rows, images)
        if any(len(variants) > 1 for variants in images.values()):
            print('Pixel fingerprints differ. The report preserves provisional measurements, '
                  'but they cannot isolate a matched rendering cost.', file=sys.stderr)
            return 3
        return 0
    except (OSError, ValueError) as failure:
        cli.exit(2, f'{failure}\n')


if __name__ == '__main__':
    raise SystemExit(main())
