if __name__=='__main__':
 from pathlib import Path
 import os,time,sys,runpy,tempfile,hashlib,json
 z=Path(__file__).resolve().parent
 w=z.parent/'dada-port81'
 sys.path.insert(0,'F:/dada-v75-work')
 os.chdir('G:/15系统/ios26-dada')
 t=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py');ref=runpy.run_path('F:/dada-v64-work/pack-v64.py')
 unpack=t['ctx']['unpack'];inv=t['ctx']['read_inventory']
 h=lambda b:hashlib.sha256(b).hexdigest()
 m='/lib/RedwoodMetal.bundle/RedwoodMetal';tu='/lib/RedwoodMetal.bundle/libvulkan_freedreno.dylib'
 import struct,re
 info=json.loads((z/'components87.json').read_bytes())
 missing=set(info['RedwoodMetal']['missing_exports'])
 alt={s.lstrip('_') for s in missing}
 base=unpack(z/'internal/port87-internal-unreleased.bin')
 files,rt,vol=inv(base['ramdisk'],z/'tmp/v87-check.apfs')
 scan={};count=0
 for path,node in files.items():
  data=node[3]
  if not data or data[:4]!=b'\xcf\xfa\xed\xfe' or path in (m,tu):continue
  count+=1
  off=32;imports=set();strings=set()
  for i in range(struct.unpack_from('<I',data,16)[0]):
   c,size=struct.unpack_from('<II',data,off)
   if c==2:
    so,n,start,sz=struct.unpack_from('<4I',data,off+8)
    for j in range(so,so+16*n,16):
     ix,tp=struct.unpack_from('<IB',data,j)
     if tp&1 and not tp&14:imports.add(data[start+ix:data.index(0,start+ix)].decode(errors='replace'))
   if c==25:
    for j in range(off+72,off+size,80):
     if data[j:j+10]==b'__cstring\x00':
      length,pos=struct.unpack_from('<QI',data,j+40)
      strings.update(data[pos:pos+length].decode('utf8','ignore').split('\0'))
   off+=size
  if imports&missing or strings&alt:scan[path]=[sorted(imports&missing),sorted(strings&alt)]
 print('scanned',count,'references',len(scan),str(scan)[:420])
 (z/'abi87.json').write_text(json.dumps(dict(count=count,missing=scan),indent=2))
