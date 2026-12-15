from pathlib import Path
out=Path('F:/dada-v76-out')
w=Path('F:/dada-v76-work')
pp=out/'parse-v76-log.py'
p=Path('F:/dada-v75-work/parse75.py').read_text()
p=p.replace('stitched library: |','stitched library: |unresolved function constants|unresolved visible function reference|').replace("v73/v74/v75 windows","v73/v74/v75-format windows")
p=p.replace("def diagnostics(texts):",r'''def timeline(texts):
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

def diagnostics(texts):''')
pp.write_text(p)
q=Path('capture-final.py').read_text().replace('("summary",helpers["parse"](texts))','("summary",helpers["parse"](texts)),("timeline",helpers["timeline"](texts))')
(out/'capture-v76.py').write_text(q)
