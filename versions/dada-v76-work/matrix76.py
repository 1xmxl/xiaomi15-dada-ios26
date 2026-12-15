from pathlib import Path
import os,subprocess as sp,re,json,sys
base=Path('gpu-rt/crates/metal2vulkan-validation')
fixture=base/'fixtures/public/engine'
out=Path('matrix')
out.mkdir(exist_ok=True)
def run(cmd):
 return sp.run(cmd,capture_output=True,text=True,errors="ignore")
results={}
for name in sorted(fixture.glob('*.ll')):
 if name.name.endswith('.air.ll') or 'load <4 x half>' not in name.read_text() or '!air.kernel' not in name.read_text() or name.stem=='ccb_conv_array': continue
 for mode in (0,1):
  os.environ['METAL2VULKAN_PSB_BOUNDS_CHECK']=str(mode)
  files=[]
  for tag,cli in [('old','F:/dada-v75-work/target/release/metal2vulkan.exe'),('new','target/release/metal2vulkan.exe')]:
   d=out/(tag+str(mode)); d.mkdir(exist_ok=True)
   f=d/(name.stem+'.spv')
   p=run([cli,name,f,'--profile','half830.json'])
   if p.returncode:print(name,tag,(p.stdout+p.stderr)[:164]); files.append(None);continue
   for ver in ['vulkan1.2','vulkan1.3']:sp.run(['spirv-val','--target-env',ver,f],check=True)
   files.append(f)
  a,b=files
  if a is None or b is None:assert a is b;continue
  text=[run(['spirv-dis',f]).stdout for f in files]
  changed=a.read_bytes()!=b.read_bytes()
  n=[len(re.findall('OpLoad %v4half .*Aligned 8',t)) for t in text]
  print(name.stem,mode,changed,n,flush=True)
  if changed:assert n[1]>n[0]
  results[name.stem+str(mode)]=dict(changed=changed,loads=n)
Path('matrix76.json').write_text(json.dumps(results,indent=2))
