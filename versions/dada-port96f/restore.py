from pathlib import Path as P
import tarfile,hashlib,json,shutil
archive=P('../dada-port96c/restore96c.tgz')
assert hashlib.sha256(archive.read_bytes()).hexdigest()=='59bcfa245495d928af87fcbbb9d1fcd1049baf294f51cecdd71b4be98bac78e3'
seq=P('../dada-port96d/radio96e.filelist').read_text().splitlines()
dest=P('base')
with tarfile.open(archive) as tar:
 for e in tar:
  if not e.isfile():continue
  if not e.name.endswith(('.h','.hpp','.inc','.defs','.json','.o','.cpo','.exp','.plist','.a','.tbd','LDFLAGS','.def','.inl','.types','.modulemap')):continue
  if e.name.startswith('/') or '..' in P(e.name).parts or ':' in e.name:raise ValueError(e.name)
  p=dest/e.name
  p.parent.mkdir(exist_ok=True,parents=True)
  if not p.exists():p.write_bytes(tar.extractfile(e).read())
manifest=json.loads(P('../dada-port96d/radio96e.json').read_bytes())
files=[]
for f in seq:
 path=dest/f.removeprefix('/mnt/')
 if not path.exists():path=P('F:/')/f.removeprefix('/mnt/ios26-build/')
 if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=manifest[f]:
  print('unresolved',f)
 else:files.append(path.resolve().as_posix())
print('verified',len(files))
if len(files)==1146:P('base.filelist').write_text('\n'.join(files)+'\n')

