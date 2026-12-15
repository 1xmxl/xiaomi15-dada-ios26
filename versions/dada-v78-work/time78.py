from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))

sys.path[:0]=[str(old/'v73/pydeps'),str(w.parent/'dada-v77-work/pydeps')]
import capstone,unicorn,random,itertools
from unicorn.arm64_const import UC_ARM64_REG_X0 as R,UC_ARM64_REG_SP as SP,UC_ARM64_REG_PC as PC
md=capstone.Cs(capstone.CS_ARCH_ARM64,capstone.CS_MODE_LITTLE_ENDIAN)
md.detail=True
M=(1<<64)-1
class Code:
 def __init__(self,file):
  b=file.read_bytes()
  start,=[m.start() for m in re.finditer(bytes.fromhex('1f120031'),b) if b[m.start()+8:m.start()+12]==bytes.fromhex('1f0a0031')]
  self.start=start
  self.u=u=unicorn.Uc(unicorn.UC_ARCH_ARM64,unicorn.UC_MODE_ARM)
  u.mem_map(0x10000,0x1100000)
  u.mem_write(start,b[start:start+512])
  rows=list(md.disasm(b[start:start+512],start));self.end=rows[1].operands[0].imm
  self.code={i.address:i for i in rows if i.address<self.end}
  assert len(self.code)==(self.end-start)//4
  (w/(file.name+'.time.asm')).write_text('\n'.join(f'{i.address:x} {i.mnemonic} {i.op_str}' for i in self.code.values()))
  self.enabled=rows[10].operands[1].imm+rows[11].operands[1].mem.disp
  idx=next(j for j,i in enumerate(rows) if i.mnemonic=='adrp' and i.op_str.startswith('x3,'))
  self.sleep=rows[idx].operands[1].imm+rows[idx+1].operands[2].imm
  self.thread=0xfa0000;self.cpu=0xfb0000
  self.wr(self.thread+rows[16].operands[1].mem.disp,self.cpu)
  self.ast=self.cpu+rows[17].operands[1].mem.disp
  self.base=self.cpu+88
  u.hook_add(unicorn.UC_HOOK_CODE,self.hook)
 def wr(self,a,v):self.u.mem_write(a,struct.pack('<Q',v&M))
 def hook(self,u,addr,size,_):
  if addr==self.end:u.emu_stop();return
  i=self.code[addr];self.count+=1
  if i.mnemonic=='eret':self.done=True;u.emu_stop();return
  if i.mnemonic!='mrs':return
  reg,what=i.op_str.split(', ')
  if what=='cntvct_el0':
   self.reads+=1
   if self.reads==1:
    if self.flip&1:self.wr(self.base,self.b+9)
    if self.flip&2:self.wr(self.sleep,self.s+40)
    if self.flip&4:self.wr(self.ast,123)
  value={'esr_el1':self.esr,'spsr_el1':self.spsr,'tpidr_el1':self.thread,'cntvct_el0':(self.now+self.reads)&M}[what]
  u.reg_write(R+int(reg[1:]),value);u.reg_write(PC,addr+4)
 def run(self,trap,enabled,ss,ast,flip,esr,now,base,sleep):
  u=self.u;self.count=self.reads=0;self.done=False
  self.now=now;self.s=sleep;self.flip=flip;self.b=base;self.esr=esr;self.spsr=ss<<21
  self.wr(self.enabled,enabled);self.wr(self.base,base);self.wr(self.ast,ast);self.wr(self.sleep,sleep)
  init=[(M-i*193) if i!=16 else (trap&M) for i in range(29)]
  for j,r in enumerate(init):u.reg_write(R+j,r)
  u.reg_write(SP,0x10f0000)
  u.emu_start(self.start,self.end+4,count=200)
  assert self.done or u.reg_read(PC)==self.end
  assert u.reg_read(SP)==0x10f0000
  assert [u.reg_read(R+i) for i in range(1,29)]==init[1:]
  x=u.reg_read(R);assert self.done or x==init[0]
  return self.done,x,self.reads,self.count
a=Code(p/'dada-v75-kernel');b=Code(w/'dada-v78-kernel');rng=random.Random(77);cnt=0
for trap in [-4,-3,-2,-5,0,1,0x80000000,0x1fffffffc,0x1fffffffd]:
 for enabled,ss,ast,flip,esr in itertools.product(range(2),range(2),range(2),range(8),[0x56000080,0x56000000]):
  args=(trap,enabled,ss,ast,flip,esr,*[rng.getrandbits(64) for j in range(3)])
  left=a.run(*args);right=b.run(*args)
  assert left[:3]==right[:3],(args,left,right)
  cnt+=1
for trap in [-4,-3,0]:
 args=(trap,1,0,0,0,0x56000080,500,100,33)
 left=a.run(*args);right=b.run(*args);assert left[:3]==right[:3]
 print(trap,left,right)
print('linked ARM64 time-path comparisons',cnt,'OK. System registers, races and exception returns modeled.')
