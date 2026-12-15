from inspect_cc import *
disk=apfs.Container(P('F:/15-ios-2/system-mesh-native.apfs'))
v,=disk.volumes()
try:
 for path,_,oid,_ in apfs.walk(v,apfs.ROOT_DIR_INO_NUM):
  if 'commcenter' in path.lower() or 'launchd' in path.lower() and '/launchdaemons/' not in path.lower() and len(path)<85:
   print(path)
   if path.endswith('/CommCenter'):
    b=v.inode(oid).contents()
    print([i.decode() for i in re.findall(rb'com\.apple\.commcenter[\w.\-]+',b) if b'xpc' in i][:14])
finally:disk.close()
