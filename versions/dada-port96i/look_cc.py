import sys,zipfile,io
sys.path.insert(0,'F:/dada-port96d')
from inspect_cc import *
disk=apfs.Container(P('F:/15-ios-2/system-mesh-native.apfs'))
vol,=disk.volumes()
try:
 for path,_,oid,_ in apfs.walk(vol,apfs.ROOT_DIR_INO_NUM):
  if path.lower().endswith('.bbfw') or 'mav25' in path.lower() or path.endswith('/Baseband'):
   print(path,flush=True)
   if path.lower().endswith('mav25.release.bbfw'):
    b=vol.inode(oid).contents()
    print(len(b),hashlib.sha256(b).hexdigest())
    with zipfile.ZipFile(io.BytesIO(b)) as f:
     print('entries',len(f.infolist()),'crc error',f.testzip())
     (z/'mav25-list.json').write_text(json.dumps({i.filename:i.file_size for i in f.infolist()},indent=2))
finally:disk.close()
