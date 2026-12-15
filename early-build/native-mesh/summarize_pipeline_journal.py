"""Verify and place compositor pipeline creations on the display timeline."""

import argparse
import csv
from pathlib import Path
import re

from interaction_replay import GESTURES, SEARCH_REPEATS
from summarize_interactions import TOUCH, marked_windows, numeric_events
from summarize_render_trace import STAGED_FRAME, SUBMIT, read_trace_bundle, unique_events, verify_boot_snapshot


ACTIONS = ('CONTROL_1', 'CONTROL_CLOSE_1', 'CONTROL_2', 'CONTROL_CLOSE_2',
           'SEARCH_1', 'SEARCH_CLOSE_1', 'SEARCH_2', 'SEARCH_CLOSE_2')
SEARCH_ACTIONS = ACTIONS + tuple(gesture.name for gesture in SEARCH_REPEATS)
APP_LAUNCH_ACTIONS = ('SETTINGS_1', 'SETTINGS_HOME_1', 'SETTINGS_2', 'SETTINGS_HOME_2')
BEGIN = re.compile(r'PIPELINE_JOURNAL_BEGIN pid=(\d+) clock=uptime_ms bytes=(\d+)\b')
END = re.compile(r'PIPELINE_JOURNAL_END pid=(\d+) rows=(\d+) malformed=(\d+) complete=([01])\b')
ROW = re.compile(
    r'PIPELINE_JOURNAL_ROW pid=(\d+) row=(\d+) start_ms=(\d+) tid=(\d+) main=([01]) '
    r'duration_us=(\d+) ok=([01]) descriptor=([0-9a-f]{16}) '
    r'cpu=([01])/(\d+)/(\d+)/(-?\d+)/(-?\d+)/(-?\d+) cache=([01])/(\d+)/(\d+)/(\d+)\b'
)
ENTRY_FIELDS = ('row', 'start_floor_us', 'tid', 'main', 'duration_us', 'ok', 'descriptor',
                'cpu_us', 'system_cpu_us', 'task_faults', 'task_pageins', 'task_context_switches',
                'cache_loaded_delta', 'cache_translated_delta', 'cache_written_bytes_delta')
FAILURE = re.compile(r'PIPELINE_JOURNAL_FAILURE ([^\r\n\x00]+)')
RAW_ROW = re.compile(rb'R u=(\d+) tid=(\d+) main=([01]) us=(\d+) ok=([01]) (.+)')


def read_journal(log, renderer_pid, trace_events):
    failures = FAILURE.findall(log)
    if failures:
        raise ValueError(f'On-device pipeline journal failure: {failures[0]}')
    begins = [tuple(map(int, fields)) for fields in BEGIN.findall(log)]
    ends = [tuple(map(int, fields)) for fields in END.findall(log)]
    if (len(begins) != 1 or begins[0][0] != renderer_pid or not 0 < begins[0][1] <= 4 * 1024**2
            or len(ends) != 1 or ends[0][0] != renderer_pid):
        raise ValueError('Missing or inconsistent pipeline journal header/footer for the renderer PID')
    _, count, malformed, complete = ends[0]
    if not complete or malformed or not 0 <= count <= 2048:
        raise ValueError(f'Incomplete pipeline journal (rows={count}, malformed={malformed}, complete={complete})')
    rows = []
    for fields in ROW.findall(log):
        pid, index, stamp, thread, main, duration, ok = map(int, fields[:7])
        if pid != renderer_pid or index != len(rows) + 1 or not stamp or not thread:
            raise ValueError('Pipeline journal row has an unexpected PID, index or timestamp')
        cpu = tuple(map(int, fields[9:14])) if fields[8] == '1' else (None,) * 5
        cache = tuple(map(int, fields[15:18])) if fields[14] == '1' else (None,) * 3
        rows.append((index, stamp * 1000, thread, main, duration, ok, fields[7], *cpu, *cache))
    if len(rows) != count:
        raise ValueError(f'Pipeline journal transferred {len(rows)} of {count} records')
    if not rows:
        raise ValueError('Complete renderer journal contains zero render-pipeline creation records')
    first = min(r[2] for r in trace_events if r[0] and r[2] > 0)
    last = max(r[2] for r in trace_events if r[0] and r[2] > 0)
    if not any(stamp <= last and stamp + 999 + duration >= first for _, stamp, _, _, duration, *_ in rows):
        raise ValueError('Pipeline uptime does not overlap the binary renderer trace')
    return rows


