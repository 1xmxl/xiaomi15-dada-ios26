from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import zipfile,collections
rows=json.loads((w/'corpus77.json').read_text())
counts=collections.Counter()
with zipfile.ZipFile(w/'loops77.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
 for x in rows:
  if not x.get('loop') or not x['tex']:continue
  f=x['file'];b=bytearray((w/'real77'/f).read_bytes()); i=5;loops=[]
  while i<len(b)//4:
   op,n=struct.unpack_from('<HH',b,i*4)
   if op==246 and struct.unpack_from('<I',b,i*4+12)[0]==1:loops.append(i*4+12)
   i+=n
  if not loops:continue
  for stage,inds,hint in [('auto77',loops,0),('keep77',loops,2),('outer77',loops[:1],2)]:
   new=b[:]
   for offset in inds:struct.pack_into('<I',new,offset,hint)
   z.writestr(stage+'/'+f,new)
  counts[len(loops)]+=1
print(counts,sum(counts.values()))
