import re,sys,json
from pathlib import Path
from statistics import mean
w=Path(__file__).resolve().parent
out=w.parents[1]/'outputs'
d=out/'logs-v73-20261212-160245'
records={}
events={}
for file in sorted(d.glob('*.log')):
 s=file.read_bytes().decode('utf8','replace')
 for line in s.splitlines():
  if re.search(r'(?i)geekbench.*(?:state: running|exited|signal:|killed|crash)|panic\(cpu|gemNew rejected size|GPU fault|GPU hang|ring is full|jetsam.*[gG]eekbench|v73 gpu ',line):
   events.setdefault(line[:215],file.name)
 for part in s.split('v73 cpu us=')[1:]:
  a=re.match(r'(\d+) n=(\d+) cap0=(\d+) cap1=(\d+) top0=(\d+) top1=(\d+) mem=(\d+) heavy=(\d+) gpu=(\d+) gcap=(\d+) temp10=(-?\d+)',part)
  if not a: continue
  row=dict(zip('us n cap0 cap1 top0 top1 mem heavy gpu gcap temp10'.split(),map(int,a.groups())))
  for pat,keys in [(r'over 2 s: ((?:\d+ ){6}\d+)\b','cores'),(r'GPU (\d+) MHz \(cap (\d+) MHz, busiest (\d+)%, (\d+) queued, (\d+) hardware samples','clock gpu_cap peak_busy queued hw'),(r'gpu DVFS: busy below cap (\d+) samples','below')]:
   m=re.search(pat,part[:1250])
   if m:
    if keys=='cores':row[keys]=list(map(int,m[1].split()))
    else:row.update(zip(keys.split(),map(int,m.groups())))
  records.setdefault(row['us'],{}).update(row)
rows=[records[k] for k in sorted(records)]
(w/'timeline.json').write_text(json.dumps(rows,indent=1))
for line,f in list(events.items())[-5:]:print(f[:6],line[:165])
if sys.argv[1:]:
 for arg in sys.argv[1:]:
  lo,hi=map(float,arg.split('-'))
  group=[r for r in rows if lo<=r['us']/1e6<hi]
  if not group:continue
  print(arg,len(group),'maxTemp',max(r['temp10'] for r in group)/10,'avgGPU',round(mean(r['gpu'] for r in group)/10,2),'peak avg',max(r['gpu'] for r in group)/10,'totals',[(k,sum(r.get(k,0) for r in group)) for k in 'n cap0 cap1 gcap top0 top1 heavy hw queued below'.split()])
else:
 for r in rows[-15:]:
  print(round(r['us']/1e6,1),r.get('cores'),r['gpu']/10,r.get('clock'),r['temp10']/10,r['cap0'],r['cap1'],r['gcap'])
