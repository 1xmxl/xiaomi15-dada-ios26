from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

import zipfile,hashlib
meta=json.loads((b77/'selected77.json').read_text())
rows={}
for file in ['ir77.tsv','retry.tsv']:
 for line in (b77/file).read_text().splitlines():
  a,*b=line.split('\t')
  rows[Path(a).name]={k:int(v) for k,v in (x.split('=') for x in b)}
assert len(rows)==1967
seen=set()
with zipfile.ZipFile(w/'tmp/probes78.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
 for m in meta:
  if not m.get('sha'):continue
  key=m['file'];assert key in rows
  r=rows[key];seen.add(key)
  src=b77/'selected77'/key
  assert hashlib.sha256(src.read_bytes()).hexdigest()==m['sha']
  if r['STP Count'] or r['LDP Count'] or r['Max Waves Per Core']<=6 or int(m['n'])%20==0:
   z.write(src,'samples/'+key)
 print(len(z.namelist()),'chosen',len(seen),'verified')
(w/'ref78.json').write_text(json.dumps(rows))