def read_descriptors(raw, log, journal):
    if len(raw) != int(BEGIN.search(log)[2]) or not raw.endswith(b'\n'):
        raise ValueError('Raw pipeline journal differs from the recorded snapshot')
    records = []
    for line in raw[:-1].split(b'\n'):
        if not line.startswith(b'R '):
            continue
        match = RAW_ROW.fullmatch(line)
        if not match or len(records) >= len(journal):
            raise ValueError('Malformed or unexpected raw render-pipeline row')
        stamp, thread, main, duration, ok = map(int, match.groups()[:5])
        body = match[6]
        spec, separator, label = body.partition(b' label=')
        if not separator:
            raise ValueError('Missing raw pipeline label')
        # Mirror the compact exporter's FNV-1a over the descriptor and labels,
        # excluding measured CPU/cache costs and any refusal diagnostics.
        cost = spec.find(b' cpu=')
        if cost < 0:
            cost = spec.find(b' cache loaded=')
        if cost >= 0:
            spec = spec[:cost]
        label_end = len(label)
        for marker in re.finditer(rb'(?= \| )', label):
            label_end = marker.start()
            if label[label_end:].startswith(b' | refused '):
                break
        label = label[:label_end]
        signature = 14695981039346656037
        for byte in spec + separator + label:
            signature = (signature ^ byte) * 1099511628211 & 0xffffffffffffffff
        position, *expected = journal[len(records)][:7]
        if [stamp * 1000, thread, main, duration, ok, f'{signature:016x}'] != expected:
            raise ValueError(f'Raw pipeline descriptor does not match compact journal row {position}')
        records.append((position, f'{signature:016x}', (spec + separator + label).decode('utf-8', 'replace')))
    if len(records) != len(journal):
        raise ValueError('Raw and compact pipeline journals contain different record counts')
    return records


def overlap(a, b, left, right):
    return max(0, min(b, right) - max(a, left))


def covered_duration(intervals, left, right):
    covered = 0
    end = left
    for start, stop in sorted(intervals):
        start = max(end, start)
        stop = min(right, stop)
        if stop > start:
            covered += stop - start
            end = stop
    return covered


def correlate(logs, trace_events, rows, actions=ACTIONS):
    trace_text = '\n'.join(logs)
    marked = marked_windows(logs)
    positions = {gesture.name: gesture.touch_position for gesture in (*GESTURES, *SEARCH_REPEATS)}
    frames = sorted((done, swap) for swap, (_, shown, done) in unique_events(STAGED_FRAME, trace_text).items()
                    if 0 < shown <= done)
    submitted = unique_events(SUBMIT, trace_text)
    commands = [row for row in trace_events if row[0] == 1 and 0 < row[2] <= row[3] <= row[5]]
    summary = []
    detail = []
    for action in actions:
        touches = {t for x, y, t in numeric_events(TOUCH, marked.get(action, [])) if (x, y) == positions[action]}
        if len(touches) != 1:
            raise ValueError(f'Missing or ambiguous kernel touch for {action}')
        start = touches.pop()
        window = [(done, swap) for done, swap in frames if start <= done <= start + 1_000_000]
        gaps = [(after - before, swap, before, after) for (before, previous), (after, swap) in zip(window, window[1:])
                if swap == previous + 1]
        if not gaps:
            raise ValueError(f'No consecutive display swaps sampled for {action}')
        gap, swap, left, right = max(gaps)
        submit = submitted.get(swap, (None,))[0]
        if submit is not None and not left <= submit <= right:
            submit = None
        command = max((r for r in commands if left <= r[3] <= (submit if submit is not None else right)),
                      key=lambda r: r[3] - r[2], default=None)
        nearby = []
        gap_intervals = []
        command_intervals = []
        for entry in rows:
            _, stamp, thread, _, duration, *_ = entry
            possible = overlap(stamp, stamp + duration + 999, left, right)
            in_action = start <= stamp + duration + 999 and stamp <= start + 1_000_000
            if not in_action:
                continue
            # Uptime in the journal was truncated to milliseconds. The range
            # between the latest start and earliest end is certainly covered.
            interval = (stamp + 999, stamp + duration)
            certain = overlap(*interval, left, right)
            if certain:
                gap_intervals.append(interval)
            # The command record retains only the low 32 bits of its thread IDs.
            same_thread = command is not None and (thread & 0xffffffff) == command[10] == command[13]
            same_thread_overlap = (
                overlap(*interval, command[2], command[3]) if same_thread else 0
            )
            if same_thread_overlap:
                command_intervals.append(interval)
            nearby.append((possible, certain, same_thread_overlap))
            detail.append((action, *entry,
                           possible, certain, same_thread_overlap))
        summary.append((
            action, start, swap, gap, left, right, submit,
            command[1] if command else None,
            command[3] - command[2] if command else None,
            len(nearby), sum(p > 0 for p, _, _ in nearby), sum(c > 0 for _, c, _ in nearby),
            max((t for _, _, t in nearby), default=0),
            covered_duration(gap_intervals, left, right),
            covered_duration(command_intervals, command[2], command[3]) if command else 0,
        ))
    return summary, detail


