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
class Engine:
 def __init__(self,path):
  b=path.read_bytes();pos=32
  self.digest=hashlib.sha256(b).hexdigest()
  s=self.sy={t[2]:int(t[0],16)-OFFSET for t in [line.split() for line in (w/(path.name+'.nm')).read_text().splitlines()]}
  x=s['_hakios_resolve_idle_hint'];self.x=x
  for _ in range(struct.unpack_from('<I',b,16)[0]):
   cmd,n=struct.unpack_from('<II',b,pos)
   if cmd==25:
    for j in range(struct.unpack_from('<I',b,pos+64)[0]):
     name,seg,addr,size,off=struct.unpack_from('<16s16sQQI',b,pos+72+j*80);addr-=OFFSET
     if addr<=x<addr+size:sec=addr-off
   pos+=n
  u=self.u=U.Uc(U.UC_ARCH_ARM64,U.UC_MODE_ARM)
  u.ctl_set_cpu_model(U.arm64_const.UC_CPU_ARM64_MAX)
  for page in set([x//4096,x//4096+1,s['_hakios_prime_mask_cached']//4096,s['_hakios_sched_stats']//4096,s['_hakios_sched_panel_dark']//4096,s['_current_processor']//4096,P//4096,STACK//4096-1]):u.mem_map(page*4096,4096)
  def trap(uc,addr,size,kind):
   uc.reg_write(R,P);uc.reg_write(PC,uc.reg_read(LR))
  cp=s['_current_processor'];u.mem_write(cp,bytes.fromhex('c0035fd6'));u.hook_add(U.UC_HOOK_CODE,trap,None,cp,cp)
  u.mem_write(P+76,struct.pack('<I',2))
  def count(uc,addr,size,kind):
   self.steps+=1
   if addr in self.addrs:self.atomic+=1
  self.addrs=set();listing=[]
  u.hook_add(U.UC_HOOK_CODE,count,None,x,x+0x2ff)
  for i in md.disasm(b[x-sec:x-sec+0x300],x):
   op=i.mnemonic;code=bytes(i.bytes)
   listing.append('%x %s %s'%(i.address,op,i.op_str))
   if op=='pacibsp':code=bytes.fromhex('1f2003d5')
   if op=='retab':code=bytes.fromhex('c0035fd6')
   if op=='ldapr':code=struct.pack('<I',0xf9400000|(int.from_bytes(code,'little')&1023))
   if op=='ldadd':self.addrs.add(i.address)
   u.mem_write(i.address,code)
  (w/(path.name+'.hint.asm')).write_text('\n'.join(listing))
 def run(self,hint,idle,pri,cursor,mode,dark,mask):
  u=self.u;s=self.sy
  for k,z,vv in [('mask_cached','Q',mask),('bias_mode','I',mode)]:
   u.mem_write(s['_hakios_prime_'+k],struct.pack('<'+z,vv))
  u.mem_write(s['_hakios_sched_panel_dark'],struct.pack('<I',dark))
  u.mem_write(P+128,struct.pack('<i',cursor))
  base=s['_hakios_sched_stats']+256;u.mem_write(base,bytes(40))
  u.reg_write(SP,STACK);u.reg_write(LR,RETURN);u.reg_write(FP,0x998844)
  for i,x in enumerate([hint,idle,pri,P+128]):u.reg_write(R+i,x)
  self.steps=self.atomic=0
  try:u.emu_start(self.x,RETURN,count=155)
  except U.UcError:
   a=u.reg_read(PC);print(hex(a),list(md.disasm(u.mem_read(a,4),a)));raise
  assert u.reg_read(PC)==RETURN and u.reg_read(SP)==STACK and u.reg_read(FP)==0x998844
  a,b,h,up,down=struct.unpack('<QQQQQ',u.mem_read(base,40))
  return [u.reg_read(R)&0xffffffff,struct.unpack('<i',u.mem_read(P+128,4))[0],a+up,b+down,h+up+down],self.steps,self.atomic
eng=[Engine(b79/'dada-v79-kernel'),Engine(w/'dada-v80-kernel')]
report={};rng=random.Random(80)
for mode,dark in itertools.product([0,1,2],[0,1]):
 data=collections.defaultdict(lambda:[0,0,0,0,0,0])
 for h,idle,pri in itertools.product(range(7),[1,3,16,32,64,96,127,0,82,54,118,36,56],[0,4,20,21,30,31,32,36,37,46,47,57,79,80,81,85,86,92,93,96,97]):
  idle|=1<<h
  cursor=rng.randrange(-1,7)
  a,b=[e.run(h,idle,pri,cursor,mode,dark,96) for e in eng]
  assert a[0]==b[0] and a[2]==2*a[0][-1] and b[2]==b[0][-1],(a,b)
  label='kept' if a[0][0]==h else ('to_prime' if a[0][0]>4 else 'to_perf')
  for key in ('total',label):
   for i,t in enumerate((1,a[1],b[1],a[2],b[2],int(b[1]>a[1]))):data[key][i]+=t
 report[f'mode={mode},dark={dark}']=dict(data)
 print(mode,dark,dict(data))
(w/'dispatch80.json').write_text(json.dumps({'hashes':[e.digest for e in eng],'columns':['cases','before','after','atomic_before','atomic_after','longer'],'rows':report},indent=2))
