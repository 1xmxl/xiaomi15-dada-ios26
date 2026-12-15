"""Compare foreground render phases with display-driver completions and optional pixels."""

import argparse
from collections import Counter
from hashlib import sha256
import math
from pathlib import Path
import re
from statistics import median
import struct
import zlib


FRAME = re.compile(r'tl: v \d+ ready \d+ shown (\d+) done (\d+)')
NUMBERED_FRAME = re.compile(r'tl: v (\d+) ready \d+ shown (\d+) done (\d+)')
PHASE = re.compile(r'MESH_STRESS_PHASE phase=(\d+) mode=(sync|async) at_us=(\d+)')
END = re.compile(r'MESH_STRESS_END at_us=(\d+)')
THERMAL = re.compile(
    r"dcpu: governor: cpu (\d+) kHz .*?prime (\d+) kHz .*? GPU (\d+) MHz "
    r"\(cap (\d+) MHz.*?hottest (-?\d+\.\d+) C \(sensor \d+\), the GPU's (-?\d+) C"
)
THERMAL_TIME = re.compile(r' at_us=(\d+)\b')
GPU = re.compile(r'MESH_STRESS_GPU phase=(\d+) mode=(sync|async) completed=(\d+) '
                 r'gpu_p95_ms=(\d+\.\d+) gpu_samples=(\d+)')
CPU = re.compile(r'MESH_STRESS_CPU phase=(\d+) drawable_p95_ms=(\d+\.\d+) '
                 r'encode_p95_ms=(\d+\.\d+) samples=(\d+)')
THREAD_CPU = re.compile(r'MESH_THREAD_CPU phase=(\d+) samples=(\d+) errors=(\d+) wall_p95_ms=(\d+\.\d+) '
                        r'cpu_p95_ms=(\d+\.\d+) off_cpu_p95_ms=(\d+\.\d+)\b')
DRAWABLE_CPU = re.compile(r'MESH_DRAWABLE_CPU phase=(\d+) samples=(\d+) wall_p95_ms=(\d+\.\d+) '
                          r'cpu_p95_ms=(\d+\.\d+) off_cpu_p95_ms=(\d+\.\d+)\b')
SCANOUT_STEPS = re.compile(r'MiniIOMobileFramebuffer: scanout steps at_us=(\d+) buffer_us=(\d+) '
                           r'copy_us=(\d+) flip_us=(\d+) workers=(\d+) batch=([01])\b')
WORK_INTERVALS = re.compile(r'work interval: at_us=(\d+) render=(\d+)/(\d+) client=(\d+)/(\d+) '
                            r'hid=(\d+)/(\d+) compositor=(\d+)/(\d+)\b')


BACKING = re.compile(r'RedwoodGPU: backing release from_us=(\d+) to_us=(\d+) sync=(\d+) deferred=(\d+) '
                     r'locked_total_us=(\d+) locked_max_us=(\d+) byte_evictions=(\d+) slot_evictions=(\d+) cap_mib=(\d+)')


def summarize_backing(rows, start, end):
    selected = [row for row in rows if start <= row[0] < row[1] <= end]
    if not selected:
        return ('0', '', '', '', '', '', '', '')
    caps = {row[8] for row in selected}
    if len(caps) != 1:
        raise ValueError('Different compositor cache caps in one run')
    return tuple(map(str, (len(selected), *(sum(row[i] for row in selected) for i in (2, 3, 4)),
                           max(row[5] for row in selected), *(sum(row[i] for row in selected) for i in (6, 7)),
                           caps.pop())))


def read_recording(path):
    data = path.read_bytes()
    magic, width, height, count, oldest, began = struct.unpack_from('<8sIIIIQ', data)
    stride = 8 + width * height * 3
    if (magic != b'RWREC003' or not 1 <= width <= 2048 or not 1 <= height <= 2048
            or count == 0 or not 0 <= oldest < count or len(data) != 32 + count * stride):
        raise ValueError('Invalid RWREC003 recording')
    frames = []
    for step in range(count):
        index = (oldest + step) % count
        start = 32 + index * stride
        nanos, = struct.unpack_from('<Q', data, start)
        timestamp = (began + (nanos & ((1 << 40) - 1))) // 1000
        if frames and timestamp <= frames[-1][0]:
            raise ValueError('Recording timestamps are out of order')
        frames.append((timestamp, memoryview(data)[start + 8:start + stride]))
    return width, height, frames


