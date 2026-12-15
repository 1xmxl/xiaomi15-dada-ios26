from pathlib import Path
import plistlib,json,os,runpy,sys,hashlib
if __name__=='__main__':
 n=Path.cwd()
 sys.path.insert(0,'F:/dada-v75-work')
 os.chdir('G:/15系统/ios26-dada')
 ctx=runpy.run_path('F:/15-ios-2/metal-encode-20261204/pack.py')['ctx']
 apfs=ctx['read_inventory'].__globals__['apfs']
 system=Path('F:/15-ios-2/system-mesh-native.apfs')
 disk=apfs.Container(system)
 v,=disk.volumes()
 results={'jobs':[],'cc':[],'iokit':[],'caches':[]}
 try:
  for path,_,oid,_ in apfs.walk(v,apfs.ROOT_DIR_INO_NUM):
   if '/LaunchDaemons/' in path and 'commcenter' in path.lower():results['jobs'].append(path)
   if path.endswith('/CommCenter'):results['cc'].append(path)
   if 'IOKit.framework/' in path and path.endswith('/IOKit'):results['iokit'].append(path)
   if 'launchd' in path.lower() and path.endswith(('.plist','.cache','.plist.gz')) and '/LaunchDaemons/' not in path:
    node=v.inode(oid)
    if node.is_reg and 'cache' in path.lower():
     try:
      data=node.contents()
      results['caches'].append((path,len(data),b'com.apple.CommCenter' in data or b'com.apple.commcenter' in data))
     except Exception as e:results['caches'].append((path,str(type(e))))
 finally:disk.close()
 print(str(results)[:650])
 (n/'services87.json').write_text(json.dumps(results,indent=2))
