"""Summarize one boot, including overlapping xnuloader log snapshots."""
from pathlib import Path
import re, json, argparse
FIELDS={'cpu':'us n cap0 cap1 top0 top1 mem heavy gpu gcap temp10',
        'gpu':'us sub bo cmd waits wait_us flush_us timeout prep',
        'submit':'us lookups probes hits timed work_us take_us',
        'scan':'us flips repeat guards expired timeout panel_busy tracking',
        'frame':'us frames avg_us peak_us late lost stale shown'}
EXTRA={
 'fence':'us first_short first_long retry_short retry_long',
 'sync':'us waits checks slow refused stale peak_us total_us retry_park',
 'polls':'us probe_expired short_expired retry_expired recheck reject',
 'dispatch':'us n prime perf hint perf_only both_hot',
 'spans':'us n b0 b1 b2 b3 b4 b5 b6 make_us',
 'scan75':'us flips repeat same_at_ack timeout panel_busy tracking',
}
FIELDS.update(EXTRA)
def parse(texts, start=0, end=None):
    texts=list(texts)
    if start<0 or (end is not None and end<start):raise ValueError('Invalid time range')
    result={}
    for kind,names in FIELDS.items():
        prefix=('v74 ' if kind in ('scan','submit') else 'v73 ')+kind+' '
        if kind in EXTRA:prefix='v75 '+('scan' if kind=='scan75' else kind)+' '
        if kind=='fence':prefix='v80 fence '
        pattern=re.compile(prefix+' '.join(k+'=(?P<'+k+r'>-?\d+)' for k in names.split())+r'(?=\s|\x00|$)')
        data={}
        count=malformed=0
        for s in texts:
            markers=s.count(prefix)
            for m in pattern.finditer(s):
                markers-=1
                d={k:int(v) for k,v in m.groupdict().items()}
                if d['us']<start or (end is not None and d['us']>end):continue
                if any(v<0 for k,v in d.items() if k!='temp10') or (kind=='cpu' and (d['n']<=0 or d['gpu']>1000 or any(d[k]>d['n'] for k in ['cap0','cap1','top0','top1','heavy','gcap']))):
                    markers+=1
                    continue
                if ((kind=='dispatch' and (not d['n'] or d['perf_only']+d['both_hot']>d['n'])) or
                    (kind=='scan75' and (d['tracking']>1 or max(d['repeat'],d['same_at_ack'])>d['flips'])) or
                    (kind=='sync' and (d['checks']<d['waits'] or d['slow']>d['waits'] or d['peak_us']>d['total_us'])) or
                    (kind=='spans' and sum(d['b'+str(i)] for i in range(7))!=d['n'])):
                    markers+=1
                    continue
                if d['us'] in data and data[d['us']]!=d:raise ValueError('Conflicting timestamps. Use logs from one boot only.')
                data[d['us']]=d
                count+=1
            malformed+=markers
        rows=[data[t] for t in sorted(data)]
        summary=result[kind]=dict(windows=len(rows),duplicate_windows=count-len(rows),invalid_or_partial=malformed)
        if not rows:continue
        summary.update(first_us=rows[0]['us'],last_us=rows[-1]['us'])
        def total(key):return sum(d[key] for d in rows)
        def peak(key):return max(d[key] for d in rows)
        if kind=='cpu':
            n=total('n')
            summary.update(samples=n,peak_sensor_C=max((d['temp10']/10 for d in rows if -500<=d['temp10']<=1600),default=None),
                           gpu_busy_pct=round(sum(d['n']*d['gpu'] for d in rows)/n/10,2),native_mem_windows=total('mem'))
            for k in ('cap0','cap1','top0','top1','heavy','gcap'):summary[k+'_pct']=round(100*total(k)/n,2)
        elif kind=='gpu':
            summary.update(submissions=total('sub'),max_bo=peak('bo'),max_commands=peak('cmd'),waits=total('waits'),
                           wait_sum_us=total('wait_us'),flush_sum_us=total('flush_us'),timed_out=total('timeout'),prep_busy=total('prep'))
        elif kind=='submit':
            n=total('lookups')
            summary.update(lookups=n,probes=total('probes'),hits=total('hits'),timed=total('timed'),
                           probes_per_lookup=round(total('probes')/n,3) if n else None,
                           gpu_work_us=total('work_us'),surface_import_us=total('take_us'))
        elif kind in ('scan','scan75'):
            # All scan counters are cumulative and sampled every 600 zero-copy flips.
            summary['latest_since_boot']={k:v for k,v in rows[-1].items() if k!='us'}
        elif kind=='dispatch':
            n=total('n')
            cumulative=('prime','perf','hint')
            if any(a[k]>b[k] for k in cumulative for a,b in zip(rows,rows[1:])):raise ValueError('Counter reset, check boot boundaries')
            summary.update(samples=n,perf_only=total('perf_only'),both_hot=total('both_hot'),
                           delta_between_first_last={k:rows[-1][k]-rows[0][k] for k in cumulative} if len(rows)>1 else None)
        elif kind=='spans':
            summary.update(samples=total('n'),make_us=total('make_us'),buckets_us_lt_100_250_500_1000_2000_4000_rest=[total('b'+str(i)) for i in range(7)])
        elif kind in ('sync','polls','fence'):
            summary.update({k:peak(k) if k=='peak_us' else total(k) for k in names.split()[1:]})
        else:
            n=total('frames')
            summary.update(frames=n,peak_wait_us=peak('peak_us'),mean_wait_us=round(sum(d['avg_us']*d['frames'] for d in rows)/n,2) if n else None,
                           **{k:total(k) for k in ('late','lost','stale','shown')})
    # PID spans have their own sample clock. Skip snapshots ending mid-line.
    pidrows={}
    pp=re.compile(r'v75 bypid us=(\d+)((?: pid -?\d+ \d+ ms/\d+)+)(?=\r?\n|\x00)')
    hits=bad=0
    for text in texts:
        bad+=text.count('v75 bypid ')
        for m in pp.finditer(text):
            bad-=1
            at=int(m[1])
            if at<start or (end is not None and at>end):continue
            row=[tuple(map(int,t)) for t in re.findall(r' pid (-?\d+) (\d+) ms/(\d+)',m[2])]
            if at in pidrows and pidrows[at]!=row:raise ValueError('Conflicting PID windows')
            pidrows[at]=row
            hits+=1
    pids={}
    for at in sorted(pidrows):
        for pid,ms,n in pidrows[at]:
            d=pids.setdefault(str(pid),dict(span_ms=0,count=0))
            d['span_ms']+=ms
            d['count']+=n
    result['bypid']=dict(windows=len(pidrows),duplicate_windows=hits-len(pidrows),invalid_or_partial=bad,processes=pids)
    return result
