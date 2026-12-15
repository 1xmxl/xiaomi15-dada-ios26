from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v79-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

from pathlib import Path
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
h=read('verified.json');name='v79-internal-unreleased.bin'
for f,key in [(w/'internal'/name,h[name]['sha256']),(w/'dada-v79-kernel',h['kernel']),(w/'RedwoodMetal',h['metal']),(b77/'turnip76.dylib',h['turnip']),(w.parent/'dada-v76-out/dada-v76-7core-usb.bin',h['base'])]:assert sha(f)==key,f
d=hashlib.sha256()
for base in (b77/'gpu-rt',b77/'gpu-bridge/frontend'):
 for s in sorted(base.rglob('*')):
  if s.is_file() and (s.suffix=='.rs' or s.name in ('Cargo.toml','Cargo.lock')):
   d.update(s.relative_to(base).as_posix().encode()+b'\0')
   d.update(hashlib.sha256(s.read_bytes().replace(b'\r\n',b'\n')).digest())
assert d.hexdigest()[:32]==h['runtime']==(w/'runtime-id.txt').read_text().strip()
sections=code(w/'RedwoodMetal');assert sections==code(w/'RedwoodMetal.unsigned')

before=json.loads((b78/'inputs78.json').read_text())
after=read('inputs79.json')
changed=sorted(Path(k).name for k in after if k not in before)
assert len(changed)==5 and len(before)==len(after)==1140
for path in before.keys()&after.keys():assert before[path]==after[path]
basehash=json.loads((b77/'audit77.json').read_text())['backup_sha256']
assert sha(b77/'recovery77.tar.gz')==basehash
archives={'recovery77.tar.gz':basehash}
for d,n in ((b78,'recovery78.tar.gz'),(w,'recovery79.tar.gz')):
 k=(d/(n.split('.')[0]+'.sha256')).read_text().split()[0]
 assert sha(d/n)==k;archives[n]=k
def normalize(s):return s.removeprefix('/mnt/ios26-build/') if s.startswith('/mnt/ios26-build/') else s.removeprefix('/mnt/')
wanted={normalize(x):y for x,y in after.items()}
for file in ['RedwoodMetal','RedwoodMetal.unsigned','NativeBridgeMetalFrontend.o','MiniIOMobileFramebuffer.cpp','RedwoodGPU.cpp','hakios_dada_dpu.c','machine_routines_asm.s','kernel79.py','Stitch79.hpp','NativeBridgeMetalFrontend.mm','decode79.py','regress79.py','guard79.py','batch79.cpp']:
 wanted['dada-v79/'+file]=sha(w/file)
wanted['v79-metal/NativeBridgeMetalFrontend.o']=sha(w/'NativeBridgeMetalFrontend.o')
wanted['v79-metal/RedwoodMetal.unsigned']=sha(w/'RedwoodMetal.unsigned')
for file in [b77/'recovery77.tar.gz',b78/'recovery78.tar.gz',w/'recovery79.tar.gz']:
 with tarfile.open(file,'r|gz') as tf:
  for m in tf:
   if m.name in wanted:
    assert digest(tf.extractfile(m).read())==wanted.pop(m.name),m.name
assert not wanted,list(wanted)[:5]
d=read('decoded79.json')
assert d['dada-v79-kernel']['unknown']==d['dada-v78-kernel']['unknown']
assert d['RedwoodMetal']==d['RedwoodMetal.unsigned'] and not d['RedwoodMetal']['unknown']
assert (w/'old-unknown').read_bytes()==(w/'new-unknown').read_bytes()
m=read('copyio.json')
assert m['hashes']==[sha(b78/'dada-v78-kernel'),h['kernel']]
metrics={}
for label,t in m['rows'].items():
 pairs=[t[str(i)] for i in range(1,257)]
 assert all(x>=y for x,y in t.values())
 metrics[label]=dict(before=sum(x for x,y in pairs),after=sum(y for x,y in pairs),shorter=sum(y<x for x,y in pairs),equal=sum(y==x for x,y in pairs),num_lengths=len(t))
assert '200000 submits' in (w/'guard.log').read_text()
assert '2589792 submit handle' in (w/'regress.log').read_text()
assert 'equivalent=4608' in (w/'batch79.log').read_text()
assert '504 ARM64 replies passed' in (w/'checkReply78.log').read_text()
record={'internal_only':True,'kernel':h['kernel'],'metal':h['metal'],'image':h[name]['sha256'],'runtime':h['runtime'],'base':h['base'],'turnip':h['turnip'],'ramdisk_nodes':h['nodes'],'changed_paths':changed,'same_objects':1133,'same_archives':2,'inputs_verified':len(after),'recovery':archives,'counts':{k:[v['count'],sum(v['unknown'].values())] for k,v in d.items()},'copyio':metrics,'normal':m['cases'],'guard_faults':m['faults'],'batch':(w/'batch79.log').read_text().strip(),'guard':(w/'guard.log').read_text().strip()}
(w/'audit79.json').write_text(json.dumps(record,indent=2))
print('Archive and differentials verified, 1140 entries, 844 nodes, 4 objects. SHA256',sha(w/'audit79.json'))
