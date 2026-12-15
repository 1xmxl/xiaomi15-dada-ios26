from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v80-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
D=Path((w/'current-session.txt').read_text(encoding='utf-8-sig').strip());files=sorted(D.glob('*.log'),key=lambda p:p.stat().st_mtime_ns);last=files[-1].read_text(errors='replace')
import statistics as st, hashlib, collections
h=runpy.run_path(str(w/'parse-v80-log.py'))
texts=[x.read_text(errors='replace') for x in files]
stats=h['parse'](texts)
time=h['timeline'](texts)
bench=h['benchmark_processes'](texts,stats)
boot=json.loads((D/'start.json').read_text(encoding='utf-8-sig'))
vfy=json.loads((w/'verified.json').read_text())
assert boot['image']==vfy['v80-internal-unreleased.bin']['sha256']
assert ("payload entry 'kernel' size %x"%(w/'dada-v80-kernel').stat().st_size) in texts[0]
assert 'v80 fence us=' in ''.join(texts[:10])
ids={int(p):row['names'][0] for p,row in bench.items() if p.isdigit() and len(row['names'])==1}
aggregate={}
for txt in texts:
 for m in re.finditer(r'v(?:75 bypid|73 gpu|75 spans|74 submit|75 sync|75 polls|80 fence|73 frame) us=(\d+) ([^\r\n\0]*)[\r\n\0]',txt):
  tag=m[0].split()[1];stamp=int(m[1])
  if tag=='bypid':
   r={int(k):(int(ms),int(n)) for k,ms,n in re.findall(r'pid (\d+) (\d+) ms/(\d+)',m[2])}
  else:r={a:int(b) for a,b in re.findall(r'(\w+)=(\d+)',m[2])}
  if r:aggregate.setdefault(tag,{})[stamp]=r
def grouped(pid):
 rows=[]
 for at,item in sorted(aggregate['bypid'].items()):
  if pid not in item:continue
  r={'us':at,'span':item[pid][0],'count':item[pid][1]}
  for name in ['gpu','spans','submit','sync','polls','fence']:
   key=min(aggregate[name],key=lambda k:abs(k-at))
   if abs(key-at)<10000:r.update({name+'_'+k:v for k,v in aggregate[name][key].items()})
  rows.append(r)
 keys=['span','count','gpu_sub','gpu_waits','gpu_wait_us','gpu_flush_us','gpu_timeout','submit_work_us','sync_waits','sync_retry_park','polls_probe_expired','polls_retry_expired','polls_short_expired','polls_recheck','polls_reject','fence_first_short','fence_first_long','fence_retry_short','fence_retry_long']
 return dict(pid=pid,app=ids[pid],rows=rows,summary={k:sum(r[k] for r in rows if k in r) for k in keys if any(k in t for t in rows)},missing={k:sum(k not in t for t in rows) for k in keys if any(k not in t for t in rows)})
group=[grouped(p) for p in ids]
scans={}
for txt in texts:
 for m in re.finditer(r'v73 frame us=(\d+) [^\r\n\0]*[\r\n]+v79 scan changed=(\d+) busy=(\d+) replaced=(\d+) failed=(\d+)(?=\s|\x00)',txt):
  scans[int(m[1])]=[int(x) for x in m.groups()[1:]]
print(files[-1].name,stats['cpu']['last_us'],len(files),'total frames',stats['frame'].get('frames'),'stale,shown',stats['frame'].get('stale'),stats['frame'].get('shown'))
print('display',stats['scan75'].get('latest_since_boot'),len(scans),list(map(sum,zip(*scans.values()))))
for g in group:print(g['app'],g['pid'],len(g['rows']),g['summary'],g['missing'])
print('recent',[(int(z['us']/1e6),sum(z.get('cores',[])),z['temp10'],z['gpu']) for z in time[-2:]])
events=h['diagnostics'](texts)
signals=[x[:220] for x in events if re.search('DAG|crash Geekbench|reject|stitched library|blocked|unresolved|timed out|not done',x)]
print('diagnostics',len(signals),signals[-4:])
data={'snapshots':len(files),'last_snapshot':files[-1].name,'kernel':vfy['kernel'],'image':boot['image'],'loader':boot['loader'],'bench':bench,'stats':stats,'gpu_groups':group,'display':scans,'signals':signals,'timeline':time}
(D/'live80.json').write_text(json.dumps(data,indent=2))
