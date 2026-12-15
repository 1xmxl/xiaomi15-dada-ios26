from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

import hashlib,tarfile,statistics
def read(n):return json.loads((w/n).read_text(encoding='utf8'))
def digest(b):return hashlib.sha256(b).hexdigest()
def sha(f):return digest(f.read_bytes())
def code(p):
 b=p.read_bytes()
 assert struct.unpack_from('<I',b)[0]==0xfeedfacf
 pos=32;res={}
 for i in range(struct.unpack_from('<I',b,16)[0]):
  cmd,sz=struct.unpack_from('<II',b,pos)
  if cmd==25:
   for j in range(struct.unpack_from('<I',b,pos+64)[0]):
    start=pos+72+80*j
    if not (struct.unpack_from('<I',b,start+64)[0]&0x80000400):continue
    name,seg,addr,n,offset=struct.unpack_from('<16s16sQQI',b,start)
    assert offset+n<=len(b)
    res[seg.rstrip(b'\0').decode()+'.'+name.rstrip(b'\0').decode()]=[addr,n,digest(b[offset:offset+n])]
  pos+=sz
 assert res and '__TEXT.__text' in res
 return res
h=read('verified.json');name='v78-internal-unreleased.bin'
for f,key in [(w/'internal'/name,h[name]['sha256']),(w/'dada-v78-kernel',h['kernel']),(w/'RedwoodMetal',h['metal']),(b77/'turnip76.dylib',h['turnip']),(w.parent/'dada-v76-out/dada-v76-7core-usb.bin',h['base'])]:assert sha(f)==key,f
d=hashlib.sha256()
for base in (b77/'gpu-rt',b77/'gpu-bridge/frontend'):
 for s in sorted(base.rglob('*')):
  if s.is_file() and (s.suffix=='.rs' or s.name in ('Cargo.toml','Cargo.lock')):
   d.update(s.relative_to(base).as_posix().encode()+b'\0')
   d.update(hashlib.sha256(s.read_bytes().replace(b'\r\n',b'\n')).digest())
assert d.hexdigest()[:32]==h['runtime']==(w/'runtime-id.txt').read_text().strip()
sections=code(w/'RedwoodMetal');assert sections==code(w/'RedwoodMetal.unsigned')

before=json.loads((b77/'recovered-files.json').read_text())
after=read('inputs78.json')
changed=sorted(Path(k).name for k in after if k not in before)
assert len(changed)==6 and len(before)==len(after)==1140
for path in before.keys()&after.keys():assert before[path]==after[path]
basehash=json.loads((b77/'audit77.json').read_text())['backup_sha256']
assert sha(b77/'recovery77.tar.gz')==basehash
archives={'recovery77.tar.gz':basehash}
for line in (w/'recovery78.sha256').read_text().splitlines():
 k,n=line.split()
 assert sha(w/n)==k;archives[n]=k
def normalize(s):return s.removeprefix('/mnt/ios26-build/') if s.startswith('/mnt/ios26-build/') else s.removeprefix('/mnt/')
wanted={normalize(x):y for x,y in after.items()}
for file in ['RedwoodMetal','RedwoodMetal.unsigned','NativeBridgeMetalFrontend.o','MiniIOMobileFramebuffer.cpp','RedwoodGPU.cpp','bzero.s','bcopy.s','hakios_dada_gpu.c']:
 wanted['dada-v78/'+file]=sha(w/file)
wanted['v78-metal/NativeBridgeMetalFrontend.o']=sha(w/'NativeBridgeMetalFrontend.o')
wanted['v78-metal/RedwoodMetal.unsigned']=sha(w/'RedwoodMetal.unsigned')
for file in [b77/'recovery77.tar.gz',w/'recovery78.tar.gz']:
 with tarfile.open(file,'r|gz') as tf:
  for m in tf:
   if m.name in wanted:
    assert digest(tf.extractfile(m).read())==wanted.pop(m.name),m.name
assert not wanted,list(wanted)[:5]
with tarfile.open(w/'ir3-recovery78.tar.gz','r|gz') as tf:
 hits={}
 for m in tf:
  if m.name.endswith(('/ir3_shader.c','/libvulkan_freedreno.so','/verify78','/ir3_sched.c')) and m.isfile():hits[m.name]=digest(tf.extractfile(m).read())
assert len(hits)>=4
assert read('mem-results.json')['new']==h['kernel'] and read('mem-results.json')['comparisons']==34559
assert read('gated-results.json')['cases']==1967
for f,msg in [('link.log','PASS: arm64e'),('time.log','1152 OK'),('buffer.log','128 close'),('extra.log','80 cases'),('decode.log','All 1140 hashes OK'),('cache.log','1344 line sequences verified'),('inherited.log','33030144 cases'),('checkReply78.log','6048 truncated'),('results.log','mismatches with pre-outage 8x8 0')]:
 assert msg in (w/f).read_text(),f
a=dict(artifact={k:(h[k] if k!=name else h[k]['sha256']) for k in h},modified_vs_v77=changed,metal_code=sections,verified_in_archive=len(after),backups=archives,offline_experimental_ir3=hits,phone_validated=False,experimental_ir3_in_image=False)
(w/'audit78.json').write_text(json.dumps(a,indent=2))
print('Verified',len(after),'hashes from two archives + Metal, source files and independent IR3 fixture.',changed)
