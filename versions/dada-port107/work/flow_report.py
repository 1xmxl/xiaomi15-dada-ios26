"""Collect only flow milestones and timing counters from a single boot."""
import csv
import re
import sys
from pathlib import Path

EVENT = re.compile(r'flow104c step=(\d+) ([a-z-]+) t=(\d+) state=(\d+)')
FIRST = re.compile(r'uifirst: pass=(\d+) us=(\d+)')
DELTA = re.compile(r'uidelta: pass=(\d+) n=(\d+) >12=(\d+) >18=(\d+) >26=(\d+) max=(\d+)')
SCROLL = re.compile(r'scroll105 pass=(\d+) cb=(\d+) first=(\d+) gap=(\d+) work=(\d+) visible=(\d+) begin=(\d+) delegate=(\d+)(?: library=(\d+))?(?: will=(\d+))?')
HEADER = ('step action elapsed_ms camera_streaming first_swap_us intervals gt12ms gt18ms gt26ms '
          'max_gap_us callbacks first_scroll_us scroll_gap_us scroll_work_us visible_us '
          'begin_us delegate_us library_us will_update_us sample_status').split()
PAIRS = 'desktop-left desktop-right desktop-left desktop-right'
ORDER = re.compile(r'start (?:wake )?home-swipe (?:(?:wake )?home-swipe )?home-ready ' +
                   PAIRS + r' (?:camera-page-left )?camera-tap camera-streaming camera-home '
                   r'camera-stopped-home (?:settings-page-right )?settings-tap settings-front '
                   r'settings-left settings-right settings-home desktop-returned ' + PAIRS + ' done')


def shutdown_seen(log):
    start = log.rfind(' camera-home t=')
    end = log.find(' camera-stopped-home t=', start)
    span = log[start:end] if start >= 0 and end > start else ''
    return 'camera pipeline powered down' in span and 'stream: stop' in span


def records(pattern, log):
    rows = {}
    for step, *data in pattern.findall(log):
        if int(step) in rows:
            raise ValueError('Duplicate measurement at step '+step)
        rows[int(step)] = data
    return rows


def analyze(log, trace=False):
    events = EVENT.findall(log)
    if not ORDER.fullmatch(' '.join(e[1] for e in events)):
        raise ValueError('Incomplete, repeated or out-of-order UI flow')
    if not shutdown_seen(log):
        raise ValueError('Missing camera power-down or stream stop after camera-home')
    first, delta, scroll = (records(pattern, log) for pattern in (FIRST, DELTA, SCROLL))
    trace = trace or bool(scroll)
    base = last = int(events[0][2])
    step = 0
    rows = []
    for p, action, t, flags in events:
        gesture = action.endswith(('-left','-right','-tap','-swipe','-home')) and action != 'camera-stopped-home'
        step += int(gesture)
        state = int(flags)
        if int(p) != step or int(t) < last:
            raise ValueError('Wrong step or clock at '+action)
        last = int(t)
        expected = {'start': (1,9,17,25), 'wake': (25,), 'camera-streaming': (19,),
                    'camera-home': (19,)}.get(action, (17,))
        if state not in expected:
            raise ValueError('Unexpected state at '+action)
        a, b, c = [''], ['']*5, ['']*9
        missing = []
        if gesture:
            a, b = first.get(step,a), delta.get(step,b)
            if not a[0]:
                missing.append('first')
            if not b[0] or int(b[0]) == 0:
                missing.append('intervals')
            if action.startswith('desktop-') or '-page-' in action:
                c = scroll.get(step,c)
                if trace and (not c[0] or not int(c[0])):
                    missing.append('scroll')
        status = ('missing-'+'+'.join(missing) if missing else 'ok') if gesture else ''
        rows.append([step, action, last-base, (state>>1)&1, *a, *b, *c, status])
    return rows


GROWTH = re.compile(r'gpu2-turnip\[([a-zA-Z0-9_.-]+) (\d+)\] #(\d+):\s*'
                    r'(?:\|\s*pvtmem: (\d+)|BoAlloc (\d+) bytes: (0x[0-9a-fA-F]+))')

def growth_report(log, out):
    """Keep allocation attempts separate from live memory snapshots."""
    writer = csv.writer(out,lineterminator='\n')
    writer.writerow('line process pid event_id event bytes error'.split())
    for line_no,line in enumerate(log.splitlines(),1):
        for match in GROWTH.finditer(line):
            name,pid,seq,size,failed,code = match.groups()
            writer.writerow([line_no,name,pid,seq,'pvtmem-request' if size else 'bo-failure',
                             size or failed,code or ''])

