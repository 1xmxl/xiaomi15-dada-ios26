"""Join display swaps to the RedMagic renderer's own local diagnostic export."""
import argparse
from bisect import bisect_left, bisect_right
from pathlib import Path
import re
from statistics import median
import struct
import sys

from shader_cache_pack import (
    MAX_EXPORT_BYTES, MAX_RENDER_TRACE_BYTES, PIPELINE_JOURNAL_PATH, RENDER_TRACE_PATH,
    read_files, validated_export,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desktop_frame_intervals import (  # noqa: E402
    STAGED_FRAME, SUBMIT, SWAP_BEGIN, TOUCH, unique_events,
)

TRACE = struct.Struct('<IIQQQQ8I')
EVENT_TYPES = (1, 7, 8, 12, 14, 15, 22)
WAIT_TYPES = (2, 3)
CPU = re.compile(
    r'tl: cpu from (\d+) to (\d+) scan (\d+) backboardd (\d+|\?) '
    r'SpringBoard (\d+|\?) Spotlight (\d+|\?) ReportCrash (\d+|\?)'
)
SNAPSHOT = re.compile(r'FRAME_TRACE_READY bytes=(\d+) records=(\d+)')
RENDERER_PID = re.compile(r'(?:redwood-metal: backboardd|Successfully spawned backboardd)\[(\d+)\]')


def read_trace_bundle(export, extra_types=()):
    if export.stat().st_size > MAX_EXPORT_BYTES:
        raise ValueError('Render trace export exceeds the package limit')
    stream = validated_export(export.read_bytes(), render_trace=True)
    files = read_files(stream, render_trace=True)
    raw = files[RENDER_TRACE_PATH][3]
    if not TRACE.size <= len(raw) <= MAX_RENDER_TRACE_BYTES or len(raw) % TRACE.size:
        raise ValueError('Unexpected render trace size')
    types = {0, *EVENT_TYPES, *WAIT_TYPES, *extra_types}
    records = [record for record in TRACE.iter_unpack(raw) if record[0] in types]
    headers = [r for r in records if r[0] == 0]
    if len(headers) != 1 or headers[0][9] != 2 or headers[0][7] == 0:
        raise ValueError('Render trace must contain one version-2 header with a renderer PID')
    if not any(r[0] in EVENT_TYPES for r in records):
        raise ValueError('Render trace has no supported GPU or frontend events')
    journal = files[PIPELINE_JOURNAL_PATH][3] if PIPELINE_JOURNAL_PATH in files else None
    return records, len(raw), headers[0][7], journal


def read_trace(export):
    events, size, pid, _ = read_trace_bundle(export)
    return events, size, pid


def max_frontend(records, measured):
    times = {}
    phases = set()
    for kind, _, stamp, command, commit, _, phase, *_ in records:
        if kind != 15 or command == 0 or commit == 0 or phase not in (2, 3, 6, 7):
            continue
        key = (command, commit, phase)
        if key in times and times[key] != stamp:
            phases.add(key)
        times[key] = stamp
    for key in phases:
        del times[key]
    maximum = []
    for start, end in ((2, 3), (6, 7)):
        pairs = [times[command, commit, end] - stamp
                 for (command, commit, phase), stamp in times.items()
                 if phase == start and measured[0] <= stamp <= times.get((command, commit, end), -1) <= measured[1]]
        maximum.append(max(pairs, default=None))
    return maximum


def verify_boot_snapshot(log, byte_count, renderer_pid):
    if set(SNAPSHOT.findall(log)) != {(str(byte_count), str(byte_count // TRACE.size))}:
        raise ValueError('Log does not confirm the exact render trace payload size')
    renderers = {int(pid) for pid in RENDERER_PID.findall(log)}
    if renderers and renderer_pid not in renderers:
        raise ValueError('Render trace PID differs from the recorded run')


def summary(log, records, byte_count, renderer_pid, minimum_us):
    verify_boot_snapshot(log, byte_count, renderer_pid)
    touches = sorted({int(at) for _, _, at in TOUCH.findall(log)})
    frames = sorted((done, swap) for swap, (_, shown, done) in unique_events(STAGED_FRAME, log).items()
                    if 0 < shown <= done)
    begins = unique_events(SWAP_BEGIN, log)
    submissions = unique_events(SUBMIT, log)
    if len(touches) == 0 or len(frames) < 2:
        raise ValueError('Log is missing the desktop touch or display samples')

    events = sorted({r for r in records if r[0] in EVENT_TYPES}, key=lambda r: r[2])
    available = {r[0] for r in events}
    event_time = [r[2] for r in events]
    commands = sorted((record for record in events if record[0] == 1), key=lambda r: r[3])
    commit_times = [r[3] for r in commands]
    if event_time[-1] < touches[0] or event_time[0] > touches[-1] + 1_000_000:
        raise ValueError('Renderer and kernel timestamps do not overlap the replay')

    cpu = {(int(a), int(b), int(scan), back, spring, spot, crash)
           for a, b, scan, back, spring, spot, crash in CPU.findall(log)}

    for (before, previous), (after, swap) in zip(frames, frames[1:]):
        if swap != previous + 1:
            continue
        gap = after - before
        index = bisect_right(touches, before) - 1
        if gap < minimum_us or index < 0 or after > touches[index] + 1_000_000:
            continue
        if index + 1 < len(touches) and after >= touches[index + 1]:
            continue
        (submit,) = submissions.get(swap, (None,))
        (begin,) = begins.get(swap, (None,))
        if submit is not None and not before <= submit <= after:
            submit = None
        if begin is not None and (submit is None or not before <= begin <= submit):
            begin = None
        # Compare only recorded timestamps. A nearby command can belong to other composition work.
        left, right = before, submit if submit is not None else after
        candidates = events[bisect_left(event_time, left):bisect_right(event_time, right)]
        passes = [r for r in candidates if r[0] == 7]
        pass_gpu = [r[5] - r[4] for r in passes if r[4] and r[5] >= r[4]]
        commits = sum(r[0] == 15 and r[6] == 2 for r in candidates)
        render_submits = [r for r in candidates if r[0] == 8]
        max_handoff, max_commit = max_frontend(candidates, (left, right))
        # The commit is in this interval. The command need not belong to the
        # displayed swap, and its creation may precede the interval.
        lifecycle = commands[bisect_left(commit_times, left):bisect_right(commit_times, right)]
        longest = max((r for r in lifecycle if 0 < r[2] <= r[3] <= r[5]),
                      key=lambda r: r[3] - r[2], default=None)
        lifecycle_stats = (None,) * 4
        if longest is not None:
            _, sequence, created, committed, _, completed, _, _, _, _, creator, cpu0, cpu1, committer = longest
            creator_cpu = cpu1 - cpu0 if creator == committer and cpu1 >= cpu0 else None
            lifecycle_stats = (sequence, committed - created, creator_cpu, completed - committed)
        # The CPU figures are the totals over the reported 100 ms window, even when it
        # only overlaps part of the gap. No interpolation to the time of a particular frame.
        def overlap(sample):
            return max(0, min(sample[1], after) - max(sample[0], before))

        window = max((sample for sample in cpu if overlap(sample) > 0),
                     key=lambda sample: (overlap(sample), -sample[0]), default=None)
        yield (
            swap, gap, begin - before if begin is not None else None,
            submit - begin if begin is not None else None,
            after - submit if submit is not None else None, len(passes) if 7 in available else None,
            median(pass_gpu) if pass_gpu else None,
            sum(bool(r[7] >> 16 & 8) for r in passes) if 7 in available else None,
            commits if 15 in available else None, len(render_submits) if 8 in available else None,
            sum(r[0] in (12, 22) for r in candidates) if available.intersection((12, 22)) else None,
            max((r[8] for r in render_submits), default=None), max_handoff, max_commit,
            *lifecycle_stats,
            *((window[1] - window[0], overlap(window), *window[2:]) if window else (None,) * 7),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kernel_logs', type=Path, nargs='+')
    parser.add_argument('trace_export', type=Path)
    parser.add_argument('--minimum-gap-ms', type=int, default=35)
    args = parser.parse_args()
    if args.minimum_gap_ms < 1:
        parser.error('--minimum-gap-ms must be positive')
    records, byte_count, pid = read_trace(args.trace_export)
    log = '\n'.join(path.read_bytes().decode('utf-8', errors='replace').replace('\0', '\n')
                    for path in args.kernel_logs)
    print(
        'swap\tgap_us\tbefore_begin_us\tbegin_to_submit_us\tafter_submit_us\t'
        'render_passes\tmedian_pass_gpu_us\tpass_loads\tfrontend_commits\tgpu_submits\truntime_events\t'
        'max_gpu_submit_call_us\tmax_frontend_handoff_us\tmax_commit_call_us\t'
        'longest_command_id\tcreate_to_commit_us\tcreator_cpu_us\tcommit_to_callback_us\t'
        'cpu_sample_us\tcpu_overlap_us\tcpu_scan_us\tbackboardd_cpu_us\tSpringBoard_cpu_us\tSpotlight_cpu_us\tReportCrash_cpu_us',
    )
    for row in summary(log, records, byte_count, pid, args.minimum_gap_ms * 1000):
        print(*('' if field is None else field for field in row), sep='\t')


if __name__ == '__main__':
    main()
