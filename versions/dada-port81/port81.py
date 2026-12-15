from pathlib import Path
import sys,os,json,re,struct,runpy
b80=Path('F:/dada-v80-work');w=b80.parent/'dada-port81';p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'
src=Path('G:/15系统/ios26-dada/sources')

import difflib,shutil,hashlib
for f in b79.glob("*.hpp"): shutil.copy2(f,w/f.name)
f="NativeBridgeMetalFrontend.mm"
s=(b79/f).read_text(encoding='utf8')
donor=Path('rm/patches/gpu2/t117-adrenometal.patch').read_text(encoding='utf8')
a=donor.index('+ if(nativeIsRenderServer() && self.nativePresentation)')
guard=donor[a:donor.index('\n }',a)].replace('\n+','\n')[1:]
i=s.index(' // v68: Under 3-slot zero-copy');j=s.index('\n}\n// The runtime',i)
assert 'nmb_command_buffer_wait(_handle,0)' in guard and 'return 2;' in s[i:j]
new=s[:i]+' // Port of NX789J t117. Keep the v80 policy in the separate control build.\n'+guard+s[j:]
Path(f).write_bytes(new.encode())
Path('t117-dada.patch').write_bytes(''.join(difflib.unified_diff(s.splitlines(True),new.splitlines(True),'a/'+f,'b/'+f)).encode())
Path('link81.ps1').write_bytes((b79/'link79.ps1').read_bytes().replace(b'v79-metal',b'dada-port81/metal').replace(b'VERIFY_V79',b'VERIFY_PORT81').replace(b'METAL_V79',b'METAL_PORT81'))
