from pathlib import Path
import sys,runpy,json,re,statistics
w=Path(__file__).resolve().parent
d=w/'logs-v74-20261212-182843'
dest=Path('F:/dada-v74-out')
helpers=runpy.run_path(str(dest/'parse-v74-log.py'))
parse=helpers['parse']
files=sorted(d.glob('*.log'))
texts=[f.read_bytes().decode('utf8','replace') for f in files]
report=parse(texts)
(d/'summary.json').write_text(json.dumps(report,indent=2))
(d/'events.json').write_text(json.dumps(helpers['diagnostics'](texts),indent=2))
records={}
for s in texts:
 for part in s.split('v73 cpu us=')[1:]:
  a=re.match(r'(\d+) n=(\d+) cap0=(\d+) cap1=(\d+) top0=(\d+) top1=(\d+) mem=(\d+) heavy=(\d+) gpu=(\d+) gcap=(\d+) temp10=(-?\d+)',part)
  if not a:continue
  row=dict(zip('us n cap0 cap1 top0 top1 mem heavy gpu gcap temp10'.split(),map(int,a.groups())))
  for pat,keys in [(r'over 2 s: ((?:\d+ ){6}\d+)\b','cores'),(r'GPU (\d+) MHz \(cap (\d+) MHz, busiest (\d+)%, (\d+) queued, (\d+) hardware samples','clock gpu_cap peak_busy queued hw'),(r'gpu DVFS: busy below cap (\d+) samples','below')]:
   m=re.search(pat,part[:1250].split('v73 cpu us=')[0])
   if m:
    if keys=='cores':row[keys]=list(map(int,m[1].split()))
    else:row.update(zip(keys.split(),map(int,m.groups())))
  records.setdefault(row['us'],{}).update(row)
rows=[records[k] for k in sorted(records)]
(d/'timeline.json').write_text(json.dumps(rows,indent=1))
groups={}
for title,lo,hi in [('UI-early',93,390),('GB5-CPU',472,593),('GB5-Metal',603,657),('GB6-CPU',773,1051),('GB6-Metal-before-abort',1121,1133)]:
 src=[r for r in rows if lo<=r['us']/1e6<=hi]
 r=parse(texts,lo*1000000,hi*1000000)
 groups[title]=dict(approximate_window_end_seconds=[lo,hi],summary=r,hardware_samples=sum(i.get('hw',0) for i in src),below=sum(i.get('below',0) for i in src),peak_window_busy=max(i['gpu'] for i in src)/10)
 print(title,len(src),r['cpu'].get('gpu_busy_pct'),r['cpu'].get('peak_sensor_C'),[sum(i.get(k,0) for i in src)for k in ['cap0','cap1','gcap','below','hw']],r['gpu'].get('submissions'),r['gpu'].get('flush_sum_us'),r['submit'].get('lookups'),r['submit'].get('surface_import_us'))
scores={'GB5-single':[2005,1928],'GB5-multi':[6441,6231],'GB5-Metal':[12400,12053],'GB6-single':[2510,2502],'GB6-multi':[7296,7502]}
result=dict(sample_files=len(files),boot='v74-7core-usb',scores={k:dict(v73=a,v74=b,pct=round((b/a-1)*100,2))for k,(a,b) in scores.items()},GB6_Metal='SIGABRT after unresolved function constants in stitched library',user_symptom='App and Home alternate while swiping up before closing an application',stats=report,estimated_windows=groups)
(dest/'v74-on-device.json').write_text(json.dumps(result,indent=2))
print(len(files),result['scores'])
print(report['scan'],report['frame'],report['cpu'])
print('top GPU load',[(round(r['us']/1e6),r['gpu'],r.get('below'),r.get('gcap')) for r in rows if r['us']>1100000000 and r['gpu']>300])
