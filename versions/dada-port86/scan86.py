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
 libs=[];cc={};version={}
 try:
  for path,_,oid,_ in apfs.walk(v,apfs.ROOT_DIR_INO_NUM):
   if path.endswith('.metallib') and path.startswith(('/System/Library/','/Applications/','/System/Cryptexes/OS/')) and v.inode(oid).is_reg:libs.append(path)
   if path=='/System/Library/CoreServices/SystemVersion.plist':
    version=plistlib.loads(v.inode(oid).contents())
   if path.endswith('/CommCenter') or 'commcenter' in path.lower() and '/LaunchDaemons/' in path:
    node=v.inode(oid)
    if node.is_reg:cc[path]=hashlib.sha256(node.contents()).hexdigest()
 finally:disk.close()
 print('found',len(libs),'version',version.get('ProductVersion'),version.get('ProductBuildVersion'),'cc',list(cc)[:5],flush=True)
 (n/'system86.json').write_text(json.dumps(dict(version=version,cc=cc,metallibs=len(libs)),indent=2,default=str))
 (n/'NativeAdrenoMetal.primelist').write_bytes((''.join(i+'\n' for i in sorted(set(libs)))).encode())

