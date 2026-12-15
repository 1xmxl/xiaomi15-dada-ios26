from asm80 import *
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
   uc.reg_write(R,2000000100+(sleep_ns if addr==s["_mach_continuous_time"] else 0))
  elif addr==s['_absolutetime_to_nanoseconds']:
   uc.mem_write(uc.reg_read(R+1),struct.pack('<Q',uc.reg_read(R)))
  else:return
  uc.reg_write(PC,uc.reg_read(LR))
 u.hook_add(U.UC_HOOK_CODE,step)
 u.mem_write(P+0xe0,struct.pack('<Q',P+2048))
 rows={}
 for n in [32,24,40,72,16,8,0]:
  for sec,ns in [(0,0),(1,0),(2,101),(2,7500000),(20,0)]:
   buf=struct.pack('<IIqqII',1234,0,sec,ns,0,0)+bytes(40)
   u.mem_write(P+1024,buf)
   u.mem_write(P+512+0x30,struct.pack('<QI',P+1024,n))
   u.mem_write(STACK-4096,b'\xcc'*4096)
   for reg,t in [(SP,STACK),(LR,RETURN),(R,P),(R+1,0x47),(R+2,P+512)]:u.reg_write(reg,t)
   trace=[]
   try:u.emu_start(x,RETURN,count=500)
   except Exception:print('last',list(map(hex,trace[-7:])));raise
   assert u.reg_read(PC)==end,(n,hex(u.reg_read(PC)),list(map(hex,trace[-9:])))
   args=[u.reg_read(R+i) for i in range(3)]
   left=-(0 if uptime else sleep_ns)+(sec if n>=16 else 0)*1000000000+(ns if n>=24 else 0)-2000000100
   assert args==[1234 if n else 0,max(0,min(5000000,(left+999)//1000)),0],args
   rows[f'{n}/{sec}/{ns}']=[len(trace),trace.count(s['_memcpy']),trace.count(s['_mach_continuous_time'])+trace.count(s['_mach_absolute_time']),args[1]]
 return rows
paths=[b79/'dada-v79-kernel',w/'dada-v80-kernel']
r0,r1=map(trial,paths)
pairs={k:[v,r1[k]] for k,v in r0.items()}
for k in list(pairs)[:10]:print(k,pairs[k])
clock={}
for sleep in [1000,8000000,52000000000,3600000000000]:
 ref=trial(paths[0],sleep);cur=trial(paths[1],sleep)
 rollback=trial(paths[1],sleep,0);explicit=trial(paths[0],sleep,1)
 for k,pair in pairs.items():
  assert pair[0][3]==pair[1][3]
  assert cur[k][3]==pair[1][3]==explicit[k][3] and ref[k][3]==rollback[k][3]
 clock[sleep]=[ref['32/2/7500000'][3],cur['32/2/7500000'][3]]
print('clock offsets ns -> old,new us',clock)
(w/'gpuemu80.json').write_text(json.dumps({'hashes':[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths],'clock':clock,'rows':pairs},indent=2))