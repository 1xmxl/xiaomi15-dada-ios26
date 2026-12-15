from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

sys.path[:0]=[str(old/'v73/pydeps'),str(b77/'pydeps')]
from metal_inspect import read
import unicorn as U,hashlib
from unicorn.arm64_const import UC_ARM64_REG_X0 as R,UC_ARM64_REG_SP as SP,UC_ARM64_REG_PC as PC
u=U.Uc(U.UC_ARCH_ARM64,U.UC_MODE_ARM)
u.mem_map(0x100000,0x800000)
base=0x261fec000
code=read(base+0x64c,0x1ec)
u.mem_map(base,0x1000);u.mem_write(base+0x64c,code)
def wr(a,x):u.mem_write(a,struct.pack('<Q',x))
def rd(a):return struct.unpack('<Q',u.mem_read(a,8))[0]
def call(u,pc,size,user):
 at=pc-base
 x=u.reg_read(R)
 if at in (0x6a4,0x78c):
  assert x==0x122000
  u.reg_write(R,len(note)-1)
 elif at==0x6e8:u.reg_write(R,len(air))
 elif at==0x730:
  assert x==104+len(air)+len(note)+extra
  u.mem_write(0x500000,bytes([0xaa])*x);u.reg_write(R,0x500000)
 elif at in (0x7ac,0x7e8):
  u.mem_write(x,bytes(u.mem_read(u.reg_read(R+1),u.reg_read(R+2))))
 elif at==0x7b4:pass
 elif at==0x7d8:u.reg_write(R,0x200000)
 else:return
 u.reg_write(PC,pc+4)
u.hook_add(U.UC_HOOK_CODE,call)
count=0;sent=0
with (b77/'spec-requests.bin').open('rb') as f, (w/'tmp/replies.bin').open('wb') as dst:
 while size:=f.read(4):
  n=struct.unpack('<I',size)[0]
  count+=1
  if (count-1)%32:f.seek(n,1);continue
  req=f.read(n);a,l=struct.unpack_from('<II',req,96)
  air=req[a:a+l];assert 4<=l==len(air)<0x200000
  u.mem_write(0x200000,air)
  for notes,note,extra in [(1,b'',0),(1,b'warning\0',0),(0,b'',28),(1,b'warning\0',28)]:
   wr(0x120000,0);wr(0x121000,0x122000 if note else 0)
   if note:u.mem_write(0x122000,note)
   u.reg_write(SP,0x870000)
   for j,t in enumerate([0x110000,0x120000,0x121000,notes,1,0x123000,extra]):u.reg_write(R+j,t)
   u.emu_start(base+0x650,base+0x834,count=512)
   total=rd(0x120000)
   assert u.reg_read(PC)==base+0x834 and u.reg_read(R)==0x500000 and total==104+len(note)+l+extra
   result=bytes(u.mem_read(0x500000,total));assert result[104:104+len(note)+l]==note+air
   dst.write(struct.pack('<IIII',total,len(note),l,extra)+result);sent+=1
print('arm64 packing code SHA256',hashlib.sha256(code).hexdigest())
print(count,'input requests, every 32nd payload used as stand-in, 4 metadata variants;',sent,'replies. No LLVM execution or real compile.')
