from pathlib import Path as P
import json,tarfile,hashlib,io
p=P('../dada-port93')
h=json.loads((p/'joined.json').read_text())
need={h[k]:k.split('/mnt/ios26-build/')[-1] for k in (p/'joined.filelist').read_text().splitlines() if '/dada-port' in k}
def add(buf):
 name=need.pop(hashlib.sha256(buf).hexdigest(),None)
 if name:
  a=tarfile.TarInfo(name);a.size=len(buf);out.addfile(a,io.BytesIO(buf))
with tarfile.open('inputs94.tgz','w:gz') as out:
 for k in ['joined.json','joined.filelist','hakios_dada_cpu.c']:out.add(p/k,'dada-port93/'+k)
 for d in sorted(P('F:/').glob('dada-port[89]?')):
  for f in d.glob('*.o'):add(f.read_bytes())
  for f in d.glob('*.cpo'):add(f.read_bytes())
  if d.name<'dada-port85' or d.name>='dada-port94':continue
  for f in d.glob('*.tgz'):
   with tarfile.open(f) as t:
    for m in t:
     if m.name.endswith(('.o','.cpo')):add(t.extractfile(m).read())
print('need',list(need.values()))
