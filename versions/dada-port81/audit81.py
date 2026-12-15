from pathlib import Path
import sys,os,json,re,struct,runpy
b80=Path('F:/dada-v80-work');w=b80.parent/'dada-port81';p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
src=Path('G:/15系统/ios26-dada/sources')

from sources import repos,paths
import subprocess as sp,hashlib,tempfile
out=w.parent/'dada-port81-out';out.mkdir(exist_ok=True)
h=lambda b:hashlib.sha256(b).hexdigest()
os.chdir(w)
evidence={'sources':{},'images':{},'tested_on_phone':False}
for k in ['rm','k90','kk','ku','adreno','dada']:
 pin=json.loads(Path(k+'-tree.json').read_bytes())['sha'];n=0
 for row in paths(k):
  f=Path(k,row['path'])
  if row['type']=='blob' and f.is_file():
   b=f.read_bytes()
   assert hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==row['sha'],str(f)
   n+=1
 evidence['sources'][k]={'url':'https://github.com/'+repos[k]+'/tree/'+pin,'verified_blobs':n}
os.chdir(src.parent)
t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py'); unpack=t['ctx']['unpack'];inventory=t['ctx']['read_inventory']
with tempfile.TemporaryDirectory(dir=w) as td:
 for i,rep in enumerate([b80/'verified.json',w/'verified.json',w/'combined.json']):
  info=json.loads(rep.read_bytes());name=next(x for x in info if x.endswith('.bin'));f=rep.parent/'internal'/name
  assert h(f.read_bytes())==info[name]['sha256']
  b=unpack(f);files,rt,vol=inventory(b['ramdisk'],Path(td)/(str(i)+'.apfs'))
  cmd=[x for x in b['cmdline'].rstrip(b'\0').split() if not x.startswith(b'epoch=')]
  if not i:base=files;orig=cmd
  assert cmd==orig and set(base)==set(files)
  diff=sorted(p for p in files if base[p]!=files[p])
  m='/lib/RedwoodMetal.bundle/RedwoodMetal';tu='/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib'
  assert diff==[[],[m],[m,tu]][i],diff
  assert h(files[tu][3])==info['turnip'] and h(files[m][3])==info['metal'] and h(b['kernel'])==info['kernel']
  evidence['images'][name]=dict(sha256=info[name]['sha256'],kernel=info['kernel'],metal=info['metal'],turnip=info['turnip'],nodes=len(files),changed_vs_v80=diff)
  print(name,len(files),diff)
for opt in ['-gU','-u']:
 def nm(f):return sorted(x.split()[-1] for x in sp.check_output(['C:/Program Files/LLVM/bin/llvm-nm.exe',opt,str(f)],text=True).splitlines() if x.strip())
 a=nm(b77/'turnip76.dylib');b=nm(w/'turnip81.dylib')
 assert a==b
 evidence[opt]=len(b)
for flag in [b'TU_IR3_A830_MAX_WAVES',b'TU_IR3_NO_BDA_PREAMBLE',b'TU_MUTABLE_UBWC']:
 assert flag in (w/'turnip81.dylib').read_bytes() and flag not in (b77/'turnip76.dylib').read_bytes()
assert b'ALL_IPA_V55_HOST_TESTS_PASS' in (w/'proof/ipa.log').read_bytes()
assert b'source: 60 passed, 0 failed' in (w/'proof/bl.log').read_bytes()
assert b'PASS: arm64e' in (w/'link.log').read_bytes()
evidence['files']={s:h((w/s).read_bytes()) for s in ['gpu81-applied.patch','t117-dada.patch','proof/W51-cache.patch','proof81.tgz','turnip81.dylib','RedwoodMetal','proof/cache-link-probe','proof/ipa-link-probe','proof/RM-backlight.cpo']}
(out/'audit81.json').write_text(json.dumps(evidence,indent=2))
print('PASS',evidence['-gU'],evidence['-u'])