def write_report(final_log, checkpoints, trace_events, byte_count, renderer_pid, prefix,
                 *, raw_journal=None, require_descriptors=False, actions=ACTIONS):
    verify_boot_snapshot(final_log, byte_count, renderer_pid)
    journal = read_journal(final_log, renderer_pid, trace_events)
    summary, detail = correlate([final_log, *checkpoints], trace_events, journal, actions)
    tables = (
        ('pipeline-actions', ('action', 'touch_us', 'swap', 'gap_us', 'gap_start_us', 'gap_end_us',
                              'swap_submit_us', 'nearby_command', 'command_create_to_commit_us', 'rows_in_first_second',
                              'possible_overlap_rows', 'guaranteed_overlap_rows', 'max_same_thread_command_overlap_us',
                              'gap_pipeline_coverage_us', 'command_thread_pipeline_coverage_us'), summary),
        ('pipeline-entries', ('action', *ENTRY_FIELDS, 'possible_gap_overlap_us', 'guaranteed_gap_overlap_us',
                              'same_thread_command_overlap_us'), detail),
        ('pipeline-journal', ENTRY_FIELDS, journal),
    )
    if raw_journal is not None:
        tables += (('pipeline-descriptors', ('row', 'descriptor', 'specification'),
                    read_descriptors(raw_journal, final_log, journal)),)
    elif require_descriptors:
        raise ValueError('Raw pipeline descriptors were not exported')
    for suffix, fields, rows in tables:
        output = prefix.with_name(f'{prefix.name}-{suffix}.tsv')
        with output.open('w', encoding='utf-8', newline='') as file:
            writer = csv.writer(file, delimiter='\t', lineterminator='\n')
            writer.writerow(fields)
            writer.writerows(rows)
    return len(journal)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace_export', type=Path)
    parser.add_argument('prefix', type=Path)
    parser.add_argument('final_log', type=Path)
    parser.add_argument('checkpoints', type=Path, nargs='*')
    parser.add_argument('--require-descriptors', action='store_true')
    parser.add_argument('--repeat-search', action='store_true')
    args = parser.parse_args()
    log, *checkpoints = [file.read_bytes().decode('utf-8', errors='replace').replace('\0', '\n')
                         for file in [args.final_log, *args.checkpoints]]
    actions = SEARCH_ACTIONS if args.repeat_search else ACTIONS
    try:
        events, size, pid, raw_journal = read_trace_bundle(args.trace_export)
        count = write_report(log, checkpoints, events, size, pid, args.prefix,
                             raw_journal=raw_journal, require_descriptors=args.require_descriptors, actions=actions)
    except ValueError as failure:
        parser.exit(2, f'{failure}\n')
    print(f'PIPELINE_JOURNAL_VERIFIED pid={pid} rows={count} actions={len(actions)}')


if __name__ == '__main__':
    main()
