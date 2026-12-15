"""Measure consecutive display completions near the desktop test gestures."""

import argparse
import math
from pathlib import Path
import re
from statistics import median


TOUCH = re.compile(r'tl: p 1 0 (\d+) (\d+) at (\d+)')
TOUCH_UP = re.compile(r'tl: p 3 0 \d+ \d+ at (\d+)')
VSYNC = re.compile(r'tl: vsync (\d+) scheduled (\d+) send (\d+) result (0x[0-9a-f]+|0)')
SWAP_BEGIN = re.compile(r'tl: begin (\d+) at (\d+)')

QUEUE = re.compile(r'tl: q (\d+) at (\d+)')
WAIT = re.compile(r'tl: w (\d+) start (\d+) stale (\d+) fence (\d+)')
DROP = re.compile(r'tl: drop (\d+) (queue|gpu_fence) at (\d+)')

FRAME = re.compile(r'tl: v \d+ ready \d+ shown \d+ done (\d+)')
SUBMIT = re.compile(r'tl: s (\d+) at (\d+)')
STAGED_FRAME = re.compile(r'tl: v (\d+) ready (\d+) shown (\d+) done (\d+)')
COMMAND = '$ /redwood/bin/rwtouch swipe '
GESTURES = ('Home left', 'Home right', 'Home left', 'Home right',
            'Search open', 'Search close', 'Control Center open', 'Control Center close')
WARM_BEGIN = 'argv[1] = DESKTOP_WARM_BEGIN'
WARM_END = 'argv[1] = DESKTOP_WARM_END'
REPLAY_BEGIN = 'argv[1] = DESKTOP_REPLAY_BEGIN'
REPLAY_END = 'argv[1] = DESKTOP_REPLAY_END'
REPLAY_GESTURES = ('Bottom swipe', 'Horizontal left', 'Horizontal right', 'Vertical down', 'Vertical up')
HORIZONTAL_WARM_BEGIN = 'argv[1] = DESKTOP_HORIZONTAL_WARM_BEGIN'
HORIZONTAL_WARM_END = 'argv[1] = DESKTOP_HORIZONTAL_WARM_END'
VERTICAL_WARM_BEGIN = 'argv[1] = DESKTOP_VERTICAL_WARM_BEGIN'
VERTICAL_WARM_END = 'argv[1] = DESKTOP_VERTICAL_WARM_END'
HORIZONTAL_TOUCHES = ((55705, 32768), (9830, 32768))
VERTICAL_TOUCHES = ((32768, 19661), (32768, 49151))


def check_touch_positions(window, planned, file):
    touches = sorted({(int(at), int(x), int(y)) for x, y, at in TOUCH.findall(window)})
    if tuple((x, y) for _, x, y in touches) != planned:
        raise SystemExit(f'{file}: unexpected touch sequence in the desktop replay')


def unique_events(pattern, log):
    events, conflicts = {}, set()
    for match in pattern.findall(log):
        key, *times = map(int, match)
        times = tuple(times)
        if key in events and events[key] != times:
            conflicts.add(key)
        events[key] = times
    return {key: times for key, times in events.items() if key not in conflicts}


def stage_intervals(previous_done, submit, ready, started, queued, wait):
    start, stale, fence = wait if wait is not None else (None, None, None)
    stages = (
        started - previous_done if started is not None and started <= submit else None,
        submit - started if started is not None and started <= submit else None,
        queued - submit if queued is not None and submit <= queued <= ready else None,
        start - queued if queued is not None and start is not None and submit <= queued <= start <= ready else None,
        stale - start if wait is not None and submit <= start <= stale <= fence == ready else None,
        fence - stale if wait is not None and submit <= start <= stale <= fence == ready else None,
    )
    return ['' if value is None else f'{value / 1000:.2f}' for value in stages]


def show_path_samples(frames):
    durations = sorted((done - shown) / 1000 for done, _, _, shown in frames if 0 < shown <= done)
    if not durations:
        return '', ''
    return f'{median(durations):.2f}', f'{durations[math.ceil(len(durations) * .95) - 1]:.2f}'


