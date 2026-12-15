from pathlib import Path as P
import struct,json,subprocess as sp,hashlib
from inspect87 import macho
b=bytearray(P('RedwoodMetal').read_bytes())
path=json.loads(P('services87.json').read_bytes())['iokit'][0].encode()
old=path.replace(b'/IOKit.framework/IOKit',b'/IOKit.framework/Versions/A/IOKit')
assert b.count(old)==1 and b[0:4]==b'\xcf\xfa\xed\xfe'
i=b.index(old)
assert struct.unpack_from('<I',b,i-24)[0]==12
b[i:i+len(old)]=path.ljust(len(old),b'\0')
out=P('RedwoodMetal.dada');out.write_bytes(b)
sign=next(P('G:/15系统/ios26-dada/build/native-mesh/tools').rglob('rcodesign.exe'))
sp.run([sign,'sign','--binary-identifier','com.apple.RedwoodMetal','--info-plist-file','Info.plist','--code-resources-file','CodeResources',out],check=True,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
info,syms=macho(out)
assert syms==macho('RedwoodMetal')[1] and path.decode() in info['deps']
def textseg(blob):
 off=32
 for _ in range(struct.unpack_from('<I',blob,16)[0]):
  c,size=struct.unpack_from('<II',blob,off)
  if c==25:
   for j in range(off+72,off+size,80):
    if blob[j:j+7]==b'__text\0':
     length,pos=struct.unpack_from('<QI',blob,j+40)
     return hashlib.sha256(blob[pos:pos+length]).hexdigest()
  off+=size
 raise RuntimeError
info['text']=textseg(out.read_bytes())
assert info['text']==textseg(b)
P('relocated87.json').write_text(json.dumps(info,indent=2))
print('IOKit dependency, code pages, exported ABI and __text OK',info['pages'])