def write_png(path, width, height, pixels):
    rows = b''.join(b'\0' + pixels[row * width * 3:(row + 1) * width * 3].tobytes()
                    for row in range(height))

    def chunk(tag, data):
        crc = zlib.crc32(tag + data)
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', crc)

    path.write_bytes(b'\x89PNG\r\n\x1a\n' +
                     chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) +
                     chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def gap_stats(gaps):
    gaps = sorted(gaps)
    if not gaps:
        return ('', '', '', '')
    return (f'{median(gaps):.3f}', f'{gaps[math.ceil(len(gaps)*0.95) - 1]:.3f}',
            f'{gaps[-1]:.3f}', str(sum(gap > 18 for gap in gaps)))


def stats(times):
    return gap_stats((b - a) / 1000 for a, b in zip(times, times[1:]))

def summarize_scanout_steps(steps, start, end, expected_batch):
    window = [row for row in steps if start <= row[0] < end]
    selected = [row for row in window if row[4] == 2]
    if not selected or any(row[5] != expected_batch for row in window) or len({row[0] for row in window}) != len(window):
        raise ValueError('Missing or conflicting scanout steps for the requested two-worker mode')
    measurements = zip(*(row[1:4] for row in selected))
    return (str(len(selected)), str(len(window) - len(selected)),
            *(gap_stats(value / 1000 for value in times)[1] for times in measurements))

def work_interval_windows(logs):
    rows = sorted({tuple(map(int, row)) for row in WORK_INTERVALS.findall(logs)})
    if len({row[0] for row in rows}) != len(rows) or any(
        row[i] > row[i + 1] for row in rows for i in range(1, 9, 2)
    ):
        raise ValueError('Conflicting work interval timestamps or invalid deadline counts')
    return [(prior[0], current[0], current[1:]) for prior, current in zip(rows, rows[1:])
            if 0 < current[0] - prior[0] <= 3_000_000]