def intervals_for(window, gestures, include_stages=False, frame_log=None):
    touches = sorted({(int(when), int(x), int(y)) for x, y, when in TOUCH.findall(window)})
    if len(touches) != len(gestures):
        raise SystemExit(f'Expected {len(gestures)} gestures, observed {len(touches)}')
    releases = sorted({int(when) for when in TOUCH_UP.findall(window)}) if include_stages else []
    frame_log = window if frame_log is None else frame_log
    frames = sorted({int(when) for when in FRAME.findall(frame_log)})
    completions, begins, vsyncs = [], [], []
    if include_stages:
        begins = sorted({int(at) for _, at in SWAP_BEGIN.findall(frame_log)})
        vsyncs = sorted({(int(at), int(expected), int(result, 0))
                        for _, expected, at, result in VSYNC.findall(frame_log)})
        submissions = {key: t[0] for key, t in unique_events(SUBMIT, frame_log).items()}
        starts = {key: t[0] for key, t in unique_events(SWAP_BEGIN, frame_log).items()}
        queues = {key: t[0] for key, t in unique_events(QUEUE, frame_log).items()}
        waits = unique_events(WAIT, frame_log)
        drops = {(int(swap), reason, int(at)) for swap, reason, at in DROP.findall(frame_log)}
        completions = sorted({(done, swap, ready, shown)
                              for swap, ready, shown, done in (tuple(map(int, match)) for match in STAGED_FRAME.findall(frame_log))})
    for index, ((start, _, _), name) in enumerate(zip(touches, gestures)):
        stop = start + 1_000_000
        if index + 1 < len(touches):
            stop = min(stop, touches[index + 1][0])
        shown = [stamp for stamp in frames if start <= stamp < stop]
        intervals = sorted((after - before) / 1000 for before, after in zip(shown, shown[1:]))
        row = [name, str(len(shown)), '', '', '', '']
        if intervals:
            p95 = intervals[math.ceil(len(intervals) * .95) - 1]
            row[2:] = [f'{median(intervals):.2f}', f'{p95:.2f}', str(sum(gap > 18 for gap in intervals)),
                       str(sum(gap > 100 for gap in intervals))]
        if include_stages:
            eligible = [frame for frame in completions if start <= frame[0] < stop]
            paired = {swap: (done, ready, shown, submissions[swap]) for done, swap, ready, shown in eligible
                      if swap in submissions and submissions[swap] <= ready <= shown <= done}
            slow = [(before, after) for (_, before, _, _), (_, after, _, _) in zip(eligible, eligible[1:])
                    if before in paired and after in paired and paired[after][0] - paired[before][0] > 18_000]
            longest = max(slow, key=lambda pair: paired[pair[1]][0] - paired[pair[0]][0], default=None)
            row.extend((str(len(paired)), str(len(slow))))
            if longest:
                previous, current = longest
                before, after = paired[previous], paired[current]
                row.extend((f'{(after[0] - before[0]) / 1000:.2f}',
                            f'{(after[3] - before[3]) / 1000:.2f}',
                            f'{(after[1] - after[3]) / 1000:.2f}',
                            f'{(after[0] - after[2]) / 1000:.2f}'))
            else:
                row.extend(('', '', '', ''))
            row.extend(show_path_samples(eligible))
            release = next((when for when in releases if start <= when < stop), None)
            if release is None:
                row.extend(('', ''))
            else:
                active = [when for when in shown if when <= release]
                longest_active = max((b - a for a, b in zip(active, active[1:])), default=None)
                row.extend((str(len(active)), '' if longest_active is None else f'{longest_active / 1000:.2f}'))
            if vsyncs or begins:
                adjacent = [(a, b) for a, b in zip(shown, shown[1:]) if b > a]
                if adjacent:
                    left, right = max(adjacent, key=lambda pair: pair[1] - pair[0])
                    ticks = [(sent, due, code) for sent, due, code in vsyncs if left < sent < right]
                    max_late = max((sent - due for sent, due, _ in ticks), default=None)
                    row += [str(len(ticks)) if vsyncs else '',
                            str(sum(code != 0 for _, _, code in ticks)) if vsyncs else '',
                            '' if max_late is None else f'{max_late / 1000:.2f}',
                            str(sum(left < at < right for at in begins)) if begins else '']
                else:
                    row.extend(('', '', '', ''))
            else:
                row.extend(('', '', '', ''))
            if longest:
                row.append(str(current))
                row.extend(stage_intervals(before[0], after[3], after[1], starts.get(current),
                                           queues.get(current), waits.get(current)))
            else:
                row.extend([''] * 7)
            if queues or waits or drops:
                row.extend(str(sum(kind == reason and start <= at < stop for _, kind, at in drops))
                           for reason in ('queue', 'gpu_fence'))
            else:
                row.extend(('', ''))
        print('\t'.join(row))


