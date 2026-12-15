from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v80-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
import statistics as st, hashlib
on=json.loads((w.parent/'dada-v76-out/v76-on-device.json').read_text())
metrics={}
for k,q in on['estimated_windows'].items():
 path={'73':old/'v73/timeline.json','74':old/'logs-v74-20261212-182843/timeline.json','76':L/'timeline.json'}[k[:2]]
 raw=json.loads(path.read_text());a,b=q['estimated_boot_seconds']
 row=metrics[k]=dict(boot_window=[a,b],sha256=hashlib.sha256(path.read_bytes()).hexdigest(),sensitivity={})
 for dt in (-10,-5,0,5,10):
  group=[z for z in raw if (a+dt)*1e6<=z['us']<=(b+dt)*1e6 and z['cores']]
  assert all(len(z['cores'])==7 and 0<=min(z['cores'])<=max(z['cores'])<=100 for z in group)
  stats=row['sensitivity'][dt]={}
  for low,high,key in [(80,149,'light'),(480,700,'heavy'),(0,700,'all')]:
   g=[z for z in group if low<=sum(z['cores'])<=high]
   if g:
    share=lambda x:round(x*100,2)
    stats[key]=dict(n=len(g),peak_sensor_C_mean=round(st.mean(z['temp10']/10 for z in g),2),peak_sensor_C_median=st.median(z['temp10']/10 for z in g),prime_share=share(sum(sum(z['cores'][-2:]) for z in g)/sum(sum(z['cores']) for z in g)),prime_top_requested=share(sum(z['top1'] for z in g)/sum(z['n'] for z in g)),cap_samples=sum(z['cap1'] for z in g),total_samples=sum(z['n'] for z in g),atleast105=sum(z['temp10']>=1050 for z in g))
  if dt==0:
   for name in ('prime_choices','perf_choices','hint_override'):
    valid=[z for z in group if z.get(name)!=None]
    if valid:row[name]=dict(delta=valid[-1][name]-valid[0][name],first=valid[0]['us'],last=valid[-1]['us'],n=len(valid))
 print(k,[(key,stats.get(key,{}).get('peak_sensor_C_mean'),stats.get(key,{}).get('prime_share')) for key in ['light','heavy'] for stats in [row['sensitivity'][0]]])
g=json.loads((b79/'gpu-windows79.json').read_text())
assert all(sum(t[k] for t in g['rows'])==v for k,v in g['summary'].items())
ts=[]
for z in g['rows']:
 total,short,retry=[z[k] for k in ('gpu_timeout','polls_short_expired','polls_retry_expired')]
 ts.append((max(0,short+retry-total),min(short,retry)))
q=g['summary'];lo,hi=map(sum,zip(*ts))
gpu=dict(windows=len(ts),short_retry_bounds_aligned_only=[lo,hi],long_retry_bounds_aligned_only=[q['polls_retry_expired']-hi,q['polls_retry_expired']-lo],old_count_rmw=q['gpu_timeout']+q['polls_retry_expired']+q['polls_short_expired'],new_count_rmw=q['gpu_timeout'],**q)
print(gpu['long_retry_bounds_aligned_only'])
(w/'windows80.json').write_text(json.dumps(dict(cpu=metrics,gpu=gpu),indent=2))