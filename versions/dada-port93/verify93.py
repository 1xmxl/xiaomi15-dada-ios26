from pathlib import Path as P
import subprocess as sp,re,json,hashlib,runpy
v=runpy.run_path('../build-v71-kernel.py')
src=v['XNU_SRC'];obj=v['XNU_OBJ']
h=lambda f:hashlib.sha256(P(f).read_bytes()).hexdigest()
m=json.loads(P('joined.json').read_text())
assert len(m)==1147 and all(h(k)==a for k,a in m.items())
files={P(k).name.removeprefix('port85-'):P(k) for k in m}
assert len(files)==1147
b=json.loads(P('../dada-port92/joined.json').read_text())
prior={P(k).name.removeprefix('port85-'):a for k,a in b.items() if not k.endswith('-kernel')}
delta=sorted(k for k in prior if prior[k]!=h(files[k]))
print('delta',delta,flush=True)
assert delta==['MiniIOMobileFramebuffer.cpo','RedwoodGPU.cpo','hakios_dada_cpu.o','hakios_dada_dpu.o']
assert h('../dada-port86-gpu/hakios_dada_gpu.c')==h('../dada-port86/rm/patches/xnu-12377/added/bsd/dev/hakios_dada_gpu.c')
def cmd(n):
 r=json.loads((obj/('osfmk/DEVELOPMENT/'+n+'.o.json')).read_text().strip().rstrip(','))
 a=r['arguments'];a[0]='clang-21'
 assert '-O2' in a and '+pan' in a and '+lse' in a and '+rcpc' in a and '+ssbs' in a
 assert not any(i.startswith('-fsanitize=') for i in a)
 return r,a
for n in ['pmap','cpu','thread','arm_init','zalloc','sched_prim']:
 r,a=cmd(n)
 print(n,'O2 pan lse rcpc ssbs',files[n+'.o'].parent.name)
r,a=cmd('pmap')
for x in ['-o','-MF','-MJ','-MT']:
 if x in a:
  i=a.index(x);del a[i:i+2]
a=[x for x in a if x not in ['-c','-MD','-MMD','-MP']]
a[a.index(r['file'])]=str(P('../dada-port89/pmap.c').resolve())
a[1:1]=['-iquote',str(P(r['file']).parent),'-Xclang','-target-feature','-Xclang','+tlb-rmi','-D__ARM_RANGE_TLBI__=1']
def pre(x):
 return sp.check_output(a+['-E',x],cwd=r['directory'],text=True)
mac=pre('-dM')
pp=pre('-P')
for k in ['__ARM_RANGE_TLBI__','__ARM_MIXED_PAGE_SIZE__','HAS_16BIT_ASID','__ARM_KERNEL_PROTECT__','CONFIG_DTRACE','MACH_ASSERT','CONFIG_ZLEAKS']:
 print([i for i in mac.splitlines() if i.startswith('#define '+k+' ')])
print([x[:110] for x in pp.splitlines() if 'do_commpage_flush' in x or 'BATCH_SIZE =' in x or 'gARM_FEAT_TLBIRANGE' in x][:14])
assert 'gARM_FEAT_TLBIRANGE' in pp and 'const uint64_t commpage_shift' not in pp and 'BATCH_SIZE = 128' in pp
dis=sp.check_output(['llvm-objdump','-d','--mattr=+tlb-rmi','joined93-kernel'],text=True)
ins=re.findall(r'\btlbi\s+([a-z0-9]+)',dis)
for op in ['rvaale1is','rvale1is','rvaae1is','rvae1is','rvaae1','vae1is','vmalle1is']: assert op in ins,op
assert 'ID_AA64ISAR0_EL1' in dis
print('range',sorted(set(i for i in ins if i.startswith('r'))))
tl=(src/'osfmk/arm64/tlb.h').read_text()
reg=(src/'osfmk/arm64/proc_reg.h').read_text()
hdr='\n'.join(i for i in (tl+reg).splitlines() if re.match(r'#define (?:TLBI_ASID_|RTLBI_|ARM64_TLB_RANGE_|tlbi_asid\(|rtlbi_)',i))
i=tl.index('static inline uint64_t\ngenerate_rtlbi_param')
code='#include <stdint.h>\n#include <assert.h>\n#include <stdio.h>\ntypedef uint32_t ppnum_t;typedef uint64_t vm_offset_t;\n'+hdr+'\n'+tl[i:tl.index('\n}',i)+2]+r'''
int main(void){
 for(int sh=12;sh<=14;sh+=2){
  for(unsigned n=2;n<=ARM64_TLB_RANGE_MAX_PAGES;n++){
   uint32_t asid=n&65535;uint64_t p=((uint64_t)n*113+5)&RTLBI_ADDR_MASK;
   uint64_t v=generate_rtlbi_param(n,asid,p<<sh,sh);
   unsigned scale=(v>>44)&3,num=(v>>39)&31,g=2u<<(5*scale);
   assert((v>>48)==asid && (v&RTLBI_ADDR_MASK)==p && ((v>>46)&3)==(unsigned)(sh==12?1:2));
   assert((num+1)*g>=n && num*g<n);
  }
 }
 puts("PASS 4194302 TLB range encodings");
}
'''
P('tlb93.c').write_text(code)
def run(name):
 for cc in ['clang','gcc']:
  sp.run([cc,'-O2','-fsanitize=address,undefined','-fno-sanitize-recover=all','-no-pie',name+'.c','-o',name],check=True)
  sp.run(['./'+name],check=True)
