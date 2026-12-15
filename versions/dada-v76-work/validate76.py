from pathlib import Path
import subprocess as sp, os,sys,json,hashlib
from hashlib import sha256
cli='target/release/metal2vulkan.exe'
old='F:/dada-v75-work/target/release/metal2vulkan.exe'
s=Path('variants76.py').read_text().replace("dest,'--profile','half830.json'", "dest,'--profile',os.environ.get('M2VP','half830.json')")
Path('variants_profile.py').write_text(s)
def run(exe,dest,mode,profile):
 env=dict(os.environ,M2VP=str(profile),METAL2VULKAN_PSB_BOUNDS_CHECK=str(mode))
 sp.run([sys.executable,'variants_profile.py',exe,dest],env=env,check=True)
def compare(a,b,n):
 pairs=[]
 for f in Path(a).glob('*.spv'):
  g=Path(b)/f.name
  same=g.read_bytes()==f.read_bytes()
  if not same: assert f.name[4] in '13' and 'OpLoad %v4half' in (g.with_suffix('.spv.txt')).read_text()
  pairs.append(same)
 assert len(pairs)==12 and sum(pairs)==n,(a,b,pairs)
 return dict(pairs=len(pairs),unchanged=sum(pairs))
floor='gpu-rt/crates/metal2vulkan-validation/profiles/runtime-floor.json'
results={}
for tag,mode,profile,expected in [('floor',0,floor,12),('checked',1,'half830.json',4),('safe',1,floor,12)]:
 for exe,d in [(old,tag+'old'),(cli,tag+'new')]: run(exe,d,mode,profile)
 results[tag]=compare(tag+'old',tag+'new',expected)
results['ios']=compare('iosbase','prodspv',4)
results['backend_input']=compare('candidate','prodspv',12)
for path in ['prodspv','iosbase','candidate','direct']:
 for f in Path(path).glob('*.spv'):
  for ver in ['vulkan1.2','vulkan1.3']:sp.run(['spirv-val','--target-env',ver,f],check=True)
sp.run([sys.executable,'matrix76.py'],check=True)
a=json.loads(Path("matrix76.json").read_text())
assert len(a)==16 and all(not v['changed'] for v in a.values())
results['other_kernels']=dict(pairs=len(a),unchanged=len(a))
print(results)
Path('validation.json').write_text(json.dumps(results,indent=2))
