"""Break down measured search-open gaps without assuming the nearby command owns the swap."""
import argparse
import csv
from pathlib import Path
import re
import sys

from interaction_replay import GESTURES
from summarize_interactions import (
    CPU, INPUT_HANDOFF, OBSERVE_US, SPAWN, TOUCH, TRANSITION_US, VSYNC, marked_windows, numeric_events,
)
from summarize_pipeline_journal import APP_LAUNCH_ACTIONS, correlate, covered_duration, overlap, read_journal
from summarize_render_trace import STAGED_FRAME, SUBMIT, SWAP_BEGIN, read_trace_bundle, unique_events, verify_boot_snapshot


SWAP_CPU = {
    phase: re.compile(rf"tl: swapcpu {phase} (\d+) at (\d+) pid (\d+) tid (\d+) cpu (\d+)\b")
    for phase in ("begin", "submit")
}


def reconcile_swap_cpu(begin_record, submit_record, begin, submit):
    if begin_record is None or submit_record is None:
        return "missing", None, None
    start, pid, tid, start_cpu = begin_record
    end, end_pid, end_tid, end_cpu = submit_record
    if (start, end) != (begin, submit) or end <= start:
        return "different-timestamps", None, None
    if not pid or not tid or (pid, tid) != (end_pid, end_tid):
        return "different-threads", None, None
    cpu_delta = end_cpu - start_cpu
    wall_delta = end - start
    if not 0 <= cpu_delta <= wall_delta:
        return "invalid-counters", None, None
    return "matched", cpu_delta, wall_delta - cpu_delta


def first_settings_swaps(log, windows, journal):
    frames = sorted((done, swap) for swap, (_, shown, done) in unique_events(STAGED_FRAME, log).items()
                    if 0 < shown <= done)
    submissions = unique_events(SUBMIT, log)
    begins = unique_events(SWAP_BEGIN, log)
    pipeline_intervals = [(stamp + 999, stamp + duration) for _, stamp, _, _, duration, *_ in journal]
    positions = {gesture.name: gesture.touch_position for gesture in GESTURES}
    observations = {}
    for action in APP_LAUNCH_ACTIONS:
        touches = {t for x, y, t in numeric_events(TOUCH, windows.get(action, ()))
                   if (x, y) == positions[action]}
        if len(touches) != 1:
            continue
        touch = touches.pop()
        first = next((frame for frame in frames if touch <= frame[0] <= touch + TRANSITION_US), None)
        if first is None:
            continue
        done, swap = first
        # Keep the first-second metric intact. Report the next swap even if it
        # crosses that cutoff, within the two-second observation window.
        following = next((frame for frame in frames if done < frame[0] <= touch + OBSERVE_US), None)
        gap = wait_for_begin = pre_submit = submit_to_done = pipeline_overlap = None
        if following is not None and following[1] == swap + 1:
            next_done, next_swap = following
            gap = next_done - done
            submit, = submissions.get(next_swap, (None,))
            begin, = begins.get(next_swap, (None,))
            if submit is not None and done <= submit <= next_done:
                pre_submit = submit - done
                submit_to_done = next_done - submit
                if begin is not None and done <= begin <= submit:
                    wait_for_begin = begin - done
                pipeline_overlap = covered_duration(pipeline_intervals, done, submit)
        observations[action] = (swap, done - touch, gap, wait_for_begin, pre_submit, submit_to_done,
                                pipeline_overlap)
    return observations


