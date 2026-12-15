from base96d import *
exec('def cell('+ (base/'build96.py').read_text().split('def cell(')[1].split('units=')[0])
out=w/'next/out'
control=w/'control'
seq=list(map(P,P('radio96d.filelist').read_text().splitlines()))
before=json.loads(P('radio96d.json').read_bytes())
assert all(h(f)==before[str(f)] for f in seq)
def apfs(d,f):
 cc.__globals__['WORK']=d
 return P(cc(('bsd/DEVELOPMENT/'+f.stem+'.o','bsd/miscfs/apfs/'+f.name,f.read_text(),[]))[1])
for f in sorted(out.glob('*.c')):
 if f.name.startswith('apfs_'):
  c=apfs(control,w/'next'/f.name)
  prior=next(i for i in seq if i.name==c.name)
  print(c.name,'control',h(c)==h(prior),flush=True)
  p=apfs(out,f)
 else:
  p=cell(out,f.name,f.read_text(),base/'newinc')
  prior=next(i for i in seq if i.name==p.name)
 assert h(p)!=h(prior)
 seq[seq.index(prior)]=p
assert len(seq)==1146 and len(set(seq)-set(files))==6
assert link('radio96e',seq)==link('radio96e',seq)
print('OK')
