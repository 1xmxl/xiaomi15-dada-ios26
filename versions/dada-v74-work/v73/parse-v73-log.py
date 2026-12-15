"""Summarize one boot, including overlapping xnuloader log snapshots."""
from pathlib import Path
import re, json, argparse
FIELDS={'cpu':'us n cap0 cap1 top0 top1 mem heavy gpu gcap temp10',
        'gpu':'us sub bo cmd waits wait_us flush_us timeout prep',
        'frame':'us frames avg_us peak_us late lost stale shown'}
def parse(texts, start=0, end=None):
    result={}
    for kind,names in FIELDS.items():
        prefix='v73 '+kind+' '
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
        else:
            n=total('frames')
            summary.update(frames=n,peak_wait_us=peak('peak_us'),mean_wait_us=round(sum(d['avg_us']*d['frames'] for d in rows)/n,2) if n else None,
                           **{k:total(k) for k in ('late','lost','stale','shown')})
    return result
if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('logs',type=Path,nargs='+')
    cli.add_argument('--start-us',type=int,default=0)
    cli.add_argument('--end-us',type=int)
    args=cli.parse_args()
    result=parse([p.read_bytes().decode('utf-8','replace') for p in args.logs],args.start_us,args.end_us)
    print(json.dumps(result,indent=2))
    if not any(r['windows'] for r in result.values()):cli.error('No complete v73 windows in this interval.')
