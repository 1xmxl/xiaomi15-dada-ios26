from inspect_cc import *
disk=apfs.Container(P('F:/15-ios-2/system-mesh-native.apfs'))
v,=disk.volumes()
try:
 jobs=[]
 for path,_,oid,_ in apfs.walk(v,apfs.ROOT_DIR_INO_NUM):
  if '/LaunchDaemons/' in path:jobs.append(path)
  if "launchctl" in path or path in ('/sbin/launchd.ios','/System/Library/LaunchDaemons','/Library/LaunchDaemons','/bin/launchctl','/usr/bin/launchctl','/usr/libexec/launchctl') or 'metal-primer' in path or 'com.redwood.' in path and path.endswith('.plist'):
   node=v.inode(oid)
   print(path,[a for a in dir(node) if 'link' in a or 'dir' in a],node.is_reg)
   if node.is_reg:
    data=node.contents()
    if path=='/sbin/launchd.ios':(z/'tmp/launchd.ios').write_bytes(data)
    print([a for a in re.findall(rb'[\x20-\x7e]{6,}',data) if b'LaunchDaemon' in a or b'redwood/' in a][:14])
   elif hasattr(node,'symlink'):print(node.symlink)
 print(len(jobs))
 (z/'systemjobs.txt').write_text('\n'.join(jobs))
finally:disk.close()