def sample_records(trace, log, actions, selected=None):
    events = set(trace)
    commands = sorted((r for r in events if r[0] == 1 and 0 < r[2] <= r[3] <= r[5]),
                      key=lambda r: r[2])
    frames = unique_events(STAGED_FRAME, log)
    swap_begin = unique_events(SWAP_BEGIN, log)
    swap_cpu = {phase: unique_events(rx, log) for phase, rx in SWAP_CPU.items()}
    inputs = {(int(a), int(b), int(c)) for a,b,c in INPUT_HANDOFF.findall(log)}
    vsync = {(int(due), int(sent), int(result, 0)) for _,due,sent,result in VSYNC.findall(log)}
    scans = {(int(a),int(b),int(us),back,spring,spot,crash)
             for a,b,us,back,spring,spot,crash in CPU.findall(log)}
    submissions = [r for r in events if r[0] == 8]
    callbacks = [r for r in commands if r[5] - r[3] > 0]
    waits = {kind: [(r[2], r[3], r[10]) for r in events if r[0] == kind and 0 < r[2] < r[3]]
             for kind in (2, 3)}

    for row in actions:
        action = row['action']
        search_open = action.startswith('SEARCH_') and not action.startswith('SEARCH_CLOSE_')
        if not (search_open if selected is None else action in selected):
            continue
        left,right,touch,swap = (int(row[k]) for k in ('gap_start_us','gap_end_us','touch_us','swap'))
        early = next((c for a,b,c in inputs if a==touch and a<=b<=c),None)
        if early is None:
            possible = sorted((a,b,c) for a,b,c in inputs if touch<=a<=touch+1000 and a<=b<=c)
            early = possible[0][2] if len(possible)==1 else None
        if not left < right or swap not in frames or frames[swap][-1] != right:
            raise ValueError(f'Display timeline disagrees with search action {action}')
        if swap-1 not in frames or frames[swap-1][-1] != left:
            raise ValueError(f'Missing preceding swap in {action}')
        submit = int(row['swap_submit_us']) if row['swap_submit_us'] else None
        if submit is not None and not left <= submit <= right:
            raise ValueError(f'Wrong submit timing in {action}')
        ceiling = right if submit is None else submit
        begin, = swap_begin.get(swap,(None,))
        if begin is not None and (submit is None or not 0 < begin <= submit):
            begin = None
        encoding = [(r[2],r[3]) for r in commands if r[2]<ceiling and r[3]>left]
        inflight = [(r[3],r[5]) for r in callbacks if r[3]<ceiling and r[5]>left]
        candidate_id = int(row['nearby_command']) if row['nearby_command'] else 0
        match = [r for r in commands if r[1]==candidate_id and left<=r[3]<=ceiling]
        nearby = match[0] if len(match)==1 else None
        candidate_cpu = ''
        if nearby and nearby[10]==nearby[13] and nearby[12]>=nearby[11]:
            candidate_cpu = nearby[12]-nearby[11]
        # A renderer wait in this interval might belong to a different frame.
        # The thread match below is to the nearby command, not to the swap.
        wait_totals = (None,) * 4
        if begin is not None:
            wait_totals = tuple(
                covered_duration([(start, end) for start, end, tid in waits[kind]
                                  if not match_thread or tid == nearby[13]], begin, submit)
                if waits[kind] and (not match_thread or (nearby and nearby[13])) else None
                for kind in (2, 3) for match_thread in (False, True)
            )
        relevant = sorted((overlap(a,b,left,right),-(b-a),a,b,scan,*cpu) for a,b,scan,*cpu in scans
                          if 0 < b-a <= 250000 and overlap(a,b,left,right)>0)
        process = relevant[-1] if relevant else (None,)*9
        ready,shown,_ = frames[swap]
        thread_time = reconcile_swap_cpu(swap_cpu["begin"].get(swap), swap_cpu["submit"].get(swap),
                                         begin, submit)
        yield (
            action,swap,touch,right-left,left-touch,
            early-touch if early is not None else None,
            ceiling-left if submit is not None else None,begin-left if begin is not None else None,
            submit-begin if submit is not None and begin is not None else None,
            right-submit if submit is not None else None,ready-submit if submit is not None and ready>=submit else None,
            right-shown if 0<shown<=right else None,
            sum(left<=sent<ceiling for _,sent,_ in vsync) if vsync else None,
            sum(left<=sent<ceiling and code!=0 for _,sent,code in vsync) if vsync else None,
            sum(left<=r[2]<ceiling for r in submissions) if submissions else None,
            covered_duration(encoding,left,ceiling),covered_duration(inflight,left,ceiling),
            candidate_id or None,candidate_cpu,nearby[5]-nearby[3] if nearby else None,
            nearby[5]-right if nearby else None,
            row['command_thread_pipeline_coverage_us'],
            process[0],-process[1] if process[1] is not None else None,
            *process[4:],
            *wait_totals,
            *thread_time,
        )


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prefix',type=Path)
    parser.add_argument('--app-launch', action='store_true', help='Correlate opening and leaving Settings')
    parser.add_argument('--expected-cache-entries', type=int, metavar='COUNT',
                        help='Verify the expected shader import in the paired Settings capture')
    args=parser.parse_args()
    prefix=args.prefix
    def sibling(tail):
        return prefix.with_name(prefix.name+tail)
    parts=[sibling('-final.log'),*sorted(prefix.parent.glob(prefix.name+'-checkpoint-ui*.log'))]
    logs=[p.read_bytes().decode('utf-8',errors='replace').replace('\0','\n') for p in parts]
    log='\n'.join(logs)
    if args.expected_cache_entries is not None:
        entries = args.expected_cache_entries
        expected = {(str(entries), str(entries))} if entries else set()
        imported = set(re.findall(r'\bvar\.pack: (\d+) of (\d+) files\b', log))
        if imported != expected:
            parser.exit(2, f'Unexpected shader cache import in {prefix}: {sorted(imported)}\n')
    events,size,pid,_=read_trace_bundle(sibling('-render.m2vexp'))
    unavailable = {}
    if args.app_launch:
        verify_boot_snapshot(logs[0], size, pid)
        journal = read_journal(logs[0], pid, events)
        windows = marked_windows(logs)
        preferences_pids = {
            action: ','.join(sorted({pid for window in windows.get(action, ())
                                      for program, pid in SPAWN.findall(window) if program == 'Preferences'}))
            for action in APP_LAUNCH_ACTIONS
        }
        rows = []
        for action in APP_LAUNCH_ACTIONS:
            try:
                summary, _ = correlate(logs, events, journal, (action,))
            except ValueError as error:
                unavailable[action] = str(error)
                continue
            name, touch, swap, _, left, right, submit, command, *rest = summary[0]
            rows.append(dict(action=name, touch_us=touch, swap=swap, gap_start_us=left,
                             gap_end_us=right, swap_submit_us=submit, nearby_command=command,
                             command_thread_pipeline_coverage_us=rest[-1]))
        selected=list(sample_records(events,log,rows,APP_LAUNCH_ACTIONS))
    else:
        with sibling('-pipeline-actions.tsv').open(encoding='utf-8-sig',newline='') as f:
            selected=list(sample_records(events,log,csv.DictReader(f,delimiter='\t')))
        if len(selected)!=6:
            raise ValueError('Expected six complete search-open windows')
    writer=csv.writer(sys.stdout,delimiter='\t',lineterminator='\n')
    fields=('action','swap','touch_us','gap_us','gap_start_from_touch_us','input_send_from_touch_us',
                     'pre_submit_gap_us','previous_done_to_swap_begin_us','swap_begin_to_submit_us',
                     'after_submit_us','submit_to_ready_us','shown_to_done_us','vsync_ticks','vsync_errors',
                     'renderer_gpu_submit_events','overlapping_command_encoding_union_us','overlapping_command_inflight_union_us',
                     'nearby_command','nearby_command_thread_cpu_us','nearby_command_commit_to_callback_us',
                     'nearby_command_callback_minus_frame_done_us','same_thread_pipeline_overlap_us',
                     'cpu_sample_overlap_us','cpu_sample_duration_us','cpu_scan_overhead_us',
                     'backboardd_cpu_sample_us','springboard_cpu_sample_us','spotlight_cpu_sample_us','reportcrash_cpu_sample_us',
                     'renderer_completion_wait_union_us','nearby_command_thread_completion_wait_us',
                     'renderer_schedule_wait_union_us','nearby_command_thread_schedule_wait_us',
                     'swap_thread_clock_status','swap_thread_cpu_us','swap_thread_elapsed_minus_cpu_us')
    if args.app_launch:
        first_fields = ('first_swap', 'first_swap_from_touch_us', 'first_swap_to_next_us',
                        'first_gap_to_swap_begin_us', 'first_gap_pre_submit_us', 'first_gap_after_submit_us',
                        'first_gap_pipeline_union_us')
        first_swaps = first_settings_swaps(log, windows, journal)
        writer.writerow((*fields, 'window_status', 'preferences_spawn_pids', *first_fields))
        by_action = {row[0]: row for row in selected}
        for action in APP_LAUNCH_ACTIONS:
            first = first_swaps.get(action, (None,) * len(first_fields))
            if action in by_action:
                writer.writerow((*by_action[action], 'matched', preferences_pids[action], *first))
            else:
                writer.writerow((action, *([None] * (len(fields) - 1)), unavailable[action],
                                 preferences_pids[action], *first))
    else:
        writer.writerow(fields)
        writer.writerows(selected)


if __name__=='__main__':
    main()

