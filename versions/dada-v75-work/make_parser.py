from pathlib import Path
s=Path('F:/dada-v74-out/parse-v74-log.py').read_text()
s=s.replace("def parse(texts, start=0, end=None):",r"""EXTRA={
 'sync':'us waits checks slow refused stale peak_us total_us retry_park',
 'polls':'us probe_expired short_expired retry_expired recheck reject',
 'dispatch':'us n prime perf hint perf_only both_hot',
 'spans':'us n b0 b1 b2 b3 b4 b5 b6 make_us',
 'scan75':'us flips repeat same_at_ack timeout panel_busy tracking',
}
FIELDS.update(EXTRA)
def parse(texts, start=0, end=None):
    texts=list(texts)
    if start<0 or (end is not None and end<start):raise ValueError('Invalid time range')""")
s=s.replace("        pattern=re.compile", """        if kind in EXTRA:prefix='v75 '+('scan' if kind=='scan75' else kind)+' '
        pattern=re.compile""")
s=s.replace("                if d['us'] in data", """                if ((kind=='dispatch' and (not d['n'] or d['perf_only']+d['both_hot']>d['n'])) or
                    (kind=='scan75' and (d['tracking']>1 or max(d['repeat'],d['same_at_ack'])>d['flips'])) or
                    (kind=='sync' and (d['checks']<d['waits'] or d['slow']>d['waits'] or d['peak_us']>d['total_us'])) or
                    (kind=='spans' and sum(d['b'+str(i)] for i in range(7))!=d['n'])):
                    markers+=1
                    continue
                if d['us'] in data""")
s=s.replace("        elif kind=='scan':", """        elif kind in ('scan','scan75'):""")
s=s.replace("        else:\n            n=total('frames')", """        elif kind=='dispatch':
            n=total('n')
            cumulative=('prime','perf','hint')
            if any(a[k]>b[k] for k in cumulative for a,b in zip(rows,rows[1:])):raise ValueError('Counter reset, check boot boundaries')
            summary.update(samples=n,perf_only=total('perf_only'),both_hot=total('both_hot'),
                           delta_between_first_last={k:rows[-1][k]-rows[0][k] for k in cumulative} if len(rows)>1 else None)
        elif kind=='spans':
            summary.update(samples=total('n'),make_us=total('make_us'),buckets_us_lt_100_250_500_1000_2000_4000_rest=[total('b'+str(i)) for i in range(7)])
        elif kind in ('sync','polls'):
            summary.update({k:peak(k) if k=='peak_us' else total(k) for k in names.split()[1:]})
        else:
            n=total('frames')""")
s=s.replace("    return result\n",r"""    # PID spans have their own sample clock. Skip snapshots ending mid-line.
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
""").replace('(?:v74 (?:panel busy=', '(?:v75 (?:DAG |producer blocked )|v74 (?:panel busy=').replace('No complete v73/v74','No complete v73/v74/v75')
Path('parse75.py').write_text(s)
