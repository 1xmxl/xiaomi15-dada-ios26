from pathlib import Path
out=Path('F:/dada-v76-out')
p=out/'parse-v76-log.py'
s=p.read_text()
extra=r'''def benchmark_processes(texts,summary):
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

'''
if 'def benchmark_processes' not in s:p.write_text(s.replace('def diagnostics(texts):',extra+'def diagnostics(texts):'))
q=out/'capture-v76.py'
s=q.read_text()
s=s.replace('    for name,data in [("events",helpers["diagnostics"](texts)),("summary",helpers["parse"](texts)),("timeline",helpers["timeline"](texts))]:','''    summary=helpers["parse"](texts)
    result={"events":helpers["diagnostics"](texts),"summary":summary,"timeline":helpers["timeline"](texts),
            "benchmarks":helpers["benchmark_processes"](texts,summary)}
    for name,data in result.items():''')
q.write_text(s)