def memory_report(log, out):
    """One boot log only. Missing group details in older builds stay blank."""
    ram = re.search(r'\bmemory (\d+) MB, page size', log)
    writer = csv.writer(out,lineterminator='\n')
    writer.writerow('line ram_mib process pid buffers_mib large_mib large_count local_kib surface_kib kept_kib retiring_kib groups_kib_count_mapreq_fence_flags ungrouped'.split())
    row = None
    for line_no,line in enumerate(log.splitlines(),1):
        owner = re.search(r'gpu-owner: ([a-zA-Z0-9_.-]+)\[(\d+)\] (\d+) MB in \d+ buffers, max=\d+ KB, >=32MB: (\d+) MB in (\d+)',line)
        if owner or 'memory-gpu:' in line:
            if row: writer.writerow(row)
            row = [line_no,ram[1] if ram else '',*owner.groups(),'','','','','',''] if owner else None
        elif row:
            detail = re.search(r'gpu-kb: pid=(\d+) local=(\d+) surface=(\d+) host=\d+ kept=(\d+) retiring=(\d+)',line)
            group = re.search(r'gpu-large: pid=(\d+) kb=(\d+) flags=([0-9a-f]+) n=(\d+) mapreq=(\d+) fence=(\d+)',line)
            skipped = re.search(r'gpu-large: pid=(\d+) ungrouped=(\d+)',line)
            if detail and detail[1]==row[3]: row[7:11]=detail.groups()[1:]
            if group and group[1]==row[3]:
                row[11]+= (' ' if row[11] else '') + '/'.join(group[i] for i in (2,4,5,6,3))
            if skipped and skipped[1]==row[3]: row[12]=skipped[2]
    if row: writer.writerow(row)

def ring_report(log, out):
    """Only report driver evidence. A requested boot option is not activation."""
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow('line event triggered completed faults switch_avg_us switch_max_us desktop app '
                    'waits budget_ms fullscreen_ms fullscreen_waits fullscreen_timeouts skipped wait_avg_us'.split())
    switches = re.compile(r'preemption, 10 s: (\d+) triggered, (\d+) completed, (\d+) faulted; '
                          r'a switch took (\d+) us on average, (\d+) at most; '
                          r'submissions (\d+) to ring 0, (\d+) to ring 1')
    sync = re.compile(r'(\d+) Ring-0 compositor submits synced Ring-1 surfaces '
                      r'\(ms=(\d+) fs_ms=(\d+) fs=(\d+)/(\d+) skipped=(\d+)\), (\d+) us each')
    found = False
    for n, line in enumerate(log.splitlines(), 1):
        data = [''] * 14
        if 'TWO RINGS, PREEMPTION ON:' in line:
            event = 'enabled'
        elif 'preemption:' in line and 'one ring, as before' in line:
            event = 'fallback'
        elif 'PREEMPTION FAULTED:' in line:
            event = 'fault'
        elif match := switches.search(line):
            event = 'fault' if 'FAULTED: no more switches' in line else 'switch-window'
            data[:7] = match.groups()
        elif match := sync.search(line):
            event = 'sync-window'
            data[7:] = match.groups()
        else:
            continue
        writer.writerow([n,event,*data])
        found = True
    if not found:
        writer.writerow(['','unknown',*['']*14])

def report(log, out, trace=False):
    rows = analyze(log, trace)
    writer = csv.writer(out,lineterminator='\n')
    writer.writerows([HEADER,*rows])
    incomplete = [str(r[0]) for r in rows if r[-1].startswith('missing-')]
    if incomplete:
        raise ValueError('Missing timing samples at steps '+', '.join(incomplete))


if __name__ == '__main__':
    try:
        log=Path(sys.argv[1]).read_bytes().decode('utf8','ignore')
        if '--growth' in sys.argv: growth_report(log,sys.stdout)
        elif '--memory' in sys.argv: memory_report(log,sys.stdout)
        elif '--rings' in sys.argv: ring_report(log,sys.stdout)
        else: report(log,sys.stdout,'--trace' in sys.argv)
    except ValueError as error:
        raise SystemExit(str(error))

