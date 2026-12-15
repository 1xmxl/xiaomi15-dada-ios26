from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

sys.path[:0]=[str(old/'v73/pydeps'),str(b77/'pydeps')]
import unicorn as U, capstone as C, hashlib,random,collections
from unicorn.arm64_const import UC_ARM64_REG_X0 as R, UC_ARM64_REG_X29 as FP,UC_ARM64_REG_X30 as LR, UC_ARM64_REG_SP as SP,UC_ARM64_REG_PC as PC
md=C.Cs(C.CS_ARCH_ARM64,C.CS_MODE_LITTLE_ENDIAN)
START=0x100000;DATA=0x200000;END=DATA+0x10000;STACK=0x304000;RETURN=0x400000
class Engine:
 def __init__(self,path):
  b=path.read_bytes();pos=32
  symbols={t[2]:int(t[0],16) for t in [s.split() for s in (w/(path.name+'.nm')).read_text().splitlines()]}
  for i in range(struct.unpack_from('<I',b,16)[0]):
   cmd,size=struct.unpack_from('<II',b,pos)
   if cmd==25:
    for j in range(struct.unpack_from('<I',b,pos+64)[0]):
     name,seg,addr,n,offset=struct.unpack_from('<16s16sQQI',b,pos+72+j*80)
     if name.rstrip(b'\0')==b'__hib_text':
      assert seg.rstrip(b'\0')==b'__TEXT_EXEC'
      x=symbols['_bcopy'];assert addr<=x<symbols['_memset']<addr+n
      code=bytearray(b[offset+x-addr:offset+n])
   pos+=size
  assert symbols['_memcpy']==symbols['_memmove'] and symbols['_secure_memset']==symbols['_memset']
  self.entry={k:START+v-x for k,v in symbols.items()}
  self.hash=hashlib.sha256(b).hexdigest()
  u=self.u=U.Uc(U.UC_ARCH_ARM64,U.UC_MODE_ARM)
  u.mem_map(START,0x4000);u.mem_map(DATA,0x10000);u.mem_map(STACK-0x4000,0x4000)
  asm=[];ret=0
  for i in md.disasm(bytes(code),START):
   at=i.address-START
   asm.append(f'{i.address:x} {i.mnemonic} {i.op_str}')
   if i.mnemonic=='pacibsp':code[at:at+4]=bytes.fromhex('1f2003d5')
   if i.mnemonic=='retab':code[at:at+4]=bytes.fromhex('c0035fd6');ret+=1
   if i.mnemonic=='dc':
    assert 'zva' in i.op_str and i.address>=self.entry['_bzero']
    # Explicitly model the port's 64-byte DC ZVA granule.
    reg=int(i.op_str.split('x')[-1])
    def clear(u,a,n,d,r=reg):
     ptr=u.reg_read(R+r)
     assert ptr%64==0 and self.dest<=ptr and ptr+64<=self.dest+self.length
     u.mem_write(ptr,bytes(64))
    u.hook_add(U.UC_HOOK_CODE,clear,begin=i.address,end=i.address)
    code[at:at+4]=bytes.fromhex('1f2003d5')
   if i.address>=self.entry['_memset'] and i.mnemonic=='retab' and sum(s.endswith('retab ') for s in asm if int(s.split()[0],16)>=self.entry['_memset'])==2:break
  assert ret>=8,ret
  (w/(path.name+'.mem.asm')).write_text('\n'.join(asm))
  u.mem_write(START,bytes(code))
  def basic(u,addr,size,_):self.steps+=size//4
  u.hook_add(U.UC_HOOK_BLOCK,basic)
  u.reg_write(SP,STACK);u.reg_write(FP,0x12abcd);u.reg_write(LR,RETURN)
  for i in range(18,29):u.reg_write(R+i,i*54321)
  self.cases=0
 def run(self,name,dst,source,n):
  u=self.u;copy=name in ('_bcopy','_memmove')
  self.dest=dst;self.length=n
  lo=max(DATA,min(dst,source if copy else dst)-32);hi=min(END,max(dst,source if copy else dst)+n+32)
  buf=raw[:hi-lo];u.mem_write(lo,buf);start=dst-lo
  want=buf[:start]+(buf[source-lo:source-lo+n] if copy else bytes([source&255 if name=='_memset' else 0])*n)+buf[start+n:]
  args=(source,dst,n) if name=='_bcopy' else (dst,n,0) if name=='_bzero' else (dst,source,n)
  for i,value in enumerate(args):u.reg_write(R+i,value)
  self.steps=0
  try:u.emu_start(self.entry[name],RETURN,count=100000)
  except Exception:print(name,dst,source,n,hex(u.reg_read(PC)));raise
  assert u.reg_read(PC)==RETURN and u.reg_read(SP)==STACK and u.reg_read(FP)==0x12abcd
  assert u.reg_read(R)==dst and u.mem_read(lo,hi-lo)==want,(name,dst,source,n,self.hash)
  if self.cases%64==0:
   for i in range(18,29):assert u.reg_read(R+i)==i*54321
  self.cases+=1
  return self.steps