def timeline(texts):
    """Report requested operating points and observed load, one row per clock interval."""
    bytime={}
    for s in texts:
        for part in s.split('v73 cpu us=')[1:]:
            a=re.match(r'(\d+) n=(\d+) cap0=(\d+) cap1=(\d+) top0=(\d+) top1=(\d+) mem=(\d+) heavy=(\d+) gpu=(\d+) gcap=(\d+) temp10=(-?\d+)(?=\s|\x00|$)',part)
            if not a:continue
            row=dict(zip('us n cap0 cap1 top0 top1 mem heavy gpu gcap temp10'.split(),map(int,a.groups())))
            if not row['n'] or row['gpu']>1000:continue
            text=part[:1250]
            freq=re.search(r'governor: cpu (\d+) kHz .*?prime (\d+) kHz .*?GPU (\d+) MHz \(cap (\d+) MHz, busiest (\d+)%, (\d+) queued, (\d+) hardware samples\)',text)
            if freq:
                # The log ring may truncate the end of governor's line, including its timestamp.
                stamp=re.search(r' at_us=(\d+)(?=\s|\x00|$)',text[freq.end():].split('\n',1)[0])
                if stamp and int(stamp[1])!=row['us']:continue
                row.update(zip('requested_perf_khz requested_prime_khz requested_gpu_mhz cap_gpu_mhz peak_gpu_pct queued hardware_samples'.split(),map(int,freq.groups()[:7])))
                util=re.search(r'over 2 s: ((?:\d+ ){6}\d+)(?=\r|\n|\x00)',text[freq.end():])
                if util:
                    cores=list(map(int,util[1].split()))
                    if max(cores)<=100:row['cores']=cores
            saved=bytime.setdefault(row['us'],{})
            if any(k in saved and saved[k]!=v for k,v in row.items()):
                raise ValueError("Inconsistent CPU samples. Use one boot per directory.")
            saved.update(row)
    for s in texts:
        for m in re.finditer(r'v75 dispatch us=(\d+) n=(\d+) prime=(\d+) perf=(\d+) hint=(\d+) perf_only=(\d+) both_hot=(\d+)(?=\s|\x00|$)',s):
            t,n,prime,perf,hint,perf_only,both_hot=map(int,m.groups())
            if t in bytime and n==bytime[t]['n'] and perf_only+both_hot<=n:
                bytime[t].update(prime_choices=prime,perf_choices=perf,hint_override=hint,perf_only=perf_only,both_hot=both_hot)
    return [bytime[k] for k in sorted(bytime)]

