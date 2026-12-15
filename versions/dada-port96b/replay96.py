import csv, subprocess as sp
from pathlib import Path as P
rows=list(csv.DictReader(P('sensors.csv').read_text().splitlines()))
points=[tuple(round(10*float(r[k])) for k in ('p','x')) for r in rows]
assert len(rows)==426 and [tuple(map(int,l.split())) for l in P('samples').read_text().splitlines()]==points
ts=[round(1000*float(r['t'])) for r in rows]
assert all(b>a for a,b in zip(ts,ts[1:]))
raw=P('host96.c').read_text()
assert P('policy96.inc').read_text() in raw
s=raw.replace('assert(n==426);','assert(n>0);').replace('plus[d]+=diff>0;', 'assert(diff>=0);plus[d]+=diff>0;')
P('timing96.c').write_text(s)
sp.run(['clang-21','-O2','timing96.c','-o','timing96'],check=True)
for mode in ['original','hold','linear']:
 p=points
 if mode!='original':
  p=[];i=0
  for t in range(ts[0],ts[-1]+1,100):
   while i+1<len(ts) and ts[i+1]<=t:i+=1
   v=points[i]
   if mode=='linear' and i+1<len(ts):
    a=(t-ts[i])/(ts[i+1]-ts[i])
    v=tuple(round(x+a*(y-x)) for x,y in zip(v,points[i+1]))
   p.append(v)
 res=sp.run(['./timing96'],text=True,input=''.join('%s %s\n'%v for v in p),check=True,capture_output=True)
 print(mode, *res.stdout.splitlines()[-2:],sep='\n')
