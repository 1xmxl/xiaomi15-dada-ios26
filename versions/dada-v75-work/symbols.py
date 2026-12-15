import struct,sys
from pathlib import Path
w=Path(__file__).resolve().parent
sys.path[:0]=['F:/dada-v74-work/v73/pydeps','G:/15系统/ios26-dada/sources/hakios-arm64e-dada/userland/tools/apfs']
import apfs,capstone
p=Path('F:/15-ios-2/system-mesh-native.apfs')
import os,msvcrt
def pread(fd,n,off):
 msvcrt.setmode(fd,os.O_BINARY)
 os.lseek(fd,off,0)
 return os.read(fd,n)
os.pread=pread
disk=apfs.Container(p)
v,=disk.volumes()
f=p.open('rb')
dr=v.lookup('/System/Cryptexes/OS/System/Library/Caches/com.apple.dyld')
def raw(e,pos,n):
 for l,m,b in e:
  if l<=pos<l+m:
   f.seek(b*disk.block_size+pos-l)
   return f.read(min(n,l+m-pos))
 return b''
import functools,zlib
@functools.lru_cache(maxsize=192)
def piece(i,idx):
 e,base=chunks[i]
 a,n=struct.unpack('<II',raw(e,base+4+8*idx,8))
 d=raw(e,base+a,n)
 return d[1:] if d[0]==255 else zlib.decompress(d)
def get(i,pos,n):
 if isinstance(i,list):return raw(i,pos,n)
 return b''.join(piece(i,j) for j in range(pos>>16,((pos+n-1)>>16)+1))[pos%65536:pos%65536+n]
maps=[]
chunks={}
for name,i,t in v.dir_entries(dr[0]):
 if not name.startswith('dyld_shared_cache_arm64e'):continue
 e=v.extents(v.inode(i).private_id)
 if not e:
  fork=v.xattrs(i).get('com.apple.ResourceFork')
  if not fork:continue
  x=v.extents(struct.unpack_from('<Q',fork[1])[0])
  chunks[i]=(x,struct.unpack('>I',raw(x,0,4))[0]+4)
  e=i
 buf=get(e,0,16384)
 if not buf.startswith(b'dyld'):continue
 off,c=struct.unpack_from('<II',buf,16)
 for j in range(c):
  a,n,o=struct.unpack_from('<QQQ',buf,off+j*32)
  maps.append((a,a+n,o,name,e))
def read(a,n):
 for start,end,o,name,e in maps:
  if start<=a<end:return get(e,o+a-start,n)
 return b''
md=capstone.Cs(capstone.CS_ARCH_ARM64,capstone.CS_MODE_LITTLE_ENDIAN)
def dump(a,n):
 for i in md.disasm(read(a,n),a):
  print(hex(i.address),i.mnemonic,i.op_str)
if __name__=='__main__':
 print(len(maps))
 for arg in sys.argv[1:]:
  a,n=arg.split(':')
  dump(int(a,16),int(n))

