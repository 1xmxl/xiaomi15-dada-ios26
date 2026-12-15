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
a=(w/'spec-requests.bin').read_bytes();i=0;tot=changed=0
while i<len(a):
 n=struct.unpack_from('<I',a,i)[0];i+=4
 assert n<=dst-req and i+n<=len(a)
 changed+=decode(a[i:i+n]);i+=n;tot+=1
assert tot==4008 and changed==2004
print('iOS 26.5 MTLCompiler ARM64 input descriptor reader, exact request builder, synthetic values:',tot,'passed,',changed,'renames. Does not run the full compiler.')
