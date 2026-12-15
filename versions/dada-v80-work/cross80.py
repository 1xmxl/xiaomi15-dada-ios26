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
  results.append((packet[0],fence,timeout,now));hist.setdefault(status,set()).add((len(trace),trace.count(clock)))
 print(tag,len(results),hist)
 return results,{str(k):sorted(v) for k,v in hist.items()}
a,b,c=[trial(path,tag) for path,tag in zip(paths,['actual','before','after'])]
assert a[0]==b[0]==c[0] and a[1]==b[1]
packets=a[0]
def trial(path,sleep_ns=0,override=None):
 s,x,y,parts,ins=extract(path)
 u=U.Uc(U.UC_ARCH_ARM64,U.UC_MODE_ARM)
 u.ctl_set_cpu_model(U.arm64_const.UC_CPU_ARM64_MAX)
 u.mem_map(0,0x2400000)
 for start,sz,buf in parts:
  if start+sz<0x2000000:u.mem_write(start,buf)
 flag=s['__ZL15gGPUFenceUptime']
 default=int.from_bytes(u.mem_read(flag,4),'little')
 assert default==int('v80' in path.name)
 if override!=None:u.mem_write(flag,struct.pack('<I',override))
 uptime=override if override!=None else default
 for a in ins:
  if a.mnemonic in ['pacibsp','autibsp','retab']:
   u.mem_write(a.address,struct.pack('<I',0xd65f03c0 if a.mnemonic=='retab' else 0xd503201f))
 end=s['__ZL15gpuWaitLockFreejyb']
 def step(uc,addr,size,_):
  if addr==end:
   uc.emu_stop();return
  trace.append(addr)
  if addr==s['_redwood_gpu_ready']:uc.reg_write(R,1)
  elif addr==s['_mach_continuous_time'] or addr==s['_mach_absolute_time']:
   uc.reg_write(R,actual+(sleep_ns if addr==s["_mach_continuous_time"] else 0))
  elif addr==s['_absolutetime_to_nanoseconds']:
   uc.mem_write(uc.reg_read(R+1),struct.pack('<Q',uc.reg_read(R)))
  else:return
  uc.reg_write(PC,uc.reg_read(LR))
 u.hook_add(U.UC_HOOK_CODE,step)
 u.mem_write(P+0xe0,struct.pack('<Q',P+2048))
 rows={}
 for j,(buf,fence,timeout,now) in enumerate(packets):
   n=32
   transit=[0,1,4100,150000][j%4]
   actual=now+transit
   u.mem_write(P+1024,buf)
   u.mem_write(P+512+0x30,struct.pack('<QI',P+1024,n))
   u.mem_write(STACK-4096,b'\xcc'*4096)
   for reg,t in [(SP,STACK),(LR,RETURN),(R,P),(R+1,0x47),(R+2,P+512)]:u.reg_write(reg,t)
   trace=[]
   try:u.emu_start(x,RETURN,count=500)
   except Exception:print('last',list(map(hex,trace[-7:])));raise
   assert u.reg_read(PC)==end,(n,hex(u.reg_read(PC)),list(map(hex,trace[-9:])))
   args=[u.reg_read(R+i) for i in range(3)]
   deadline=now+timeout
   if deadline>=1<<64:deadline=(1<<63)-1
   if not default and deadline==(1<<64)-1:deadline=-1
   expect=max(0,min(5000000,(deadline-actual-(0 if uptime else sleep_ns)+999)//1000))
   assert args==[fence,expect,0],(j,args,expect)
   rows[j]=args[1]
 return rows
paths=[b79/'dada-v79-kernel',w/'dada-v80-kernel']
result={}
for offset in [0,1000,8000000,52000000000,3600000000000]:
 old,new=[trial(p,offset) for p in paths]
 prev=trial(paths[1],offset,0)
 assert all(prev[j]==old[j] for j in old if packets[j][2]<=100000000)
 if not offset:assert all(old[j]==new[j] for j in new if packets[j][2]<=100000000)
 valid=[j for j in new if packets[j][2]<=100000000]
 result[offset]=dict(samples=len(valid),difference=sum(old[i]!=new[i] for i in valid),premature_zero=sum(old[i]==0 and new[i]>0 for i in valid),extreme_differences=sum(old[i]!=new[i] for i in new if i not in valid))
print(result)
(w/'cross80.json').write_text(json.dumps(dict(kernel_hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths],offsets_ns=result),indent=2))
