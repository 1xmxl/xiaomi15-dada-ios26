from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

import collections,statistics
data={}
for file in sorted(L.glob('*.log')):
 for line in file.read_text(errors='ignore').splitlines():
  m=re.search(r'v(?:75 bypid|73 gpu|75 spans|74 submit|75 sync|75 polls) us=(\d+) (.*)',line)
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
 for tag in ['gpu','spans','submit','sync','polls']:
  key=min(data[tag],key=lambda k:abs(k-stamp))
  assert abs(key-stamp)<10000,(key,stamp)
  row.update({tag+'_'+k:v for k,v in data[tag][key].items()})
 rows.append(row)
assert len(rows)==11
keys=['span','count','gpu_sub','gpu_waits','gpu_wait_us','gpu_flush_us','gpu_timeout','submit_work_us','sync_waits','sync_retry_park','polls_probe_expired','polls_retry_expired','polls_short_expired','polls_recheck','polls_reject']
summary={k:sum(r[k] for r in rows) for k in keys}
assert summary['span']==37162 and summary['gpu_sub']==3700
assert summary['gpu_waits']==3925 and summary['sync_waits']==0
print(summary)
(w/'gpu-windows79.json').write_text(json.dumps({'summary':summary,'rows':rows},indent=2))

