from pathlib import Path
import re
import sys
from statistics import mean,median

def extract(label):
    lines = {}
    for path in sorted((Path("work")/label).glob("t*.log"),key=lambda x:int(x.stem[1:])):
        log = path.read_bytes().decode("utf8", "ignore")
        for kind, pat in [
            ('uibench',r'pass=(\d+) ms=(\d+) frames=(\d+) wait_us=(\d+) perf=(\d+) prime=(\d+) gpu=(\d+) busy=(\d+)'),
            ('uidelta',r'pass=(\d+) n=(\d+) >12=(\d+) >18=(\d+) >26=(\d+) max=(\d+)'),
            ('uifirst',r'pass=(\d+) us=(\d+)')]:
            for row in re.findall(kind+': '+pat,log):
                n,*data=map(int,row)
                lines.setdefault(n,{})[kind]=data
    return lines

def summary(label,lines):
    a=[v['uibench'] for v in lines.values() if 'uibench' in v]
    b=[v['uidelta'] for v in lines.values() if 'uidelta' in v]
    c=[v['uifirst'][0] for v in lines.values() if 'uifirst' in v]
    if not a or not b:return
    s,f,w,p,q,g,h=map(sum,zip(*a))
    frames,twelve,eighteen,slow,_=map(sum,zip(*b))
    print(f'{label} n={len(a)} fps={1000*f/s:.2f} GPU_wait={w/f:.0f}us clk={g/len(a):.0f}MHz >12/18/26={twelve}/{eighteen}/{slow} of {frames} worst={max(x[-1] for x in b)/1000:.1f}ms',
          f'first={median(c)/1000:.1f}/{mean(c)/1000:.1f}/{max(c)/1000:.1f}ms' if c else '')

if __name__=='__main__':
    for label in sys.argv[1:]:
        lines=extract(label)
        summary(label,lines)
        if len(lines)>32:
            for k in range(0,max(lines),32):
                summary(f'round {k//32+1}',{n:v for n,v in lines.items() if k<n<=k+32})
        elif len(lines)>24:
            for k in [False,True]:
                summary('idle' if k else 'fast',{n:v for n,v in lines.items() if (n>16)==k})