def report_vertical_repeat(log, end, file, stages):
    if VERTICAL_WARM_END not in log:
        return
    start = log.find(VERTICAL_WARM_BEGIN, end)
    stop = log.find(VERTICAL_WARM_END, end)
    if not end < start < stop:
        raise SystemExit(f'{file}: vertical replay markers are missing or out of order')
    window = log[start:stop]
    check_touch_positions(window, VERTICAL_TOUCHES, file)
    intervals_for(window, ('Vertical down (warm)', 'Vertical up (warm)'), stages, frame_log=log)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', nargs='+', type=Path)
    parser.add_argument('--stages', action='store_true', help='Report kernel intervals for the longest paired slow frame')
    args = parser.parse_args()
    header = 'gesture\tcompletions\tmedian_ms\tp95_ms\tover_18_ms\tover_100_ms'
    if args.stages:
        header += ('\tpaired\tpaired_slow\tlongest_ms\tsubmit_gap_ms\tsubmit_to_ready_ms\tcopy_ms'
                   '\tscanout_path_p50_ms\tscanout_path_p95_ms\tactive_drag_frames\tactive_drag_max_gap_ms'
                   '\tgap_vsync_callbacks\tgap_vsync_errors\tgap_vsync_late_ms\tgap_swap_begin'
                   '\tslow_swap_id\tprevious_done_to_begin_ms\tbegin_to_submit_ms\tadmission_ms'
                   '\tqueued_ms\tstale_wait_ms\tfence_wait_ms\tqueue_drops\tfence_drops')
    print(header)
    for file in args.logs:
        log = file.read_bytes().decode('utf-8', errors='replace').replace('\0', '\n')
        sample = re.match(r'argv\[1\] = SUSTAINED_BEGIN_(\d\d)', log)
        if sample:
            intervals_for(log, [f'Sample {sample[1]} {name}' for name in GESTURES[:4]], args.stages)
            continue
        if 'argv[1] = DESKTOP_APP_HOME_BEGIN' in log and 'argv[1] = DESKTOP_APP_HOME_END' in log:
            start = log.index('argv[1] = DESKTOP_APP_HOME_BEGIN')
            end = log.index('argv[1] = DESKTOP_APP_HOME_END', start)
            window = log[start:end]
            check_touch_positions(window, HORIZONTAL_TOUCHES * 2, file)
            intervals_for(window, GESTURES[:4], args.stages, frame_log=log)
            continue
        if REPLAY_BEGIN in log:
            start = log.index(REPLAY_BEGIN)
            end = log.index(REPLAY_END, start)
            cold = log[start:end]
            if HORIZONTAL_WARM_BEGIN in log and HORIZONTAL_WARM_END in log:
                warm_start = log.index(HORIZONTAL_WARM_BEGIN, start)
                warm_end = log.index(HORIZONTAL_WARM_END, warm_start)
                if start < warm_start < warm_end < end:
                    cold = log[start:warm_start] + log[warm_end:end]
                intervals_for(cold, REPLAY_GESTURES, args.stages, frame_log=log)
                intervals_for(log[warm_start:warm_end], ('Horizontal left (warm)', 'Horizontal right (warm)'),
                              args.stages, frame_log=log)
            else:
                intervals_for(cold, REPLAY_GESTURES, args.stages)
            report_vertical_repeat(log, end, file, args.stages)
            continue
        # The loader log buffer can lose the first marker while retaining all later swipes.
        if REPLAY_END in log and HORIZONTAL_WARM_BEGIN in log and HORIZONTAL_WARM_END in log:
            start = log.find(COMMAND + '0.85 ')
            warm_start = log.index(HORIZONTAL_WARM_BEGIN)
            warm_end = log.index(HORIZONTAL_WARM_END)
            end = log.index(REPLAY_END)
            if not 0 <= start < warm_start < warm_end < end:
                raise SystemExit(f'{file}: retained desktop replay markers are out of order')
            for window, gestures, expected in (
                (log[start:warm_start], REPLAY_GESTURES[1:3], HORIZONTAL_TOUCHES),
                (log[warm_start:warm_end], ('Horizontal left (warm)', 'Horizontal right (warm)'), HORIZONTAL_TOUCHES),
                (log[warm_end:end], REPLAY_GESTURES[3:], VERTICAL_TOUCHES),
            ):
                check_touch_positions(window, expected, file)
                intervals_for(window, gestures, args.stages, frame_log=log)
            report_vertical_repeat(log, end, file, args.stages)
            continue
        start = log.index(COMMAND)
        end = log.index('argv[1] = DESKTOP_BENCH_END', start)
        intervals_for(log[start:end], GESTURES, args.stages)
        if WARM_BEGIN in log and WARM_END in log:
            warm_start = log.index(WARM_BEGIN, end)
            warm_end = log.index(WARM_END, warm_start)
            intervals_for(log[warm_start:warm_end], [name + ' (warm)' for name in GESTURES[-4:]], args.stages)


if __name__ == '__main__':
    main()
