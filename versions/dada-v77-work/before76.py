from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import concurrent.futures as cf,subprocess as sp,collections,hashlib,zipfile
sys.path.insert(0,str(v))
from real76 import entries
d=w/'before76';d.mkdir(exist_ok=True)
os.environ['METAL2VULKAN_PSB_BOUNDS_CHECK']='0'
os.environ['METAL2VULKAN_REPRO_DIR']=str(w/'tmp/repro')
tools=Path("F:/download-edge/ios-dada/.ios26-build-scratch/android-ndk-r30/shader-tools/windows-x86_64")
cli=p/'target/release/metal2vulkan.exe'
def one(arg):
 f,i,name=arg
 out=d/(f.stem+str(i)+'.spv')
 r=dict(src=f.stem,n=i,name=name)
 try:
  a=sp.run([cli,f,out,'--profile',v/'half830.json','--function',name],capture_output=True,text=True,errors='ignore',timeout=15)
  if a.returncode:
   return r|dict(error=(a.stdout+a.stderr)[-245:])
  val=sp.run([tools/'spirv-val.exe','--target-env','vulkan1.3',out],capture_output=True,text=True,errors='ignore')
  if val.returncode:return r|dict(invalid=val.stderr[:210])
  b=out.read_bytes();pos=5;c=collections.Counter()
  while pos< len(b)//4:
   op,z=struct.unpack_from('<HH',b,pos*4)
   assert z>0;c[op]+=1;pos+=z
  return r|dict(file=out.name,sha=hashlib.sha256(b).hexdigest(),size=len(b),tex=sum(c[i] for i in range(87,100)),loop=c[246],c=dict(c))
 except Exception as e:return r|dict(error=str(e))
cases=[(f,i,n) for f in sorted((p/'tmp').glob('MPS*.metallib')) for i,(n,sz) in enumerate(entries(f))]
res=[]
with cf.ThreadPoolExecutor(max_workers=5) as pool:
 for r in pool.map(one,cases):
  res.append(r)
  if len(res)%200==0: print(len(res),len(cases),flush=True)
(w/'before76.json').write_text(json.dumps(res))
cnt=collections.Counter((r['src'],'ok' if 'file' in r else 'invalid' if 'invalid' in r else 'error') for r in res)
print(cnt, 'tex',sum(bool(r.get('tex')) for r in res))
with zipfile.ZipFile(w/'before76.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
 for old,r in zip(json.loads((w/'corpus77.json').read_text()),res):
  assert r['name']==old['name'] and r.get('file')==old.get('file')
  if 'file' in r and r['sha']!=old['sha']:z.write(d/r['file'],'before76/'+r['file'])
