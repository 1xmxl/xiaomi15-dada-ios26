"""Trace marked iOS actions and export pixel samples for checking the actual scene."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desktop_frame_intervals import (QUEUE, STAGED_FRAME, SUBMIT, SWAP_BEGIN, TOUCH, TOUCH_UP,
                                     VSYNC, WAIT, stage_intervals, unique_events)
from interaction_replay import GESTURES, SEARCH_REPEATS
from summarize_foreground import PHASE, gap_stats, read_recording, write_png


MARKER = re.compile(r'argv\[1\] = UI_([A-Z\d_]+)_(BEGIN|END)\b')
POST = re.compile(r'RWT_UI name=([A-Z\d_]+) x=(\d+) y=(\d+) before_us=(\d+) after_us=(\d+)')
INPUT_HANDOFF = re.compile(r'tl: i 1 posted (\d+) read (\d+) sent (\d+)')
SPAWN = re.compile(r'Successfully spawned (Preferences|MeshPresent|MobileSlideShow)\[(\d+)\]')
CPU = re.compile(r'tl: cpu from (\d+) to (\d+) scan (\d+) backboardd (\d+|\?) '
                 r'SpringBoard (\d+|\?) Spotlight (\d+|\?) ReportCrash (\d+|\?)')
OBSERVE_US = 2_000_000
TRANSITION_US = 1_000_000
EARLY_TRANSITION_US = 500_000
RECORD_BASELINE_US = 8_000_000


def numeric_events(pattern, logs):
    return {tuple(map(int, match.groups())) for log in logs for match in pattern.finditer(log)}


def marked_windows(logs):
    windows = {}
    for log in logs:
        markers = list(MARKER.finditer(log))
        for begin, end in zip(markers, markers[1:]):
            name, edge = begin.groups()
            if edge == 'BEGIN' and end.groups() == (name, 'END'):
                windows.setdefault(name, []).append(log[begin.end():end.start()])
    return windows


def recorded_samples(recording, start, end):
    # A settled screen may produce no new recorded frame throughout the replay delay.
    baseline = next(((t, px) for t, px in reversed(recording) if start - RECORD_BASELINE_US <= t < start), None)
    after = [(t, px) for t, px in recording if start <= t < end]
    changed = None
    if baseline is not None:
        old = sha256(baseline[1]).digest()
        changed = next(((t, px) for t, px in after if sha256(px).digest() != old), None)
    settled = after[-1] if after else None
    return baseline, changed, settled


def elapsed(stamps, start, end):
    first = min((stamp for stamp in stamps if start <= stamp < end), default=None)
    return '' if first is None else f'{(first - start) / 1000:.3f}'


def animation_samples(recording, start, left, right, duration):
    window = [(stamp, pixels) for stamp, pixels in recording if start <= stamp <= start + duration]
    if not window:
        return ('0', '', '', '', '', '')
    samples = [(stamp, sha256(pixels).digest()) for stamp, pixels in window]
    changes = [t for (_, old), (t, new) in zip(samples, samples[1:]) if old != new]
    previous = next(((t, h) for t, h in reversed(samples) if t <= left), None)
    following = next(((t, h) for t, h in samples if t >= right), None)
    output = [str(len(samples)), str(len(changes)), f'{(samples[-1][0] - start) / 1000:.3f}',
              f'{(changes[-1] - start) / 1000:.3f}' if changes else '', '', '']
    if previous is not None and following is not None:
        output[-2:] = [f'{(following[0] - previous[0]) / 1000:.3f}', str(int(previous[1] != following[1]))]
    return output


def gap_pairs(observed):
    """Retain consecutive swap IDs so log loss cannot masquerade as a slow frame."""
    return [(left, right) for left, right in zip(observed, observed[1:]) if right[1] == left[1] + 1]


def search_cpu_rows(action, gap, begins, submissions, scans):
    """Report whole-process samples with their exact overlap, keeping missing timings blank."""
    if gap is None:
        yield (action,)
        return
    (left, *_), (right, swap, ready, shown) = gap
    begin, submit = begins.get(swap), submissions.get(swap)
    if submit is None or not left <= submit <= ready <= shown <= right:
        submit = None
    if begin is None or submit is None or not 0 < begin <= submit:
        begin = None
    stage = (action, swap, left, right, begin, submit)
    overlapping = False
    for sample_start, sample_end, scan_us, *process_cpu in scans:
        gap_overlap = min(sample_end, right) - max(sample_start, left)
        if gap_overlap <= 0 or not 0 < sample_end - sample_start <= 250_000:
            continue
        overlapping = True
        encoding_overlap = (max(0, min(sample_end, submit) - max(sample_start, begin, left))
                            if begin is not None else None)
        yield (*stage, sample_start, sample_end, scan_us, gap_overlap, encoding_overlap,
               *(None if value == '?' else value for value in process_cpu))
    if not overlapping:
        yield stage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', nargs='+', type=Path, help='All durable checkpoints and final log from one boot')
    parser.add_argument('--recording', type=Path)
    parser.add_argument('--images', type=Path, help='Write before, changed and last composed pixel samples')
    parser.add_argument('--repeat-search', action='store_true')
    parser.add_argument('--search-cpu-report', type=Path,
                        help='Write the samples intersecting each search-open long-frame window')
    args = parser.parse_args()
    if args.images is not None and args.recording is None:
        parser.error('--images requires --recording')
    logs = [p.read_bytes().decode('utf-8', errors='replace').replace('\0', '\n') for p in args.logs]
    windows = marked_windows(logs)
    if not windows:
        parser.error('No complete UI replay window was retained')
    trace = '\n'.join(logs)
    swap_begins = {swap: value[0] for swap, value in unique_events(SWAP_BEGIN, trace).items()}
    submissions = {swap: value[0] for swap, value in unique_events(SUBMIT, trace).items()}
    queues = {swap: value[0] for swap, value in unique_events(QUEUE, trace).items()}
    waits = unique_events(WAIT, trace)
    completed = sorted((done, swap, ready, shown)
                       for swap, (ready, shown, done) in unique_events(STAGED_FRAME, trace).items()
                       if 0 < shown <= done)
    new_frames = [(submit, ready, shown, done)
                  for done, swap, ready, shown in completed
                  if (submit := submissions.get(swap)) is not None and 0 < submit <= ready <= shown <= done]
    render = {int(stamp) for log in logs for _, _, stamp in PHASE.findall(log)}
    all_touches = numeric_events(TOUCH, logs)
    deliveries = unique_events(INPUT_HANDOFF, trace)
    vsyncs = {(int(sent), int(due), int(code, 0)) for log in logs
              for _, due, sent, code in VSYNC.findall(log)}
    scans = {row for log in logs for row in CPU.findall(log)}
    ordered_scans = sorted((int(a), int(b), int(us), *cpu) for a, b, us, *cpu in scans)
    search_samples = []
    width, height, recording = read_recording(args.recording) if args.recording else (0, 0, [])
    if args.images is not None:
        args.images.mkdir(parents=True, exist_ok=True)
    print('action\ttouch_evidence\tpost_duration_ms\tup_ms\tnext_swap_ms\tnext_submit_ms\tnext_completion_ms\t'
          'completions_2s\tcompletion_p50_ms\tcompletion_p95_ms\tcompletion_max_ms\t'
          'completion_gaps_over_18ms\tvsync_ticks_2s\tvsync_errors_2s\tmax_vsync_late_ms\t'
          'cpu_windows\tmax_cpu_scan_ms\tbackboardd_cpu_ms\tSpringBoard_cpu_ms\tSpotlight_cpu_ms\t'
          'ReportCrash_cpu_ms\tapp_spawn_pid\tapp_render_phase_ms\tother_app_spawned\trecord_before_ms\t'
          'record_first_changed_ms\trecord_last_ms\tfirst_change_previous_sample_ms\t'
          'next_new_submit_completion_ms\tnew_submit_completions_2s\told_submit_completions_2s\t'
          'max_gap_1s_ms\tmax_gap_1s_start_ms\tmax_gap_1s_swap\t'
          'previous_done_to_begin_ms\tbegin_to_submit_ms\tadmission_ms\tqueued_ms\t'
          'stale_wait_ms\tfence_wait_ms\tsubmit_to_ready_ms\tready_to_shown_ms\tcopy_ms\t'
          'vsync_ticks_during_gap\tmax_gap_while_touch_down_ms\tinput_read_ms\tinput_sent_ms\t'
          'input_sent_to_next_submit_ms\tmax_gap_end_within_500ms_ms\tmax_gap_end_500_to_1000ms_ms\t'
          'max_gap_1s_end_ms\tmax_gap_1s_start_after_release_ms\tframe_pairs_with_missing_swap_ids\t'
          'animation_sample_count_2s\tanimation_sample_changes_2s\tanimation_last_sample_ms\t'
          'animation_last_change_ms\tanimation_longest_gap_bracket_ms\tanimation_longest_gap_bracket_changed')
    bad = False
    gestures = (*GESTURES, *SEARCH_REPEATS) if args.repeat_search else GESTURES
    for gesture in gestures:
        selected = windows.get(gesture.name, [])
        states = {frozenset(numeric_events(TOUCH, (window,))) for window in selected}
        touches = set().union(*states)
        posts = {tuple(map(int, row[1:])) for log in selected for row in POST.findall(log)
                 if row[0] == gesture.name}
        evidence = 'kernel_touch'
        post_duration = ''
        image_start = None
        if len(posts) == 1:
            x, y, before_post, after_post = next(iter(posts))
            if (x, y) == gesture.touch_position and 0 < before_post <= after_post:
                image_start = after_post
                post_duration = f'{(after_post - before_post) / 1000:.3f}'
        if len(states) == 1 and len(touches) == 1 and next(iter(touches))[:2] == gesture.touch_position:
            _, _, start = touches.pop()
        elif not touches and image_start is not None:
            start = image_start
            evidence = 'posted_touch'
        else:
            start = 0
        if start == 0:
            evidence = 'no_marked_window' if not selected else 'invalid_touch'
            print(f'{gesture.name}\t{evidence}')
            bad = True
            continue
        end = start + OBSERVE_US
        if any(start < at < end for _, _, at in all_touches):
            print(f'{gesture.name}\tunexpected_second_touch')
            bad = True
            continue
        observed = [frame for frame in completed if start <= frame[0] < end]
        completions = sorted({frame[0] for frame in observed})
        adjacent = gap_pairs(observed)
        missing_pairs = max(0, len(observed) - 1) - len(adjacent)
        submitted_after_touch = {done for submit, _, _, done in new_frames if start <= submit <= done < end}
        submitted_before_touch = {done for submit, _, _, done in new_frames if submit < start <= done < end}
        ticks = [(at, due, code) for at, due, code in vsyncs if start <= at < end]
        cpu = [(int(scan), values) for a, b, scan, *values in scans if start <= int(a) < int(b) <= end]
        cpu_values = [str(round(sum(int(v) for v in column) / 1000, 3)) if all(v != '?' for v in column) else ''
                      for column in zip(*(values for _, values in cpu))] if cpu else ['', '', '', '']
        process = {'SETTINGS_1': 'Preferences', 'SETTINGS_2': 'Preferences', 'MESH': 'MeshPresent'}.get(gesture.name)
        spawned = {match for window in selected for match in SPAWN.findall(window)} if process else set()
        pids = {pid for program, pid in spawned if program == process}
        other_apps = sorted({program for program, _ in spawned if program != process})
        if image_start is None:
            image_start = start
        before, changed, last = recorded_samples(recording, image_start, image_start + gesture.settle * 1_000_000)
        previous_sample = next(((t, px) for t, px in reversed(recording) if t < changed[0]), None) if changed else None
        for suffix, sample in zip(('before', 'changed', 'last'), (before, changed, last)):
            if sample and args.images is not None:
                write_png(args.images / f'{gesture.name.lower()}-{suffix}.png', width, height, sample[1])

        def sample_ms(sample):
            return '' if sample is None else f'{(sample[0] - image_start) / 1000:.3f}'

        releases = {stamp[0] for stamp in numeric_events(TOUCH_UP, selected)}
        release = min((at for at in releases if start <= at < end), default=None)
        stage_row = [''] * 14
        transition = [pair for pair in adjacent if pair[1][0] < start + TRANSITION_US]
        longest = max(transition,
                      key=lambda pair: pair[1][0] - pair[0][0], default=None)
        end_offset = after_release = ''
        gap_left = gap_right = end
        if longest is not None:
            (previous, *_), (done, swap, ready, shown) = longest
            gap_left, gap_right = previous, done
            end_offset = f'{(done - start) / 1000:.3f}'
            if release is not None:
                after_release = f'{(previous - release) / 1000:.3f}'
            stage_row[:3] = [f'{(done - previous) / 1000:.3f}', f'{(previous - start) / 1000:.3f}', str(swap)]
            submit = submissions.get(swap)
            if submit is not None and 0 < submit <= ready <= shown <= done:
                stage_row[3:9] = stage_intervals(previous, submit, ready, swap_begins.get(swap),
                                                 queues.get(swap), waits.get(swap))
                stage_row[9:12] = [f'{interval / 1000:.3f}'
                                   for interval in (ready - submit, shown - ready, done - shown)]
            if vsyncs:
                stage_row[12] = str(sum(previous < at < done for at, _, _ in ticks))
        if release is not None:
            active_gap = max((b[0] - a[0] for a, b in adjacent if b[0] <= release), default=None)
            if active_gap is not None:
                stage_row[13] = f'{active_gap / 1000:.3f}'
        read, sent = deliveries.get(start, (0, 0))
        handoff = ('', '', '')
        if evidence == 'kernel_touch' and start <= read <= sent < end:
            handoff = (f'{(read - start) / 1000:.3f}', f'{(sent - start) / 1000:.3f}',
                       elapsed(submissions.values(), sent, end))
        early, late = '', ''
        midpoint = start + EARLY_TRANSITION_US
        early_max = max((b[0] - a[0] for a, b in transition if b[0] <= midpoint), default=None)
        late_max = max((b[0] - a[0] for a, b in transition if b[0] > midpoint), default=None)
        if early_max is not None:
            early = f'{early_max / 1000:.3f}'
        if late_max is not None:
            late = f'{late_max / 1000:.3f}'
        animation = animation_samples(recording, start, gap_left, gap_right, OBSERVE_US)
        row = (gesture.name, evidence, post_duration, elapsed(releases, start, end),
               elapsed(swap_begins.values(), start, end), elapsed(submissions.values(), start, end),
               elapsed(completions, start, end),
               str(len(completions)), *gap_stats((b[0] - a[0]) / 1000 for a, b in adjacent),
               str(len(ticks)) if vsyncs else '', str(sum(code != 0 for _, _, code in ticks)) if vsyncs else '',
               f'{max((at - due) / 1000 for at, due, _ in ticks):.3f}' if ticks else '',
               str(len(cpu)), f'{max(interval for interval, _ in cpu) / 1000:.3f}' if cpu else '', *cpu_values,
               ','.join(sorted(pids)), elapsed(render, start, end) if process == 'MeshPresent' else '',
               ','.join(other_apps),
               sample_ms(before), sample_ms(changed), sample_ms(last), sample_ms(previous_sample),
               elapsed(submitted_after_touch, start, end),
               str(len(submitted_after_touch)) if new_frames else '',
               str(len(submitted_before_touch)) if new_frames else '', *stage_row, *handoff,
               early, late, end_offset, after_release, str(missing_pairs), *animation)
        print('\t'.join(row))
        if args.search_cpu_report and gesture.name in {f'SEARCH_{i}' for i in range(1, 7)}:
            search_samples.extend(search_cpu_rows(gesture.name, longest, swap_begins,
                                                   submissions, ordered_scans))
    if args.search_cpu_report and not bad:
        headers = ('action', 'swap', 'gap_start_us', 'gap_end_us', 'swap_begin_us', 'submit_us',
                   'sample_start_us', 'sample_end_us', 'scan_us', 'gap_overlap_us',
                   'encoding_overlap_us', 'backboardd_sample_cpu_us', 'springboard_sample_cpu_us',
                   'spotlight_sample_cpu_us', 'reportcrash_sample_cpu_us')
        with args.search_cpu_report.open('w', encoding='ascii', newline='') as report:
            writer = csv.writer(report, delimiter='\t', lineterminator='\n')
            writer.writerow(headers)
            writer.writerows((*row, *[None] * (len(headers) - len(row))) for row in search_samples)
    return int(bad)


if __name__ == '__main__':
    raise SystemExit(main())
