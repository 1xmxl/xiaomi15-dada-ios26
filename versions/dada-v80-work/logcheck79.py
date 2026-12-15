from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

exec((w/'windows79.py').read_text())
pool=set()
for f in L.glob('*.log'):
 for line in f.read_text(errors='ignore').splitlines():
  m=re.search('v(?:75 scan|73 frame) us=.*',line)
  if m:pool.add(m[0])
res={}
for k in ['scan','frame']:
 d=sorted([{x:int(y) for x,y in re.findall('([a-z_]+)=([0-9]+)',s)} for s in pool if k+' us=' in s],key=lambda x:x['us'])
 assert len(d)==len(set(row['us'] for row in d))
 res[k]=d
print(len(res['frame']),sum(x['frames'] for x in res['frame']),sum(x['stale'] for x in res['frame']),res['scan'][-1])
(w/'display-windows79.json').write_text(json.dumps(res,indent=2))
