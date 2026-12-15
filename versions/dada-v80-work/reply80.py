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
   args.append([uc.reg_read(R+i) for i in range(3)]);uc.reg_write(R,1);uc.reg_write(PC,uc.reg_read(LR));return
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
 for n in range(73):
  sec,ns=2,7500000
  for outcnt in sorted({0,7,24,32,n,n+1,90}):
   buf=struct.pack('<IIqqII',1234,0,sec,ns,0,0)+bytes(40)
   u.mem_write(P+1024,buf)
   u.mem_write(P+512+0x30,struct.pack('<QI',P+1024,n))
   u.mem_write(STACK-4096,b'\xcc'*4096)
   for reg,t in [(SP,STACK),(LR,RETURN),(R,P),(R+1,0x47),(R+2,P+512)]:u.reg_write(reg,t)
   args=[];trace=[]
   dst=P+2304
   u.mem_write(dst-8,b'\xa6'*120)
   u.mem_write(P+512+0x58,struct.pack('<QI',dst,outcnt))
   try:u.emu_start(x,RETURN,count=500)
   except Exception:print('last',list(map(hex,trace[-7:])));raise
   assert u.reg_read(PC)==RETURN and u.reg_read(R)==0 and u.reg_read(SP)==STACK
   written=min(outcnt,n)
   assert u.mem_read(dst-8,120)==b'\xa6'*8+buf[:written]+b'\xa6'*(112-written)
   assert struct.unpack('<I',u.mem_read(P+512+0x60,4))[0]==written
   assert len(args)==1
   rows[f'{n}/{outcnt}']=[args,len(trace)]
 return rows
paths=[b79/'dada-v79-kernel',w/'dada-v80-kernel']
a,b=map(trial,paths)
assert all(a[k][0]==b[k][0] for k in a)
diff={k:[a[k][1],b[k][1]] for k in a}
print(len(diff),'full return comparisons',[(k,diff[k]) for k in ['24/24','32/32','40/40','72/72']])
(w/'reply80.json').write_text(json.dumps(dict(hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths],counts=diff),indent=2))
