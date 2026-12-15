from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v80-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v79-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'
b78=w.parent/'dada-v78-work'

sys.path[:0]=[str(old/'v73/pydeps'),str(b77/'pydeps')]
import unicorn as U,capstone as C,hashlib,random
from unicorn.arm64_const import UC_ARM64_REG_X0 as R, UC_ARM64_REG_X29 as FP,UC_ARM64_REG_X30 as LR, UC_ARM64_REG_SP as SP,UC_ARM64_REG_PC as PC
md=C.Cs(C.CS_ARCH_ARM64,C.CS_MODE_LITTLE_ENDIAN)
START=0x100000;A=0x200000;B=0x300000;SZ=0x10000;STACK=0x404000;RETURN=0x500000
names=['__bcopyin','__bcopyout']
raw=random.Random(79).randbytes(SZ)
class Engine:
 def __init__(self,path):
  b=path.read_bytes();pos=32
  self.digest=hashlib.sha256(b).hexdigest()
  sy={t[2]:int(t[0],16) for t in [s.split() for s in (w/(path.name+'.nm')).read_text().splitlines()]}
  for i in range(struct.unpack_from('<I',b,16)[0]):
   cmd,size=struct.unpack_from('<II',b,pos)
   if cmd==25:
    for j in range(struct.unpack_from('<I',b,pos+64)[0]):
     name,seg,addr,n,o=struct.unpack_from('<16s16sQQI',b,pos+72+j*80)
     if name.rstrip(bytes(1))==b'__copyio_vectors':
      assert n==240
      self.vectors=[tuple(z+addr for z in struct.unpack_from('<qqq',b,i)) for i in range(o,o+n,24)]
     if addr<=sy['__bcopyin']<sy['__bcopyout']<addr+n:
      sec=addr-o
   pos+=size
  def get(x,y):return b[x-sec:y-sec]
  self.entries={};self.ranges={};self.signatures=[];listing=[]
  for start,end,err in self.vectors:
   assert start<end and not (start%4 or end%4 or err%4)
   self.signatures.append([get(err,err+12).hex(),get(end,end+8).hex()])
  u=self.u=U.Uc(U.UC_ARCH_ARM64,U.UC_MODE_ARM)
  for addr,n in ((START,8192),(A,SZ),(B,SZ),(STACK-0x4000,0x4000)):u.mem_map(addr,n)
  for j,name in enumerate(names):
   x=sy[name];base=START+4096*j
   start,end,err=next(v for v in self.vectors if v[0]==x+12)
   self.entries[name]=base
   self.ranges[name]=range(base+12,base+end-x)
   code=bytearray();listing.append(name)
   for ins in md.disasm(get(x,end+44),base):
    listing.append('%x %s %s'%(ins.address,ins.mnemonic,ins.op_str))
    if ins.mnemonic=='pacibsp':code.extend(bytes.fromhex('1f2003d5'))
    elif ins.mnemonic=='retab':code.extend(bytes.fromhex('c0035fd6'));break
    else:code.extend(ins.bytes)
   assert ins.mnemonic=='retab'
   u.mem_write(base,bytes(code))
   # Check the linked direct callers.
   caller=sy['_'+name[3:]]
   assert any(i.mnemonic in ('bl','b') and i.op_str=='#'+hex(x) for i in md.disasm(get(caller,caller+0x500),caller)),(name,hex(caller))
  (w/(path.name+'.copyio.asm')).write_text('\n'.join(listing))
  def basic(u,addr,size,_):self.steps+=size//4
  u.hook_add(U.UC_HOOK_BLOCK,basic)
  u.mem_write(A,raw)
  for i in range(18,29):u.reg_write(R+i,i*54321)
  self.cases=self.faults=0
 def run(self,name,a,b,n,fault=0):
  u=self.u;self.steps=0
  u.reg_write(SP,STACK);u.reg_write(FP,0x12abcd);u.reg_write(LR,RETURN)
  for i,val in enumerate((a,b,n)):u.reg_write(R+i,val)
  lo=max(B,b-20);hi=min(B+SZ,b+n+20);u.mem_write(lo,b'\x75'*(hi-lo))
  try:u.emu_start(self.entries[name],RETURN,count=20000)
  except U.UcError as e:
   assert fault and e.errno==fault and u.reg_read(PC) in self.ranges[name],(e,fault,n)
   self.faults+=1;return
  assert not fault and u.reg_read(PC)==RETURN and u.reg_read(SP)==STACK and u.reg_read(FP)==0x12abcd and u.reg_read(R)==0
  assert all(u.reg_read(R+i)==i*54321 for i in range(18,29))
  assert name!='__bcopyin' or all(u.reg_read(R+i)==0 for i in range(3,7))
  assert u.mem_read(lo,hi-lo)==b'\x75'*(b-lo)+raw[a-A:a-A+n]+b'\x75'*(hi-b-n),(name,a,b,n)
  self.cases+=1;return self.steps
eng=[Engine(w.parent/'dada-v79-work/dada-v79-kernel'),Engine(w/'dada-v80-kernel')]
assert eng[0].signatures==eng[1].signatures
rows={};rng=random.Random(79)
for name in names:
 for n in list(range(1,514))+[768,1023,1024,2048,4095,4096,8192,16383,16384,32768,65535]:
  pairs=[(A,B),(A+SZ-n,B+SZ-n)]+[(A+rng.randrange(min(64,SZ-n)),B+rng.randrange(min(64,SZ-n))) for i in range(6)]
  for a,b in pairs:
   vals=[e.run(name,a,b,n) for e in eng]
   assert rows.setdefault(name,{}).setdefault(n,vals)==vals
  for e in eng:
   e.run(name,A+SZ-n+1,B,n,U.UC_ERR_READ_UNMAPPED)
   e.run(name,A,B+SZ-n+1,n,U.UC_ERR_WRITE_UNMAPPED)
 eng[1].run(name,A+SZ,B+SZ,0)
for e in eng:assert e.u.mem_read(A,SZ)==raw
for name,dat in rows.items():
 print(name,[sum(dat[i][j] for i in range(1,257)) for j in [0,1]],'slower',[(k,v) for k,v in dat.items() if v[1]>v[0]][:12],'sample',[(k,dat[k]) for k in [4,8,12,16,24,32,48,64,128,255,256,4096]])
print('normal, faults, vectors',[(e.cases,e.faults,len(e.vectors)) for e in eng])
(w/'copyio.json').write_text(json.dumps({'hashes':[e.digest for e in eng],'cases':[e.cases for e in eng],'faults':[e.faults for e in eng],'rows':rows}))

