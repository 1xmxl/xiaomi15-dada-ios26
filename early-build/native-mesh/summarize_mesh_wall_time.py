"""Account for measured 1440p mesh wall time in a paired Metal/Turnip boot."""

import argparse
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import re

from summarize_gpu_probes import MESH_WINDOW, load_paired_phases, mesh_measurements


WALL = re.compile(
    r'MESH_WALL draws=(64|256) window=(\d+) frames=(\d+) timestamps=([01]) checks=(\d+) '
    r'elapsed_ns=(\d+) render_ns=(\d+) query_ns=(\d+) readback_ns=(\d+) '
    r'verify_ns=(\d+) other_ns=(\d+) accounted=([01])\b'
)
MEMORY = re.compile(
    r'MESH_VK_READBACK_TYPE type=(\d+) flags=(0x[0-9a-f]+) cached_requested=([01]) '
    r'cached_available=([01]) cpu_staging=([01])\b'
)
RECORDING = re.compile(r'^MESH_VK_RECORDING mode=(rerecord|reuse)$', re.M)
PIXELS = re.compile(r'^MESH_VK_PIXELS draws=(64|256) hash=([0-9a-f]{16})$', re.M)


def memory_summary(phase, expect_cached):
    matches = MEMORY.findall(phase)
    if len(matches) != 1:
        raise ValueError('Vulkan readback memory selection was not recorded')
    _, flags, requested, available, staging = matches[0]
    properties = int(flags, 16)
    cached = bool(properties & 0x8)
    if int(requested) != expect_cached or properties & 0x6 != 0x6:
        raise ValueError('Vulkan readback memory did not match the requested mode')
    if ((cached and available == '0') or (requested == '1' and available == '1' and not cached) or
            int(staging) != (expect_cached and not cached)):
        raise ValueError('Vulkan reported an inconsistent cached memory selection')
    return flags, available, int(cached), staging


def wall_summary(api, phase, expect_timestamps, dimensions=(2560, 1440)):
    mesh_measurements(api, phase, dimensions)
    render_windows = {
        (int(draws), int(index)): (int(frames), int(Decimal(seconds) * 10**9))
        for draws, index, frames, seconds in MESH_WINDOW.findall(phase)
    }
    windows = {}
    totals = defaultdict(list)
    for fields in WALL.findall(phase):
        (draws, window, frames, timestamps, checks, elapsed, render, query,
         readback, verify, other, accounted) = map(int, fields)
        key = draws, window
        expected_frames, rounded_elapsed = render_windows.get(key, (0, 0))
        if key in windows or not 1 <= frames <= 120 or frames != expected_frames or checks != 1:
            raise ValueError(f'{api} {key}: duplicate window, invalid pixel check count or frame count')
        if not accounted or elapsed != render + query + readback + verify + other or not render or not readback or not verify:
            raise ValueError(f'{api} {key}: invalid wall-clock accounting')
        if abs(elapsed - rounded_elapsed) > 500_001 or timestamps != expect_timestamps or (query and not timestamps):
            raise ValueError(f'{api} {key}: elapsed time or timestamp mode differs from the run')
        windows[key] = fields
        totals[draws].append((frames, elapsed, render, query, readback, verify, other))
    if windows.keys() != render_windows.keys():
        raise ValueError(f'{api}: missing per-window wall time')
    for draws, rows in sorted(totals.items()):
        frames, elapsed, render, query, readback, verify, other = (sum(col) for col in zip(*rows))
        if expect_timestamps and not query:
            raise ValueError(f'{api} {draws} draws: no measurable timestamp query')
        yield (
            draws, expect_timestamps, len(rows), frames, frames * 10**9 / elapsed,
            *[duration / (1000 * frames) for duration in (elapsed, render, query, readback, verify, other)],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, nargs=2, help='Metal and Vulkan end checkpoints in execution order')
    parser.add_argument('--vulkan-timestamps', required=True, choices=('on', 'off'))
    parser.add_argument('--vulkan-readback', choices=('ordinary', 'prefer-cached'), default='ordinary')
    parser.add_argument('--vulkan-recording', choices=('rerecord', 'reuse'),
                        help='Require evidence that the requested command recording mode ran')
    parser.add_argument('--legacy-metal', action='store_true',
                        help='Validate the standard Metal scene without demanding wall accounting')
    args = parser.parse_args()
    print('run\tfirst_api\tapi\tdraws\ttimestamps\twindows\tframes\twall_fps\t'
          'wall_us_per_frame\trender_us_per_frame\tquery_us_per_frame\treadback_us_per_frame\t'
          'verify_us_per_frame\tother_us_per_frame\tmemory_flags\tcached_available\tcached_selected\tcpu_staging\t'
          'encode_submit_wait_fps_equivalent\trecording\tpixel_hash')
    try:
        for run_name, phases in load_paired_phases(args.logs, True):
            for api, phase in phases:
                if api == 'METAL' and args.legacy_metal:
                    mesh_measurements(api, phase)
                    continue
                expected = int(api == 'METAL' or args.vulkan_timestamps == 'on')
                memory = (memory_summary(phase, args.vulkan_readback == 'prefer-cached')
                          if api == 'VULKAN' else ('', '', '', ''))
                recording = args.vulkan_recording if api == 'VULKAN' else None
                pixel_hashes = {}
                if recording:
                    if RECORDING.findall(phase) != [recording]:
                        raise ValueError(f'Vulkan did not report the requested {recording} recording mode')
                    pixels = PIXELS.findall(phase)
                    pixel_hashes = {int(draws): digest for draws, digest in pixels}
                    if len(pixels) != 2 or pixel_hashes.keys() != {64, 256}:
                        raise ValueError('Vulkan did not report both frame pixel hashes')
                for draws, timestamps, count, frames, *values in wall_summary(api, phase, expected):
                    print(run_name, phases[0][0], api, draws, timestamps, count, frames,
                          *(f'{value:.3f}' for value in values), *memory, f'{1e6 / values[2]:.3f}',
                          recording or '', pixel_hashes.get(draws, ''), sep='\t')
    except ValueError as failure:
        parser.exit(2, f'{failure}\n')


if __name__ == '__main__':
    main()
