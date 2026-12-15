from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v77-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

sys.path[:0]=[str(old/'v73/pydeps'),str(w/'pydeps')]
from metal_inspect import read
import unicorn
from unicorn.arm64_const import UC_ARM64_REG_X0 as R,UC_ARM64_REG_SP as SP,UC_ARM64_REG_PC as PC
u=unicorn.Uc(unicorn.UC_ARCH_ARM64,unicorn.UC_MODE_ARM)
u.mem_map(0x100000,0x800000)
def wr(a,x):u.mem_write(a,struct.pack('<Q',x))
def rd(a):return struct.unpack('<Q',u.mem_read(a,8))[0]
def mapping(start,length):
 a=start&~4095
 u.mem_map(a,((start+length+4095)&~4095)-a)
 u.mem_write(start,read(start,length))
mapping(0x261fea300,0xd50)
u.reg_write(SP,0x7f0000)
req=0x110000;dst=0x600000
def decode(blob):
 u.mem_write(req,blob);u.mem_write(dst,bytes(144))
 for i,x in enumerate([0,dst,req,len(blob),req+0x58,req]):u.reg_write(R+i,x)
 # Start after pointer authentication, stop before authenticated return.
 u.emu_start(0x261fea304,0x261fea410,count=125)
 assert u.reg_read(PC)==0x261fea410 and u.reg_read(R)==1
 assert u.reg_read(SP)==0x7f0000
 name=struct.unpack_from('<I',blob,0x58)[0];air,sz=struct.unpack_from('<II',blob,0x60)
 alias,ln=struct.unpack_from('<II',blob,0xa8)
 assert rd(dst+0x30)==req+name and rd(dst+8)==sz and rd(dst+16)==req+air
 assert rd(dst+0x48)==(req+alias if ln else 0)
 assert not rd(dst+0x18) and not rd(dst+0x20)
 assert bytes(u.mem_read(dst+0x54,32))==blob[0x70:0x90]
 assert u.mem_read(dst,2)==b'\0\0'
 assert rd(dst+0x38)==0
 return ln!=0
# The compiler's real constant unpack loop. External helper calls are
# modeled for allocation, type width, byte copy and LLVM value creation.
u.mem_map(0x27844c000,4096);wr(0x27844c480,0x603000);wr(0x603000,1234567)
width={**{k+j:(j+1)*n for k,n in [(3,4),(29,4),(33,4),(16,2),(37,2),(41,2),(121,2),(45,1),(49,1),(53,1),(81,8),(85,8)] for j in range(4)}}
def call(u,addr,size,data):
 global total
 if addr==0x261feaf6c:
  assert u.reg_read(R)<0x40000
  u.reg_write(R,0x630000)
 elif addr==0x261feafb4:u.reg_write(R,width[u.reg_read(R)])
 elif addr==0x261feafe0:
  count=u.reg_read(R+2);assert 0<count<=16
  u.mem_write(u.reg_read(R),bytes(u.mem_read(u.reg_read(R+1),count)))
 elif addr==0x261feaff4:
  u.reg_write(R,u.reg_read(R+1));total+=1
 else:raise AssertionError(hex(addr))
 u.reg_write(PC,addr+4)
for addr in (0x261feaf6c,0x261feafb4,0x261feafe0,0x261feaff4):u.hook_add(unicorn.UC_HOOK_CODE,call,begin=addr,end=addr)
total=0
def unpack_values(blob):
 off,size=struct.unpack_from('<II',blob,8)
 for i,x in enumerate([0,req+off,size,0x604000]):u.reg_write(R+i,x)
 wr(0x604000,0);u.emu_start(0x261feaf0c,0x261feb044,count=20000)
 assert u.reg_read(PC)==0x261feb044 and u.reg_read(SP)==0x7f0000
 count=struct.unpack_from('<I',blob,off)[0];assert rd(0x604000)==count
 at=off+4
 for i in range(count):
  idx,t=struct.unpack_from('<HB',blob,at);at+=3+width[t]
  assert (rd(0x630000+i*16)&0xffffffff)==idx and rd(0x630008+i*16)==t
 assert at==off+size
a=(w/'spec-requests.bin').read_bytes();i=0;tot=changed=0
while i<len(a):
 n=struct.unpack_from('<I',a,i)[0];i+=4
 assert n<=dst-req and i+n<=len(a)
 changed+=decode(a[i:i+n]);unpack_values(a[i:i+n]);i+=n;tot+=1
print('packed values unpacked by ARM64, with external helper stubs',total);assert total==15548
assert tot==4008 and changed==2004
print('iOS 26.5 MTLCompiler ARM64 input descriptor reader, exact request builder, synthetic values:',tot,'passed,',changed,'renames. Does not run the full compiler.')
