from pathlib import Path as P
import tarfile,hashlib,json
d=P('../dada-port93')
m=json.loads((d/'joined.json').read_bytes())
with tarfile.open('recover.tar','w') as out:
 for i in (d/'joined.filelist').read_text().splitlines():
  if not i.startswith('/mnt/ios26-build/dada-port'):continue
  n=i.split('/mnt/ios26-build/')[1]
  f=P('F:/'+n)
  if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest()==m[i]:out.add(f,n)
 for n in ['joined.filelist','joined.json','hakios_dada_cpu.c']:out.add(d/n,'dada-port93/'+n)
 for f,n in [('../dada-port86/hakios_dada_gpu.c','gpu86.c'),('../dada-port87/sched_prim.c.patch','sched_prim.c.patch'),('base95.py','base95.py')]:out.add(f,'dada-port96c/'+n)
 out.add('include','dada-port86/rm/patches/xnu-12377/added/bsd')


