from inspect_cc import *
disk=apfs.Container(P('F:/15-ios-2/system-mesh-native.apfs'))
v,=disk.volumes()
try:
 for path,_,oid,_ in apfs.walk(v,apfs.ROOT_DIR_INO_NUM):
  if path in ['/sbin/launchd.ios','/sbin/launchd','/usr/libexec/launchd_cache_loader'] or path.startswith('/System/Library/xpc/'):
   node=v.inode(oid)
   if not node.is_reg:continue
   b=node.contents()
   print(path,len(b),b.find(b'commcenter'),b.find(b'coretelephony'),b.count(b'bplist'),flush=True)
   if b'commcenter' in b or b'bplist' in b:(z/'tmp'/P(path).name).write_bytes(b)
finally:disk.close()
