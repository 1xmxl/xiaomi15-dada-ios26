import subprocess as sp,json,hashlib,base64,pathlib
for tree,who,names in [('ktree','k90',['MiniIOSurface.cpp','AnnibaleGPU.cpp']),('GIT-LINCC-index','rm',['MiniIOSurface.cpp','RedwoodGPU.cpp'])]:
 d=json.load(open('../dada-port97/'+tree+'.json'))
 if not isinstance(d,dict):continue
 for a in d.get('tree',[]):
  if a['path'].split('/')[-1] not in names:continue
  out=pathlib.Path(who+'-'+a['path'].split('/')[-1])
  b=out.read_bytes() if out.exists() else base64.b64decode(json.loads(sp.check_output(['curl.exe','-fsSL','--retry','2','--max-time','12',a['url']]))['content'])
  assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==a['sha']
  print(a['path'],a['sha']);out.write_bytes(b)
