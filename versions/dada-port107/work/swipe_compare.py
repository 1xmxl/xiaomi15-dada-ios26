"""Compare a single 11-swipe series per boot. Times are display events, not touch-to-photon."""
from pathlib import Path
import csv, re, statistics, sys
def read(path):
    log=Path(path).read_bytes().decode('utf8','ignore')
    first={int(p):int(t) for p,t in re.findall(r'uifirst: pass=(\d+) us=(\d+)',log)}
    delta={int(p):[int(i) for i in rest] for p,*rest in re.findall(
        r'uidelta: pass=(\d+) n=(\d+) >12=(\d+) >18=(\d+) >26=(\d+) max=(\d+)',log)}
    if 'uibench: done' not in log or set(first)!=set(delta) or set(first)!=set(range(1,12)):
        raise ValueError(f'incomplete replay {path}: {len(first)} starts, {len(delta)} intervals')
    return [[p, first[p], *delta[p]] for p in sorted(first)]
if __name__=='__main__':
    runs=[(tag,read(f)) for tag,f in zip(('V104a','V104b'),sys.argv[1:])]
    out=csv.writer(sys.stdout,lineterminator='\n')
    out.writerow(['build','swipe','first_swap_us','intervals','gt12ms','gt18ms','gt26ms','max_gap_us'])
    for tag,rows in runs:
        for row in rows: out.writerow([tag,*row])
        print(tag,'first median us',statistics.median(r[1] for r in rows),
              'max gap us',max(r[-1] for r in rows),'intervals, >12, >18, >26',
              [sum(r[k] for r in rows) for k in range(2,6)],file=sys.stderr)

