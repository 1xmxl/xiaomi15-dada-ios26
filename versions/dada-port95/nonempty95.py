import sys,struct,itertools
from pathlib import Path as P
sys.path.insert(0,'tmp/emu')
from unicorn import *
from unicorn.arm64_const import *
from capstone import *
dec=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
class Sim:
 def __init__(s,path):
  b=P(path).read_bytes()
  s.a={n[1:]:int(x,16)&0xffffffff for x,t,n in (l.split() for l in P(P(path).name+'.sym').read_text().splitlines())}
  u=s.u=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
  u.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
  u.mem_map(0x7000000,0x1900000);u.mem_map(0x10000,0x9000)
  pos=32
  for _ in range(struct.unpack_from('<I',b,16)[0]):
   cmd,n=struct.unpack_from('<II',b,pos)
   if cmd==25:
    name,addr,size,off,fs=struct.unpack_from('<16sQQQQ',b,pos+8)
    if fs:u.mem_write(addr&0xffffffff,b[off:off+fs])
   pos+=n
  # Simulate a monotonic clock at t=1000 and a warm topology. No real hardware calls.
  u.mem_write(s.a['mach_absolute_time'],bytes.fromhex('007d80d2c0035fd6'))
  def hook(u,pc,size,data):
   s.n+=1
   if pc==s.a['mach_absolute_time']:s.time+=1
  u.hook_add(UC_HOOK_CODE,hook)
  for k,v in [('prime_mask_inited',1),('prime_mask_cached',96),('gpu_burst_window_ticks',50),('touch_window_ticks',50),('compute_burst_window_ticks',50),('sched_boot_boost',0),('boot_boost_deadline',800)]:
   u.mem_write(s.a['hakios_'+k],struct.pack('<I' if k in ('prime_mask_inited','sched_boot_boost') else '<Q',v))
 def run(s,fn,mode,dark,burst,touch,qlight,pri,idle,hint):
  u=s.u;s.n=s.time=0
  for k,v in [('prime_bias_mode',mode),('sched_panel_dark',dark),('sched_quiet_light',qlight)]:
   u.mem_write(s.a['hakios_'+k],struct.pack('<I',v))
  for k,v in [('hakios_compute_burst_last_abs',burst),('redwood_touch_last',touch),('hakios_gpu_burst_last_abs',0)]:
   u.mem_write(s.a[k],struct.pack('<Q',v))
  u.mem_write(0x10800,struct.pack('<I',5))
  argv=[(idle,pri,0x10800),(hint,idle,pri),(hint,idle,pri,1)][fn]
  for x,v in enumerate(argv):u.reg_write(UC_ARM64_REG_X0+x,v)
  u.reg_write(UC_ARM64_REG_SP,0x18000);u.reg_write(UC_ARM64_REG_LR,0x11000)
  try:u.emu_start(s.a['hakios_'+names[fn]],0x11000,count=600)
  except UcError:
   pc=u.reg_read(UC_ARM64_REG_PC);print(hex(pc),list(dec.disasm_lite(bytes(u.mem_read(pc,4)),pc)));raise
  assert u.reg_read(UC_ARM64_REG_PC)==0x11000
  return (u.reg_read(UC_ARM64_REG_W0),bytes(u.mem_read(0x10800,4))),s.n,s.time
names=['pick_idle_cpu','should_override_idle_hint','should_migrate_perf_to_prime']
a=Sim('../dada-port93/joined93-kernel');b=Sim('perf95-kernel')
for mode,dark,burst,touch,quiet in [(1,0,990,0,0),(1,0,0,0,1),(1,0,0,999,0),(1,1,0,0,0),(2,0,0,0,0),(0,0,0,0,0),(1,0,950,950,0)]:
 for fn in range(3):
  old=new=t0=t1=n=0
  for pri,mask,hint in itertools.product([4,20,31,36,37,47,79,80,85,93,96],[1,16,31,32,64,96,127],[0,5]):
   args=fn,mode,dark,burst,touch,quiet,pri,mask,hint
   e,i,j=a.run(*args);r,l,m=b.run(*args)
   assert e==r,(args,e,r)
   old+=i;new+=l;t0+=j;t1+=m;n+=1
  print('state',mode,dark,burst,touch,quiet,names[fn],n,old,new,round((new/old-1)*100,2),'%',t0,t1,flush=True)
print('PASS 3234 linked ARM64 cases')

