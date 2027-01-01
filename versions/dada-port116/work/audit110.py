"""Cross-check ZIP, payload and build inputs against V111 without invoking the launcher."""
import sys, hashlib, zipfile, zlib, tempfile, re
from pathlib import Path
base=Path('F:/15ios')
build=base/'v116-build'
out=base/'V116'
sys.path.insert(0,str(build/'work'))
import pack_v103 as p
def digest(data):return hashlib.sha256(data).hexdigest()
def fh(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
man=(base/'outputs/V116-SHA256.txt').read_text('utf8').splitlines()
index={l.split()[1]:l.split()[0] for l in man}
assert len(man)==len(index)==29
assert set(index)=={str(x.relative_to(base).as_posix()) for x in out.iterdir()}|{'V116-offline.zip'}
with zipfile.ZipFile(base/'V116-offline.zip') as z:
 assert len(z.infolist())==28 and z.testzip() is None
 assert set(z.namelist())==set(index)-{'V116-offline.zip'}
 for e in z.infolist():
  v=z.read(e)
  assert zlib.crc32(v)==e.CRC and digest(v)==index[e.filename] and v==(base/e.filename).read_bytes()
 assert index['V116-offline.zip']==fh(base/'V116-offline.zip')
 print('ZIP testzip + explicit zlib CRC + SHA-256 + exact bytes verified', len(z.infolist()),sum(x.file_size for x in z.infolist()))
cur=p.unpack_xnup((out/'v103-dual32-cell-7core.bin').read_bytes())
old=p.unpack_xnup((base/'V111/v103-dual32-cell-7core.bin').read_bytes())
def cmd(part):
 data=part['cmdline']
 assert len(re.findall(rb'\bepoch=[0-9]{10}\b',data))==1
 return re.sub(rb'\bepoch=[0-9]{10}\b',b'epoch=0000000000',data)
assert cmd(old)==cmd(cur)
for version in ('V111','V116'):
 _,parts,crc=p.unwrap_dadaboot((base/version/'v103-dual32-standalone-cell.img').read_bytes())
 assert parts['kernel']==(old if version=='V111' else cur)['kernel']
 if version=='V111': previous=cmd(parts)
 else: assert previous==cmd(parts)
print('V111==V116 standalone cmdline except epoch',len(parts['cmdline'].rstrip(b'\0')))
print('V111==V116 default USB cmdline except epoch',len(cur['cmdline'].rstrip(b'\x00')))
with tempfile.TemporaryDirectory(dir=base/'tmp') as t:
 lists=[]
 for n,part in enumerate((old,cur)):
  disk=Path(t)/('disk%d.apfs'%n)
  disk.write_bytes(part['ramdisk'])
  with p.volume(disk) as v:
   paths=['/sbin/init','/EventTimingProfiles/V53.Touch.plist','/EventTimingProfiles/V53.Default.plist','/lib/po.dylib','/lib/libredwood26_poster.dylib','/lib/c.dylib','/lib/libdada-widget-spotlight.dylib','/lib/libdada-camera-preload.dylib','/LaunchDaemons/com.apple.jetsamproperties.V53.plist','/lib/libdada-icon-flat.dylib','/etc/inject.conf','/lib/libdada-anim-ease.dylib','/bin/dada-sensors-service','/lib/libredwood26.dylib']
   lists.append([p.inode(v,s).contents() for s in paths])
 a,b=lists
 assert all(a[i]==b[i] for i in (1,2,5,6,7,8,11,12)) and a[9]!=b[9] and b[3]==b[4] and a[3]!=b[3] and a[10]!=b[10] and a[0]!=b[0] and a[0]==(build/'work/init-v109').read_bytes() and b[0]==(out/'init-v115').read_bytes() and a[-1]!=b[-1]
 assert a[-1]==(build/'activity/control.dylib').read_bytes()
 assert b[-1]==(out/'activity-v103.dylib').read_bytes() and b'tid=%llu' in b[-1]
 assert b[9]==(out/'libdada-icon-flat.dylib').read_bytes()
 print('PASS V111 controls and unchanged APFS resources, expected init/PNG/config/activity replacements')
 for s,d in zip(paths,b): print(s,len(d),digest(d))
print("Check signed payload against staging")
assert (build/'work/radio103-dual32-kernel').read_bytes()==cur['kernel']
assert (build/'work/libdada-icon-flat.dylib').read_bytes()==b[9]
print('RAMDISK',len(cur['ramdisk']),digest(cur['ramdisk']))
for name in ('work/v116','work/v115'):
 files={q.relative_to(base/name).as_posix():fh(q) for q in (base/name).rglob('*') if q.is_file() and '__pycache__' not in q.parts}
 if name.endswith('116'): new=files
 else: old=files
diff=sorted(k for k in new.keys()|old.keys() if new.get(k)!=old.get(k))
print('Source differences',len(diff),'added',len(new.keys()-old.keys()),'removed',len(old.keys()-new.keys()))
for k in diff:
 assert new[k]==fh(build/'work'/k)
 print(new[k],k)
print('PASS V116 independent final check')