def governor_samples(logs):
    # The kernel log can interrupt the timestamp at the end of a governor line.
    # Use two adjacent display completions to bound that sample in the same clock.
    if not THERMAL.search(logs):
        return {}
    previous = None
    pending = []
    samples = {}
    exact = {}
    for line in logs.splitlines():
        if match := FRAME.search(line):
            current = int(match[2])
            if previous is not None and 0 <= current - previous <= 100_000:
                for sample in pending:
                    samples[(current, sample)] = sample
            previous = current
            pending.clear()
        if match := THERMAL.search(line):
            cpu, prime, gpu, cap, hot, gpu_temp = match.groups()
            sample = (int(cpu), int(prime), int(gpu), int(cap), float(hot), int(gpu_temp))
            stamp = THERMAL_TIME.match(line, match.end())
            if stamp and int(stamp[1]) > 0:
                exact[(int(stamp[1]), sample)] = sample
            else:
                pending.append(sample)
    # Duplicate checkpoint copies can contain intact and truncated versions
    # of the same sample. A nearby time for the same values identifies it.
    exact_by_value = {}
    for (stamp, sample) in exact:
        exact_by_value.setdefault(sample, []).append(stamp)
    for (estimate, sample) in samples:
        if not any(abs(stamp - estimate) <= 100_000 for stamp in exact_by_value.get(sample, ())):
            exact[(estimate, sample)] = sample
    return exact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', nargs='+', type=Path, help='Snapshots and final log from a single boot')
    parser.add_argument('--recording', type=Path)
    parser.add_argument('--image', type=Path, help='Write one frame observed during a foreground phase')
    parser.add_argument('--driver-counters', action='store_true')
    parser.add_argument('--thread-cpu-profile', action='store_true')
    parser.add_argument('--phase-seconds', type=int, choices=(20, 90),
                        help='Check that the expected foreground workload was used')
    parser.add_argument('--scanout-batch', type=int, choices=(0, 1),
                        help='Require the sampled two-worker cache mode and report separate DPU stages')
    parser.add_argument('--work-interval-observation', action='store_true')
    args = parser.parse_args()
    if args.image and not args.recording:
        parser.error('--image needs --recording')
    logs = '\n'.join(path.read_bytes().decode('utf-8', errors='replace') for path in args.log)
    starts = sorted({(int(phase), mode, int(at)) for phase, mode, at in PHASE.findall(logs)})
    stops = {int(at) for at in END.findall(logs)}
    expected = list(enumerate(('sync', 'async', 'async', 'sync'), 1))
    if [(phase, mode) for phase, mode, _ in starts] != expected or len(stops) != 1:
        raise SystemExit('Capture a complete four-phase foreground run')
    stop, = stops
    windows = [*starts, (5, '', stop)]
    if args.phase_seconds is not None and any(
        abs((end - start) / 1_000_000 - args.phase_seconds) > 2
        for (_, _, start), (_, _, end) in zip(windows, windows[1:])
    ):
        raise SystemExit(f'Expected four {args.phase_seconds}-second foreground phases')
    observed_frames = {tuple(map(int, item)) for item in NUMBERED_FRAME.findall(logs)}
    occurrences = Counter(swap for swap, _, _ in observed_frames)
    frames = sorted((done, shown, swap) for swap, shown, done in observed_frames if occurrences[swap] == 1)
    thermal = governor_samples(logs)
    backing = {tuple(map(int, row)) for row in BACKING.findall(logs)} if args.driver_counters else set()
    scanout_steps = {tuple(map(int, row)) for row in SCANOUT_STEPS.findall(logs)} if args.scanout_batch is not None else set()
    gpu = {int(phase): (count, p95, samples) for phase, _, count, p95, samples in GPU.findall(logs)}
    cpu = {int(phase): (drawable, encode, samples) for phase, drawable, encode, samples in CPU.findall(logs)}
    if set(gpu) != {1, 2, 3, 4} or set(cpu) != {1, 2, 3, 4}:
        raise SystemExit('The app did not report all four phase results; include the final loader log')
    interval_windows = work_interval_windows(logs) if args.work_interval_observation else []
    if args.work_interval_observation and not interval_windows:
        raise SystemExit('Missing complete work interval observation windows')
    thread_cpu = {}
    drawable_cpu = {}
    if args.thread_cpu_profile:
        for phase, *measurements in set(THREAD_CPU.findall(logs)):
            number = int(phase)
            if number not in cpu or number in thread_cpu:
                raise SystemExit('Invalid or conflicting render-thread CPU phase')
            samples, errors, wall, _, _ = measurements
            if int(errors) or int(samples) != (int(cpu[number][2]) + 15) // 16 or float(wall) <= 0:
                raise SystemExit(f'Incomplete render-thread CPU samples for phase {number}')
            thread_cpu[number] = measurements
        if thread_cpu.keys() != cpu.keys():
            raise SystemExit('The app did not report all render-thread CPU phases')
        for phase, samples, *timings in set(DRAWABLE_CPU.findall(logs)):
            number = int(phase)
            if number not in thread_cpu or number in drawable_cpu or samples != thread_cpu[number][0]:
                raise SystemExit('Invalid or conflicting drawable CPU phase')
            drawable_cpu[number] = timings
        if drawable_cpu.keys() != cpu.keys():
            raise SystemExit('The app did not report all drawable CPU phases')
    print('phase\tmode\tseconds\tapp_completed\tgpu_p95_ms\tgpu_samples\tdrawable_p95_ms\tencode_p95_ms\t'
          'cpu_samples\tcompositor_frames\tobserved_seconds\tmedian_ms\tp95_ms\tmax_ms\tover_18_ms\t'
          'scanout_path_p50_ms\tscanout_path_p95_ms\trecorded_samples\tchanged_samples'
          '\tgovernor_samples\tcpu_khz_median\tprime_khz_median\tgpu_mhz_median\tgpu_cap_mhz_min'
          '\tmax_soc_c\tmax_gpu_c\tframe_pairs_with_missing_swap_ids' +
          ('\tbacking_windows\tsync_releases\tdeferred_releases\tlocked_release_total_us'
           '\tlocked_release_max_us\tpool_byte_evictions\tpool_slot_evictions\tpool_cap_mib'
           if args.driver_counters else '') +
          ('\tencode_clock_samples\tencode_clock_errors\tencode_sample_wall_p95_ms'
           '\tencode_thread_cpu_p95_ms\tencode_off_cpu_p95_ms\tdrawable_sample_wall_p95_ms'
           '\tdrawable_thread_cpu_p95_ms\tdrawable_off_cpu_p95_ms' if args.thread_cpu_profile else '') +
          ('\tscanout_step_samples\tscanout_step_other_workers\tscanout_buffer_wait_p95_ms'
           '\tscanout_copy_join_p95_ms\tscanout_flip_p95_ms' if args.scanout_batch is not None else '') +
          ('\twork_interval_windows\trender_deadlines_missed\trender_events\tclient_deadlines_missed\tclient_events'
           '\thid_deadlines_missed\thid_events\tcompositor_deadlines_missed\tcompositor_events'
           if args.work_interval_observation else ''))
    recording = None
    if args.recording:
        width, height, recording = read_recording(args.recording)
    pixels_in_phases = []
    for (phase, mode, start), (_, _, end) in zip(windows, windows[1:]):
        if end <= start:
            raise ValueError('Foreground phase times are not monotonic')
        window = [(done, shown, swap) for done, shown, swap in frames if start <= done < end]
        compositor = [done for done, _, _ in window]
        consecutive = [(b[0] - a[0]) / 1000 for a, b in zip(window, window[1:]) if b[2] == a[2] + 1]
        uncertain = max(0, len(window) - 1) - len(consecutive)
        scanout = sorted((done - shown) / 1000 for done, shown, _ in window if 0 < shown <= done)
        copy_stats = (f'{median(scanout):.3f}', f'{scanout[math.ceil(.95 * len(scanout)) - 1]:.3f}') if scanout else ('', '')
        captured = [(time, pixels) for time, pixels in (recording or []) if start <= time < end]
        hashes = [sha256(pixels).digest() for _, pixels in captured]
        changed = 1 + sum(a != b for a, b in zip(hashes, hashes[1:])) if hashes else 0
        observed_seconds = (compositor[-1] - compositor[0]) / 1_000_000 if len(compositor) > 1 else 0
        samples = [sample for (at, _), sample in thermal.items() if start + 100_000 <= at < end]
        thermal_stats = (str(len(samples)), '', '', '', '', '', '')
        if samples:
            cpu_khz, prime_khz, gpu_mhz, gpu_cap, hot, gpu_temp = zip(*samples)
            thermal_stats = (str(len(samples)), str(int(median(cpu_khz))), str(int(median(prime_khz))),
                             str(int(median(gpu_mhz))), str(min(gpu_cap)), str(max(hot)), str(max(gpu_temp)))
        row = (str(phase), mode, f'{(end - start) / 1_000_000:.3f}', *gpu[phase],
               *cpu[phase], str(len(compositor)), f'{observed_seconds:.3f}', *gap_stats(consecutive), *copy_stats,
               str(len(captured)), str(changed), *thermal_stats, str(uncertain))
        if args.driver_counters:
            row += summarize_backing(backing, start, end)
        if args.thread_cpu_profile:
            row += (*thread_cpu[phase], *drawable_cpu[phase])
        if args.scanout_batch is not None:
            row += summarize_scanout_steps(scanout_steps, start, end, args.scanout_batch)
        if args.work_interval_observation:
            work = [counts for left, right, counts in interval_windows if start <= left < right <= end]
            row += (str(len(work)), *(str(sum(events)) for events in zip(*work))) if work else ('0', *('',) * 8)
        print('\t'.join(row))
        pixels_in_phases.extend(captured)
    if args.image:
        if not pixels_in_phases:
            raise SystemExit('The pixel recording did not overlap a foreground phase')
        stamp, pixels = pixels_in_phases[len(pixels_in_phases) // 2]
        write_png(args.image, width, height, pixels)


if __name__ == '__main__':
    main()