def benchmark_processes(texts,summary):
    """Observed Geekbench process names plus GPU samples where the kernel logged their PIDs."""
    names={}
    for s in texts:
        for pat in [r'gpu2-(?:turnip|rwtime)\[Geekbench ([56]) (\d+)\]',r'(?:Successfully spawned |hakios: crash )Geekbench ([56])\[(\d+)\]']:
            for ver,pid in re.findall(pat,s):
                names.setdefault(pid,set()).add('Geekbench '+ver)
    procs=summary['bypid']['processes']
    rows={}
    for pid,observed in names.items():
        rows[pid]=dict(names=sorted(observed),gpu_span=procs.get(pid) if len(observed)==1 else None)
    rows['notes']='GPU spans are approximate and may include preemption. A missing record is unknown. Use one boot only.'
    return rows

def diagnostics(texts):
    # Keep this separate from the time-filtered windows. Crash records may have no clock.
    seen=set()
    for t in texts:
        for line in t.splitlines():
            m=re.search(r'hakios: crash Geekbench [56]\[\d+\] signal \d+ pc [a-fA-F0-9]+.*? far [a-fA-F0-9]+|(?:v79 (?:DAG |scan changed=)|v77 (?:missing swap=|surface reuse waits=)|v75 (?:DAG |hold swap=|producer blocked )|v74 (?:panel busy=|sameframe count=|retire retries=|DAG )|v73 gemfail us=|missing NBFunction (?:libraryData|bitCodeOffset|bitCodeFileSize)|stitched library: |unresolved function constants|unresolved visible function reference|MiniIOMobileFramebuffer: swap \d+: the GPU is not done|ddpu: waiting for a scanout flip timed out|RedwoodGPU: pid \d+ gemNew rejected size)[^\r\n\x00]{0,135}',line)
            if m:seen.add(m[0])
    return sorted(seen)
if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('logs',type=Path,nargs='+')
    cli.add_argument('--start-us',type=int,default=0)
    cli.add_argument('--end-us',type=int)
    args=cli.parse_args()
    result=parse([p.read_bytes().decode('utf-8','replace') for p in args.logs],args.start_us,args.end_us)
    print(json.dumps(result,indent=2))
    if not any(r['windows'] for r in result.values()):cli.error('No complete v73-v80 windows in this interval.')
