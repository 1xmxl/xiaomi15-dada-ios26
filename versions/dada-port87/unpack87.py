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
 import struct,zipfile
 assert h((z/"donor.zip").read_bytes())=="d302e5f64182364ab30c76af01a3d23131526e051d60a7392d49587310705656"
 x=zipfile.ZipFile(z/"donor.zip").read("vendor_boot.img")
 path=z/"tmp/payload.bin";path.write_bytes(x[4096:4096+struct.unpack_from("<I",x,24)[0]])
 items=unpack(path);print([(k,len(v),v[:10].hex()) for k,v in items.items()])
 diskapi=inv.__globals__['apfs']
 p=z/'tmp/red.apfs';p.write_bytes(items['ramdisk'])
 disk=diskapi.Container(p)
 try:
  v,=disk.volumes()
  for name,_,oid,_ in diskapi.walk(v,diskapi.ROOT_DIR_INO_NUM):
   if any(k in name.lower() for k in ('redwoodmetal','freedreno','metal-prime','nativeadreno','primelist')):
    node=v.inode(oid)
    if node.is_reg:
     x=node.contents();print(name,len(x),h(x)[:14]);(z/Path(name).name).write_bytes(x)
 finally:disk.close()
 v86=z.parent/'dada-port86'
 base=unpack(v86/'internal/port86-gpu-internal-unreleased.bin')
 files,rt,vol=inv(base['ramdisk'],z/'tmp/current.apfs')
 for name,node in files.items():
  if name in (m,tu,'/lib/libredwoodmetal.dylib','/lib/libredwoodair.dylib','/lib/NativeAdrenoMetal.clients','/etc/rc.jobs') or 'RedwoodMetal.bundle/' in name and node[3]:
   val=node[3]; print(name,len(val),h(val)[:16]);(z/'tmp'/Path(name).name).write_bytes(val)
 print(base['cmdline'].decode().rstrip(chr(0)))
