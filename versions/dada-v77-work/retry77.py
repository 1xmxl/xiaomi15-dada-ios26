from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

import subprocess as sp
d=w/'retry';d.mkdir(exist_ok=True)
profile=json.loads((v/'half830.json').read_text())
profile['capabilities']['m2v_runtime_floor']['features']['VkPhysicalDeviceFeatures']['shaderStorageImageReadWithoutFormat']=True
(w/'read830.json').write_text(json.dumps(profile,indent=1))
os.environ['METAL2VULKAN_PSB_BOUNDS_CHECK']='0'
os.environ['METAL2VULKAN_REPRO_DIR']=str(w/'tmp/repro-retry')
ndk=Path('F:/download-edge/ios-dada/.ios26-build-scratch/android-ndk-r30/shader-tools/windows-x86_64')
for r in json.loads((w/'corpus77.json').read_text()):
 if not 'error' in r:continue
 name=r['name'];f=d/(r['src']+str(r['n'])+'.spv')
 a=sp.run([v/'target/release/metal2vulkan.exe',p/'tmp/MPSImage.metallib',f,'--profile',w/'read830.json','--function',name],capture_output=True,text=True,errors='ignore')
 if a.returncode: print(name,'BLOCKED',(a.stdout+a.stderr).splitlines()[-1]);continue
 sp.run([ndk/'spirv-val.exe','--target-env','vulkan1.3',f],check=True)
 print(name,'OK',f.stat().st_size)
