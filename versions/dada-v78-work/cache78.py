from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

sys.path[:0]=[str(old/'v73/pydeps'),str(b77/'pydeps')]
import unicorn as U,capstone as C,hashlib
from unicorn.arm64_const import UC_ARM64_REG_X0 as R,UC_ARM64_REG_LR as LR,UC_ARM64_REG_PC as PC
md=C.Cs(C.CS_ARCH_ARM64,C.CS_MODE_LITTLE_ENDIAN)
START=0x100000;RETURN=0x400000
def test(path):
 b=path.read_bytes();pos=32
 target=int(next(s.split()[0] for s in (w/(path.name+'.nm')).read_text().splitlines() if s.endswith(' _dada_gpu_flush_cache_range')),16)
 for i in range(struct.unpack_from('<I',b,16)[0]):
  cmd,size=struct.unpack_from('<II',b,pos)
  if cmd==25:
   for j in range(struct.unpack_from('<I',b,pos+64)[0]):
    name,seg,addr,n,off=struct.unpack_from('<16s16sQQI',b,pos+72+j*80)
    if addr<=target<addr+n:
     offset=off+target-addr;code=bytearray(b[offset:offset+256])
  pos+=size
 stats={};u=U.Uc(U.UC_ARCH_ARM64,U.UC_MODE_ARM);u.mem_map(START,0x1000)
 regs={}
 for i in md.disasm(bytes(code),START):
  if i.mnemonic=='dc':
   assert i.op_str.startswith('civac, x')
   regs[i.address]=int(i.op_str.split('x')[1])+R
   code[i.address-START:i.address-START+4]=bytes.fromhex('1f2003d5')
  if i.mnemonic=='ret':break
 assert regs and i.mnemonic=='ret'
 u.mem_write(START,bytes(code))
 def hook(u,pc,size,user):
  if pc in regs:lines.append(u.reg_read(regs[pc]))
  tick[0]+=1
 u.hook_add(U.UC_HOOK_CODE,hook)
 for size in [0,1,3,4,31,63,64,65,128,192,193,255,256,257,511,512,513,1024,2048,4096,16384]:
  for delta in range(64):
   lines=[];tick=[0];ptr=0x100001000+delta
   u.reg_write(R,ptr);u.reg_write(R+1,size);u.reg_write(LR,RETURN)
   u.emu_start(START,RETURN,count=4000)
   assert u.reg_read(PC)==RETURN and lines==list(range(ptr&~63,ptr+size,64)),(path,size,delta,lines[:5])
   stats[size,delta]=tick[0]
 print(path.name,hashlib.sha256(b).hexdigest(),len(stats),'line sequences verified')
 return stats
one=test(b77/'dada-v77-kernel');two=test(w/'dada-v78-kernel')
print('aligned instruction counts', {s:[one[s,0],two[s,0]] for s,d in one if d==0})
print('DC recorded, not executed. Order only. Timings and coherency require hardware.')
