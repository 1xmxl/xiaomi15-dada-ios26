from pathlib import Path as P
import os,sys,runpy,json,plistlib,re,hashlib
z=P.cwd()
sys.path.insert(0,'F:/dada-v75-work')
os.chdir('G:/15系统/ios26-dada')
ctx=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')['ctx']
apfs=ctx['read_inventory'].__globals__['apfs']
if __name__=='__main__':
 base=ctx['unpack'](z.parent/'dada-port96c/internal/port96-internal-unreleased.bin')
 f,_,_=ctx['read_inventory'](base['ramdisk'],z/'tmp/before.apfs')
 (z/'ramdisk.txt').write_text('\n'.join(f),encoding='utf8')
 for name,v in f.items():
  b=v[3]
  if not isinstance(b,bytes):continue
  if b'commcenter' in b.lower() or b'coretelephony' in b.lower() or 'launchd' in name.lower() and not name.endswith('.plist'):
   print(name,len(b),[i[:95] for i in re.findall(b'[ -~]{6,}',b) if b'commcenter' in i.lower()][:2],flush=True)
  if name.lower().endswith(('launchd.plist','inject.conf')):(z/'tmp'/P(name).name).write_bytes(b)
 disk=apfs.Container(P('F:/15-ios-2/system-mesh-native.apfs'))
 v,=disk.volumes()
 try:
  for path,_,oid,_ in apfs.walk(v,apfs.ROOT_DIR_INO_NUM):
   if not ('/LaunchDaemons/' in path or 'launchd' in path.lower() and path.endswith(('.plist','.cache','launchd')) or 'xpcproxy' in path):continue
   node=v.inode(oid)
   if not node.is_reg:continue
   b=node.contents()
   if b'commcenter' in b.lower() or b'coretelephony' in b.lower() or 'launchd.plist' in path:
    print('system',path,len(b),flush=True)
    if path.endswith(('.plist','.cache')):(z/'tmp'/P(path).name).write_bytes(b)
 finally:disk.close()
