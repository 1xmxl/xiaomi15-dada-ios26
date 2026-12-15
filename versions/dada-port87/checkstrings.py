from pathlib import Path as P
import re,plistlib
for p in map(P,['RedwoodMetal','libvulkan_freedreno.dylib','libredwoodmetal.dylib','redwood-metal-primer']):
 print(p.name)
 for s in sorted(set(re.findall(rb'[ -~]{8,}',p.read_bytes()))):
  if len(s)<220 and re.search(b'com.redwood.m2v|/RedwoodMetal/m2v|redwood_metal_prime_worker_run|gpu53|gpu32|m2v-dyn-fb|--list=|tu-autotune|--cache=|libvulkan_freedreno|NATIVE_METAL_SHARED_CACHE_DIR|/redwood/lib/.*dylib|/redwood/lib/.*list',s):print(s[:115])
print(plistlib.loads(P('com.redwood.metal-primer.plist').read_bytes()).get('ProgramArguments'))
