from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v80-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'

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
h=read('verified.json');name='v80-internal-unreleased.bin'
for f,key in [(w/'internal'/name,h[name]['sha256']),(w/'dada-v80-kernel',h['kernel']),(w/'RedwoodMetal',h['metal']),(b77/'turnip76.dylib',h['turnip']),(w.parent/'dada-v76-out/dada-v76-7core-usb.bin',h['base'])]:assert sha(f)==key,f
d=hashlib.sha256()
for base in (b77/'gpu-rt',b77/'gpu-bridge/frontend'):
 for s in sorted(base.rglob('*')):
  if s.is_file() and (s.suffix=='.rs' or s.name in ('Cargo.toml','Cargo.lock')):
   d.update(s.relative_to(base).as_posix().encode()+b'\0')
   d.update(hashlib.sha256(s.read_bytes().replace(b'\r\n',b'\n')).digest())
assert d.hexdigest()[:32]==h['runtime']==(w/'runtime-id.txt').read_text().strip()
sections=code(w/'RedwoodMetal');assert sections==code(w/'RedwoodMetal.unsigned')

before=json.loads((b79/'inputs79.json').read_text())
after=read('inputs80.json')
changed=sorted(Path(k).name for k in after if k not in before)
assert len(changed)==4 and len(before)==len(after)==1140
for path in before.keys()&after.keys():assert before[path]==after[path]
basehash=json.loads((b77/'audit77.json').read_text())['backup_sha256']
assert sha(b77/'recovery77.tar.gz')==basehash
archives={'recovery77.tar.gz':basehash}
for d,n in ((b78,'recovery78.tar.gz'),(b79,'recovery79.tar.gz'),(w,'recovery80.tar.gz')):
 k=(d/(n.split('.')[0]+'.sha256')).read_text().split()[0]
 assert sha(d/n)==k;archives[n]=k
def normalize(s):return s.removeprefix('/mnt/ios26-build/') if s.startswith('/mnt/ios26-build/') else s.removeprefix('/mnt/')
wanted={normalize(x):y for x,y in after.items()}
for file in 'RedwoodMetal RedwoodMetal.unsigned NativeBridgeMetalFrontend.o MiniIOMobileFramebuffer.cpp RedwoodGPU.cpp hakios_cpu_idle.c hakios_dada_cpu.c hakios_dada_gpu.c kernel80.py guard80.py regress79.py decode80.py test80.py chain80.py tu_knl_darwin.cc tu_knl_darwin_redwood.h'.split():
 wanted['dada-v80/'+file]=sha(w/file)
for file in [b77/'recovery77.tar.gz',b78/'recovery78.tar.gz',b79/'recovery79.tar.gz',w/'recovery80.tar.gz']:
 with tarfile.open(file,'r|gz') as tf:
  for m in tf:
   if m.name in wanted:
    assert digest(tf.extractfile(m).read())==wanted.pop(m.name),m.name
assert not wanted,list(wanted)[:5]
d=read('decoded80.json')
assert d['dada-v80-kernel']['unknown']==d['dada-v79-kernel']['unknown']
assert d['RedwoodMetal']==d['RedwoodMetal.unsigned'] and not d['RedwoodMetal']['unknown']
assert h['metal']==sha(b79/'RedwoodMetal')
assert h['nodes']==844 and 'gpu_fence_uptime' not in h[name]['cmdline']
for f in ('dispatch80','gpuemu80','reply80','copyio'):
 assert read(f+'.json')['hashes']==[sha(b79/'dada-v79-kernel'),h['kernel']]
assert read('mem-results.json')['new']==h['kernel']
for t in read('copyio.json')['rows'].values():assert len(t)==524 and all(x==y for x,y in t.values())
for f,keywords in [('test80.log',['1600000','6192','4704','400128','400000 rotating']),('regress79.log',['33030144','2589792']),('guard80.log',['200000 submits','131072 queue']),('chain80.log',['count=4008','negative=36072','equivalent=4608','6048 truncated']),('time-recheck80.log',['1152 OK'])]:
 data=(w/f).read_text()
 for key in keywords:assert key in data,(f,key)
assert all(t['total'][-1]==0 for t in read('dispatch80.json')['rows'].values())
assert read('gpuemu80.json')['clock']['8000000']==[0,7500]
record=dict(internal_only=True,phone_validated=False,ramdisk_nodes=h['nodes'],kernel=h['kernel'],metal=h['metal'],turnip=h['turnip'],runtime=h['runtime'],base=h['base'],image=h[name]['sha256'],recovery=archives,inputs_verified=len(after),changed_paths=changed,same_objects=1134,same_archives=2,counts={k:[v['count'],sum(v['unknown'].values())] for k,v in d.items()},sched=read('dispatch80.json')['rows'],fence_sample=read('gpuemu80.json')['rows']['32/2/7500000'],copy_faults=read('copyio.json')['faults'],full_reply=len(read('reply80.json')['counts']),memory=read('mem-results.json')['comparisons'])
cross=read('cross80.json')
assert cross['kernel_hashes']==read('gpuemu80.json')['hashes'] and cross['offsets_ns']['0']['difference']==0
q=read('turncheck80.json')
assert not q['in_image'] and q['hashes']==[h['turnip'],sha(w/'wait-before.dylib'),sha(w/'wait-after.dylib')]
record.update(transport_experiment=q,linked_cross_checks=cross,telemetry=read('windows80.json')['gpu'])
record['retained_turnip_source']=sha(w/'active70.h')
record['source_note']='wait and submit header retained from v70 matching Turnip in v76. Experimental rebuild differs outside this header and is excluded.'
record['asm_check']='Automatic disassembly. Unknown-word histogram unchanged. No instruction-by-instruction manual review claimed.'
with tarfile.open(b79/'recovery79.tar.gz') as tf:
 basecpu=tf.extractfile('dada-v79/hakios_cpu_idle.c').read().decode()
for t in ('RedwoodGPU.cpp','MiniIOMobileFramebuffer.cpp','hakios_cpu_idle.c'):
 import difflib
 diff=''.join(difflib.unified_diff((basecpu if t=='hakios_cpu_idle.c' else (b79/t).read_text()).splitlines(True),(w/t).read_text().splitlines(True),'a/'+t,'b/'+t))
 assert diff==(w/(t+'.diff')).read_text()
assert '300 bridge/class exports retained, 3953 code pages' in (w/'link.log').read_text()
assert (w/'active70.h').read_text().count('bo->submit_index = nbos;')==1
assert 'v80 fence us=' in (w/'RedwoodGPU.cpp').read_text()
record['image_changes_vs_v76']=['kernel','RedwoodMetal','epoch']
record['cpu_gb5_logs']={k:v['sensitivity']['0'] for k,v in read('windows80.json')['cpu'].items() if 'GB5' in k}
(w/'audit80.json').write_text(json.dumps(record,indent=2))
print('kernel, source diffs, 1140 entries, runtime, libraries, image, experiments and archives verified',record['changed_paths'])
