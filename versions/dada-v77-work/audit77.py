from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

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
h=read('verified.json');name='v77b-internal-unreleased.bin'
for f,key in [(w/'internal'/name,h[name]['sha256']),(w/'dada-v77-kernel',h['kernel']),(w/'RedwoodMetal',h['metal']),(w/'turnip76.dylib',h['turnip']),(w.parent/'dada-v76-out/dada-v76-7core-usb.bin',h['base'])]:assert sha(f)==key,f
d=hashlib.sha256()
for base in (w/'gpu-rt',w/'gpu-bridge/frontend'):
 for s in sorted(base.rglob('*')):
  if s.is_file() and (s.suffix=='.rs' or s.name in ('Cargo.toml','Cargo.lock')):
   d.update(s.relative_to(base).as_posix().encode()+b'\0')
   d.update(hashlib.sha256(s.read_bytes().replace(b'\r\n',b'\n')).digest())
assert d.hexdigest()[:32]==h['runtime']==(w/'runtime-id.txt').read_text().strip()
sections=code(w/'RedwoodMetal');assert sections==code(w/'RedwoodMetal.unsigned')
f=read('decoded-final.json')
objs={r['name']:r for r in f['objects']+read('signed77.json')+read('archives77.json')}
for o,r in zip(['RedwoodMetal','RedwoodMetal.unsigned'],read('signed77.json')):assert sha(w/o)==r['file_hash']
z=read('zero77.json');assert all(r['flagged_code_bytes']==0 for r in z)
u=read('unknown77.json');assert u['dada-v77-kernel']==u['../dada-v75/dada-v75-kernel']
archive=w/'recovery77.tar.gz';checksum=sha(archive)
assert checksum==(w/'recovery77.sha256').read_text().split()[0]
recovered=read('recovered-files.json')
assert len(recovered)==1140
def normalize(s):return s.removeprefix('/mnt/ios26-build/')
for k,vv in recovered.items():assert objs[normalize(k)]['file_hash']==vv
remaining={k.removeprefix('/mnt/') if k.startswith('/mnt/dada-gpt') else normalize(k):vv for k,vv in recovered.items()}
with tarfile.open(archive,'r|gz') as tf:
 for member in tf:
  if member.name in remaining:
   assert digest(tf.extractfile(member).read())==remaining.pop(member.name)
assert not remaining,list(remaining)[:5]
rows=read('linux-sources.json')+read('win-sources.json')
source={r[1]:r[2] for r in rows if not r[0].endswith('.spv.asm')}
res=dict(artifact={k:(h[k] if k!=name else h[k]['sha256']) for k in h},metal_code=sections,backup_sha256=checksum,verified_in_archive=len(recovered),
 automated_inventory=dict(source_unique_hashes=len(source),line_breaks=sum(source.values()),link_list_entries={k:len(t) for k,t in f['lists'].items()},objects_union=len(set(sum(f['lists'].values(),[]))),decoded_files=len(objs),zero_code=len(z),disassembled_rows_with_duplicates=sum(o['insns'] for o in objs.values()),unchanged_unknown_words=sum(u['dada-v77-kernel'].values()),note='Automated inventory only. decoded-final.json predates final Metal relink. Replace matching object by name with signed77.json and add archives77.json.'))
a,b=[(w/f'observed{i}.tsv').read_text().splitlines() for i in [76,77]]
assert a[6]=='semantics\t2303' and b[6]=='semantics\t2305'
assert a[:6]==b[:6] and a[7:]==b[7:]
assert len(a[23:])==1894 and all(len(s.split('\t'))==18 for s in a[23:])
res['translator']={'rows':len(a[23:]),'profiles':15,'identical_cells':15*len(a[23:]),'skipped_each':579,'version_pair':[2303,2305],'stored_2300_test':'fails both, unchanged reference','format':'64-bit SHA-256 prefix or refusal class'}
selected=read('selected77.json')
errs=[]
for r in selected:
 if 'sha' in r:
  assert sha(w/'selected77'/r['file'])==r['sha']
 else:errs.append(r['name'])
assert len(selected)==1968 and errs==['reduce_statistics_intermediate']
res['mps']={'validated':len(selected)-len(errs),'missing_caller':errs}
on=json.loads((out.parent/'dada-v76-out/v76-on-device.json').read_text())
res['estimated_cpu_windows']={}
for k,q in on['estimated_windows'].items():
 path={'73':old/'v73/timeline.json','74':old/'logs-v74-20261212-182843/timeline.json','76':L/'timeline.json'}[k[:2]]
 a,b=q['estimated_boot_seconds']
 group=[z for z in json.loads(path.read_text()) if a*1e6<=z['us']<=b*1e6 and z['cores']]
 stats={}
 for low,high in [(80,149),(480,700)]:
  g=[z for z in group if low<=sum(z['cores'])<=high]
  if g:stats[str((low,high))]=dict(n=len(g),peak_sensor_C_mean=round(statistics.mean(z['temp10']/10 for z in g),2),prime_share_pct=round(100*sum(sum(z['cores'][-2:]) for z in g)/sum(sum(z['cores']) for z in g),2),prime_requested_top_pct=round(100*sum(z['top1'] for z in g)/sum(z['n'] for z in g),2))
 res['estimated_cpu_windows'][k]=stats
(w/'audit77.json').write_text(json.dumps(res,indent=2)+'\n')
print(json.dumps(res,indent=2))