run('tlb93')
s=P('hakios_dada_cpu.c').read_text()
donor=P('../dada-port86/rm/patches/xnu-12377/added/bsd/dev/hakios_dada_cpu.c').read_text()
names=['gpu_next_level_v28','ddr_target_ib_v28','ddr_target_ib_v56','ddr_hold_ticks_v56','ddr_smooth_target_ib_w26','ddr_step_down_ib_w26','ddr_target_ib_w47','ddr_step_down_ib_w47','gpu_next_level_w48','ddr_hold_ticks_w49','ddr_step_down_ib_w49','gpu_bridge_update_w54','gpu_next_level_w54','ddr_target_ib_w54','gpu_next_level_v70']
code='''#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <assert.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
'''
code+='\n'.join(x for x in s.splitlines() if re.match('#define (WINDOW_MS |DADA_DDR_|DADA_GBURST_|DADA_GPU_)',x))+'\n'
i=s.index('struct dada_gpu_bridge_w54 {')
code+=s[i:s.index('};',i)+2]+'\n'
for n in names:
 j=s.index('\ndada_'+n+'(')
 block=s[s.rindex('static ',0,j):s.index('\n}',j)+2]
 assert block in donor,n
 code+=block+'\n'
code+=r'''
int main(void){
 struct dada_gpu_bridge_w54 b={0};
 uint32_t down=0;bool sustained=false;
 for(int i=0;i<10;i++) sustained=dada_gpu_bridge_update_w54(&b,1,false,20,true,900);
 assert(sustained);
 for(unsigned cap=3;cap<=14;cap++) for(int t=450;t<=950;t+=5) for(unsigned busy=0;busy<=1000;busy+=10){
  unsigned g=dada_gpu_next_level_v70(1,2,false,0,true,true,0,t,3,busy,busy,3,cap,9,9,15,&down);
  assert(g>=3 && g<=cap);
  if(t<800)assert(g==cap);
  unsigned ib=dada_ddr_target_ib_w54(1,false,false,0,false,true,true,g,busy,busy,0,384000,0,0,0,1017600,0,0,0x3fff,0x2000,0x600,0x200);
  assert(ib>=0x600 && ib<=0x3fff);
  if(g>=11)assert(ib==0x3fff);
 }
 assert(dada_ddr_target_ib_w54(1,true,false,0,true,true,true,14,900,900,15,3532800,990,3532800,13,4089600,990,4089600,0x3fff,0x2000,0x600,0x200)==0x200);
 for(int i=0;i<80;i++)sustained=dada_gpu_bridge_update_w54(&b,1,false,20,false,0);
 assert(!sustained);
 assert(dada_ddr_step_down_ib_w49(1,false,0,0x3fff,0x600,0x2000,0x600,0x200)==0x1000);
 puts("PASS 122412 GPU/DDR cases, active, dark, decay; 15 donor helpers");
}
'''
P('bridge93.c').write_text(code)
run('bridge93')

