from asm80 import *
import subprocess
llvm=Path('C:/Program Files/LLVM/bin/llvm-nm.exe')
def symbols(p):
 return sorted(l.split()[-1] for l in subprocess.check_output([str(llvm),'-gU',str(p)],text=True).splitlines() if l.strip())
paths=[b77/'turnip76.dylib',w/'wait-before.dylib',w/'wait-after.dylib']
exports=symbols(paths[0]);assert len(exports)==12 and '_tu_darwin_touch_host' in exports
assert exports==symbols(paths[1])==symbols(paths[2])
assert '_tu_darwin_touch_host' not in symbols(w/'turnip-after.dylib')
def trial(p,tag):
 b=p.read_bytes();u=U.Uc(U.UC_ARCH_ARM64,U.UC_MODE_ARM)
 u.ctl_set_cpu_model(U.arm64_const.UC_CPU_ARM64_MAX)
 u.mem_map(0,0x2400000)
 pos=32
 for _ in range(struct.unpack_from('<I',b,16)[0]):
  cmd,n=struct.unpack_from('<II',b,pos)
  if cmd==25:
   _,addr,size,off,filesz=struct.unpack_from('<16sQQQQ',b,pos+8)
   assert addr+size<P
   u.mem_write(addr,b[off:off+filesz])
  pos+=n
 text=(w/('wait-'+tag+'.asm')).read_text()
 start=int(re.search(r'([0-9a-f]+) <__ZL7rw_calljPKvmPvm>:',text)[1],16)
 got=re.search(r'adrp\s+x8, 0x([a-f0-9]+)[^\n]*\n[^\n]*ldr\s+x8, \[x8, #0x([a-f0-9]+)\]',text)
 u.mem_write(sum(int(v,16) for v in got.groups()),struct.pack('<Q',P+512))
 clock=int(re.search(r'\bbl\s+0x([0-9a-f]+)',text)[1],16)
 ipc=int(re.search(r'w1, #0x47\s+[^\n]+\n[^\n]+\n.*?\bbl\s+0x([0-9a-f]+)',text)[1],16)
 for ins in md.disasm(u.mem_read(start,0x1c00),start):
  if ins.mnemonic in ['pacibsp','autibsp','retab']:u.mem_write(ins.address,struct.pack('<I',0xd65f03c0 if ins.mnemonic=='retab' else 0xd503201f))
 def step(uc,addr,size,_):
  trace.append(addr)
  if addr==clock:
   assert uc.reg_read(R)==8
   uc.reg_write(R,now)
  elif addr==ipc:
   assert uc.reg_read(R+1)==0x47 and uc.reg_read(R+3)==32
   assert uc.reg_read(R+4)==uc.reg_read(R+2)
   assert struct.unpack('<Q',uc.mem_read(uc.reg_read(R+5),8))[0]==32
   packet.append(bytes(uc.mem_read(uc.reg_read(R+2),32)))
   uc.reg_write(R,status)
  else:return
  uc.reg_write(PC,uc.reg_read(LR))
 u.hook_add(U.UC_HOOK_CODE,step)
 results=[];hist={}
 for status,fence,timeout,now in itertools.product([0,0xe00002d6],[1,2,0xfffffffe,0xffffffff],[0,1,999,500000,7500000,100000000,(1<<64)-1],[0,2000000100,52123456789]):
  trace=[];packet=[]
  u.mem_write(P,struct.pack('<QQ',fence,timeout))
  for reg,t in [(R,6),(R+1,P),(R+2,0),(R+3,0),(R+4,0),(SP,STACK),(LR,RETURN)]:u.reg_write(reg,t)
  try:u.emu_start(start,RETURN,count=400)
  except:print(list(map(hex,trace[-8:])));raise
  assert u.reg_read(PC)==RETURN and u.reg_read(SP)==STACK and u.reg_read(R)==status,(hex(u.reg_read(PC)),trace[-6:])
  assert len(packet)==1
  t=now+timeout
  if t>=(1<<64):t=(1<<63)-1
  assert packet[0]==struct.pack('<IIqqII',fence,0,t//1000000000,t%1000000000,0,0),packet
  results.append(packet[0]);hist.setdefault(status,set()).add((len(trace),trace.count(clock)))
 print(tag,len(results),hist)
 return results,{str(k):sorted(v) for k,v in hist.items()}
a,b,c=[trial(path,tag) for path,tag in zip(paths,['actual','before','after'])]
assert a[0]==b[0]==c[0] and a[1]==b[1]
(w/'turncheck80.json').write_text(json.dumps(dict(in_image=False,scope='rw_call method 6 with clock and IOConnect mocked; rebuilt userspace library is an experiment',hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths],exports=exports,cases=len(a[0]),actual=a[1],rebuilt=b[1],candidate=c[1]),indent=2))