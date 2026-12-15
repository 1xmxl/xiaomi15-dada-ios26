from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v80-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v80-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

b79=w.parent/'dada-v79-work'

sys.path[:0]=[str(old/'v73/pydeps'),str(b77/'pydeps')]
import unicorn as U,capstone as C,hashlib,random,collections,itertools
from unicorn.arm64_const import UC_ARM64_REG_X0 as R,UC_ARM64_REG_X29 as FP,UC_ARM64_REG_X30 as LR,UC_ARM64_REG_SP as SP,UC_ARM64_REG_PC as PC
md=C.Cs(C.CS_ARCH_ARM64,C.CS_MODE_LITTLE_ENDIAN)
OFFSET=0xfffffff007000000
P=0x2000000;STACK=0x2200000;RETURN=0x2300000
def extract(path):
 b=path.read_bytes();pos=32
 s={t[2]:int(t[0],16)-OFFSET for t in [line.split() for line in (w/(path.name+'.nm')).read_text().splitlines()]}
 x=next(t for k,t in s.items() if k.startswith('__ZN') and 'externalMethod' in k)
 y=next(t for k,t in s.items() if 'microsecondsUntil' in k)
 parts=[]
 for _ in range(struct.unpack_from('<I',b,16)[0]):
  cmd,n=struct.unpack_from('<II',b,pos)
  if cmd==25:
   _,addr,size,off,filesz=struct.unpack_from('<16sQQQQ',b,pos+8);addr-=OFFSET
   if size and addr>=0:parts.append((addr,size,b[off:off+filesz]))
   if addr<=x<addr+size:sec=addr-off
  pos+=n
 ins=list(md.disasm(b[x-sec:y-sec+220],x))
 (w/(path.name+'.gpu.asm')).write_text(''.join('%x %s %s\n'%(i.address,i.mnemonic,i.op_str) for i in ins))
 return s,x,y,parts,ins
if __name__=='__main__':
 for path in (b79/'dada-v79-kernel',w/'dada-v80-kernel'):
  s,x,y,parts,ins=extract(path);print(hex(x),hex(y),len(ins))
