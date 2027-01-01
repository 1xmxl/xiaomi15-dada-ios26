"""Read back both configurations and check the offline-only gates."""
from pathlib import Path
import tempfile,hashlib,re
import pack_v103 as p
import profiles113 as prof113
w=Path(__file__).resolve().parent
b=w.parent
base=Path("F:/15ios")
out=base/'V116'
def digest(x):return hashlib.sha256(x).hexdigest()
payload=p.unpack_xnup((out/'v103-dual32-cell-7core.bin').read_bytes())
assert digest(payload['kernel'])=='b639c0c0dedb3542bcfc3fb83e844d26b8d6e5b7549ff0e5e8feebc88ec5dd51'
with tempfile.TemporaryDirectory(dir=base/'tmp') as td:
 disk=Path(td)/'v116.apfs'
 disk.write_bytes(payload['ramdisk'])
 with p.volume(disk) as v:
  read=lambda name:p.inode(v,name).contents()
  normal=read('/etc/inject.conf')
  diag=read('/etc/inject.sample.conf')
  prof113.validate(normal,False)
  prof113.validate(diag,True)
  assert diag==normal.replace(b' SpringBoard PosterBoard ',b' SpringBoard PosterBoard EmojiPosterExtension Preferences ',1)
  for raw,active in ((normal,False),(diag,True)):
   lines=[x.split() for x in raw.split(b';') if x.strip()]
   row=[x for x in lines if x[0]==b'/redwood/lib/libredwood26.dylib']
   assert len(row)==1 and (b'EmojiPosterExtension' in row[0])==active
   assert any(b'anim-ease' in x[0] and b'EmojiPosterExtension' in x for x in lines)
   print('PASS inject profile',active,len(raw),digest(raw))
  assert read('/sbin/init')==(out/'init-v115').read_bytes()
  assert b'/etc/inject.sample.conf' in read('/sbin/init')
  lib=read('/lib/libredwood26.dylib')
  assert lib==(w/'activity-v103.dylib').read_bytes()
  for marker in (b'_thread_resume',b'_vm_read_overwrite',b'_getrusage',b'cputop=15',b'_animationDidStartWithNilAnimation',b'_animationDidStopWithNilAnimationFinished:',b'setTransform3D:',b'D112 S p=',b'kern.hakios.untouched'):
   assert marker in lib,marker
  print('PASS init/activity/untouched, callback and VM read markers')
for src,prefix in [('motion112.inc',0),('redwood_adsp.c',0),('hakios_dada_wifi.c',7)]:
 f=b/'src/bsd/dev'/src
 lens=[]
 for fmt in re.findall(r'(?:say|redwood_tl)\("(D112 [^"]+)"',f.read_text('utf8')):
  n=prefix+len(fmt.replace('%s','shadow7500').replace('%u','0'*10).replace('%llu','0'*20).replace('\\n','\n'))+1
  assert n<=192,(src,n,fmt)
  lens.append(n)
 print('PASS D112 bounded lines incl prefix and NUL',src,max(lens))
for f in ['bsd/dev/hakios_dada_wifi.c','bsd/dev/hakios_dada_cpu.c','bsd/dev/hakios_dada_gpu.c','iokit/Kernel/MiniIOMobileFramebuffer.cpp','iokit/Kernel/MiniIOSurface.cpp','iokit/Kernel/GenericARMPE.cpp','bsd/dev/hakios_dada_camera.c','osfmk/arm64/arm_vm_init.c','osfmk/arm/pmap/pmap.c','bsd/miscfs/ramfs/ramfs.c']:
 assert (b/'src'/f).read_bytes()==(base/'v112-build/src'/f).read_bytes(),f
print('PASS V112 exact WiFi CPU GPU DPU IOSurface GenericARMPE camera arm_vm_init pmap ramfs')
for f in ['bsd/dev/hakios_dada_cpu.c','bsd/dev/hakios_dada_gpu.c','iokit/Kernel/MiniIOSurface.cpp','iokit/Kernel/GenericARMPE.cpp','bsd/dev/hakios_dada_camera.c']:
 assert (b/'src'/f).read_bytes()==(base/'v111-build/src'/f).read_bytes(),f
print('PASS V111 exact CPU GPU IOSurface GenericARMPE camera source')
