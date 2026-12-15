from pathlib import Path
import json,subprocess as sp,os,sys
gpu=Path('F:/dada-v75-work')
base=gpu/'gpu-rt/crates/metal2vulkan-validation'
p=json.loads((base/'profiles/runtime-floor.json').read_text())
cap=p['capabilities']['vulkan12requirements']
cap['features']['VkPhysicalDeviceVulkan12Features']['shaderFloat16']=True
q=cap['properties']['VkPhysicalDeviceVulkan12Properties']
for k in ['shaderDenormPreserveFloat16','shaderDenormFlushToZeroFloat32','shaderSignedZeroInfNanPreserveFloat16','shaderSignedZeroInfNanPreserveFloat32','shaderRoundingModeRTEFloat16','shaderRoundingModeRTEFloat32']:q[k]=True
for k in ['denormBehaviorIndependence','roundingModeIndependence']:q[k]='VK_SHADER_FLOAT_CONTROLS_INDEPENDENCE_ALL'
Path('half830.json').write_text(json.dumps(p,indent=1))
cli=Path(sys.argv[1]) if len(sys.argv)>1 else gpu/'target/release/metal2vulkan.exe'
out=Path(sys.argv[2] if len(sys.argv)>2 else 'baseline')
out.mkdir(exist_ok=True)
for k in [3,1,5]:
 for act in ['true','false']:
  for bias in ['true','false']:
   vals=[f'ushort:{k}',f'ushort:{k}','ushort2:1,1','ushort2:1,1',f'bool:{bias}','ushort:1','short2:0,0','ushort:16',f'bool:{act}','float:0.1']
   args=[z for i,v in enumerate(vals) for z in ('--constant',str(i)+':'+v)]
   dest=out/f'conv{k}{act[0]}{bias[0]}.spv'
   sp.run([cli,base/'fixtures/public/engine/ccb_conv_array.ll',dest,'--profile',os.environ.get('M2VP','half830.json'),*args],check=True)
   sp.run(['spirv-val','--target-env','vulkan1.3',dest],check=True)
   sp.run(['spirv-dis',dest,'-o',str(dest)+'.txt'],check=True)
   print(dest,dest.stat().st_size,flush=True)