rng=random.Random(78);raw=rng.randbytes(65536)
oldcpu=Engine(b77/'dada-v77-kernel');newcpu=Engine(w/'dada-v78-kernel')
def both(name,d,s,n):
 return [e.run(name,d,s,n) for e in (oldcpu,newcpu)]
summary={}
for name in ('_memmove','_bzero','_memset'):
 summary[name]={}
 for n in [0,1,2,3,4,6,7,8,12,16,24,31,32,40,48,63,64,80,96,128,160,224,272,512,1024,4096,16384]:
  d=DATA+32768;source=DATA if name=='_memmove' else 0xabcd
  summary[name][n]=both(name,d,source,n)
 print(name,summary[name],flush=True)
if '--quick' not in sys.argv:
 sizes=list(range(270))+[300,319,320,321,351,352,353,511,512,513,777,1023,1024,1025,2047,2048,2049,4095,4096,4097,16383,16384]
 for n in sizes:
  for source in [DATA,END-n]:
   for delta in [-n-1,-n,-65,-33,-32,-17,-8,-2,-1,0,1,2,7,8,9,15,16,17,31,32,33,63,64,65,n,n+1]:
    dest=source+delta
    if DATA<=dest and dest+n<=END:both('_memmove',dest,source,n)
   for op in ['_bzero','_memset']:both(op,source,0x0102030405060708,n)
  for a in range(32):
   q=DATA+0x6000+a; delta=rng.randrange(-max(1,n),max(1,n)+1)
   both('_bcopy' if a&1 else '_memmove',q,q+delta,n)
   both('_memset' if a&1 else '_bzero',q,rng.getrandbits(64),n)
 for i in range(6500):
  n=rng.randrange(0,4097);dst=DATA+8192+rng.randrange(8192)
  both('_memmove',dst,dst+rng.randrange(-4200,4201),n)
 counts=collections.Counter()
 for l in (w/'calls77.txt').read_text().splitlines():
  name=l.split('>')[1].split('<')[-1]
  if name=='_hakios_dada_gpu_wait_fence_irq':continue
  arg='1' if name=='_bzero' else '2'
  t=re.findall(r'mov\s+[xw]'+arg+r', #(\d+)',l)
  if len(t)==1 and int(t[0])<=16384:counts[(name,int(t[0]))]+=1
 metrics={}
 for (name,n),count in counts.items():
  pair=both({'_secure_memset':'_memset','_ovbcopy':'_bcopy'}.get(name,name),DATA+32768,DATA,n)
  m=metrics.setdefault(name,dict(sample_sites=0,v77=0,v78=0,higher=0))
  m['sample_sites']+=count;m['v77']+=count*pair[0];m['v78']+=count*pair[1];m['higher']+=count*(pair[1]>pair[0])
 print('static immediate heuristic only',metrics)
 print('matched pairs',oldcpu.cases,newcpu.cases)
 (w/'mem-results.json').write_text(json.dumps(dict(baseline=oldcpu.hash,new=newcpu.hash,models='64-byte dc zva, pacibsp/retab as nop/ret',comparisons=newcpu.cases,aligned_counts=summary,estimated_immediate_sites=metrics),indent=2))
