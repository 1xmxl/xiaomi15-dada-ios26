from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

import collections,statistics
data={}
for file in sorted(L.glob('*.log')):
 for line in file.read_text(errors='ignore').splitlines():
  m=re.search(r'v(?:75 bypid|73 gpu|75 spans|74 submit|75 sync) us=(\d+) (.*)',line)
  if not m:continue
  tag=m[0].split()[1]
  stamp=int(m[1])
  if tag=='bypid':
   pids={int(k):(int(ms),int(n)) for k,ms,n in re.findall(r'pid (\d+) (\d+) ms/(\d+)',m[2])}
   if 348 in pids:data.setdefault(tag,{})[stamp]=dict(span=pids[348][0],count=pids[348][1])
  else:
   item={a:int(b) for a,b in re.findall(r'(\w+)=(\d+)',m[2])}
   if item:data.setdefault(tag,{})[stamp]=item
rows=[]
for stamp,item in sorted(data['bypid'].items()):
 row={'us':stamp,**item}
 for tag in ['gpu','spans','submit','sync']:
  key=min(data[tag],key=lambda k:abs(k-stamp))
  assert abs(key-stamp)<10000,(key,stamp)
  row.update(data[tag][key])
 rows.append(row)
keys=['span','count','work_us','wait_us','flush_us','make_us','lookups','take_us','sub','retry_park','checks']
summary={k:sum(r[k] for r in rows) for k in keys}
print(len(rows),summary)
assert summary['span']==37162 and summary['count']==3467
print('all processes in GB5-containing windows, CPU waits overlap GPU times; do not sum.')
(w/'gpu-windows.json').write_text(json.dumps({'summary':summary,'rows':rows},indent=2))
