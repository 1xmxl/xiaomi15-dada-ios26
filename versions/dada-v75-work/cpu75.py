import json,statistics
from pathlib import Path
root=Path('F:/dada-v74-work')
report={}
for v,file,ranges in [('v73',root/'v73/timeline.json',[(222,334),(552,844)]),('v74',root/'logs-v74-20261212-182843/timeline.json',[(465,575),(773,1051)])]:
 data=json.loads(file.read_text())
 report[v]={}
 for name,(a,b) in zip(['GB5','GB6'],ranges):
  sub=[r for r in data if a*1e6<=r['us']<=b*1e6]
  valid=[r for r in sub if len(r.get('cores',[]))==7]
  out=report[v][name]={'estimated_seconds':[a,b],'windows':len(sub),'with_utilization':len(valid)}
  for low,high in [(80,150),(100,130),(420,701),(480,701),(540,701)]:
   rows=[r for r in valid if low<=sum(r['cores'])<high]
   if not rows:continue
   n=sum(r['n'] for r in rows)
   avg=lambda f:round(statistics.mean(f(r) for r in rows),2)
   out[str(low)]=dict(windows=len(rows),load=avg(lambda r:sum(r['cores'])),prime_load=avg(lambda r:sum(r['cores'][5:])),
      prime_share_pct=round(100*sum(sum(r['cores'][5:]) for r in rows)/sum(sum(r['cores']) for r in rows),2),
      peak_perf_idle_prime=sum(max(r['cores'][:5])>=75 and max(r['cores'][5:])<=10 for r in rows),
      requested_top_pct=[round(sum(r['top'+str(i)] for r in rows)*100/n,2) for i in [0,1]],
      memory_heavy_pct=round(sum(r['heavy'] for r in rows)*100/n,2),caps=sum(r['cap0']+r['cap1'] for r in rows))
   if low in (80,480):print(v,name,low,out[str(low)])
Path('cpu75.json').write_text(json.dumps(report,indent=2))
