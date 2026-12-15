from pathlib import Path
import subprocess as sp
s=Path('hakios_dada_cpu.c').read_text()
def take(x,y):
 i=s.index(x)
 return s[i:s.index(y,i)]
code=r"""#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
#define MAX(a,b) ((a)>(b)?(a):(b))
static const char *device;
static bool matches_chip;
const char *hakios_soc_device(void){return device;}
bool hakios_soc_is_sm8750(void){return matches_chip;}
"""
code+=take('static bool\ndada_uses_rm_governor','/* ---- End pure v58-w6 NX789J DDR')
code+=take('struct dada_cpu_profile_cfg {','static uint32_t\ndada_cpu_level_for_max_khz')
code+=take('#define DADA_THERM_CRIT_HALVE_DC_W52','static inline int\ndada_ios_thermal_pressure_w52')
code+=r"""
static uint32_t cpu(bool rm,int t,int peak,uint32_t cap,uint32_t top){
 struct dada_cpu_profile_cfg cfg;
 dada_cpu_profile_params(2,rm?2400000:0,0,0,rm?750:950,rm?700:900,rm?850:1050,true,&cfg);
 assert(cfg.perf_max_khz==3532800 && cfg.prime_max_khz==4089600);
 return dada_cpu_thermal_step_cap_w52(rm,true,2,0,1,t,peak,cfg.cpu_hot_dc,cfg.cpu_cool_dc,cfg.cpu_too_hot_dc,dada_any_too_hot_dc_w52(rm,false,950,2,0),cap,top);
}
static uint32_t gpu(bool rm,int t,int peak,uint32_t cap){
 return dada_gpu_thermal_step_cap_v68(rm,true,2,0,t,peak,rm?750:950,rm?700:900,rm?850:1050,dada_any_too_hot_dc_w52(rm,false,950,2,0),cap,3,14);
}
int main(void){
 matches_chip=true;
 assert(!dada_uses_rm_governor());
 device="dodge";assert(!dada_uses_rm_governor());
 device="dada";matches_chip=false;assert(!dada_uses_rm_governor());
 matches_chip=true;bool d=dada_uses_rm_governor();assert(d);
 device="nx789j";bool r=dada_uses_rm_governor();assert(r);
 uint32_t a,i,z;bool dyn;
 dada_cpu_ddr_gov_resolve(d,true,false,0,false,0,false,0,&a,&i,&z,&dyn);
 assert(dyn && a==0x2000 && i==0x600 && z==0x200);
 assert(dada_cpu_ddr_boot_ib(d,true,false,0)==0);
 assert(dada_cpu_stage_resolve(false,0,d)==3);
 assert(cpu(false,1011,1011,13,13)==6 && cpu(d,1011,1011,13,13)==12);
 assert(cpu(d,680,1011,15,15)==15);
 assert(cpu(d,990,990,13,13)==13 && cpu(d,991,991,13,13)==12);
 assert(cpu(d,1071,1071,13,13)==11 && cpu(d,1150,1150,13,13)==6);
 assert(gpu(false,680,1011,14)==3 && gpu(d,680,1011,14)==14);
 assert(gpu(d,880,880,14)==14 && gpu(d,881,881,14)==13 && gpu(d,951,951,14)==12);
 assert(gpu(d,1050,1050,14)==3 && gpu(d,720,1121,14)==3);
 assert(gpu(d,720,720,3)==5 && cpu(d,780,780,6,13)==8);
 unsigned n=0;
 for(int t=-200;t<=1250;t++)for(int p=t;p<=1250;p+=19)for(unsigned c=3;c<=14;c++){
  uint32_t x=cpu(d,t,p,c,15),y=gpu(d,t,p,c);
  assert(x==cpu(r,t,p,c,15)&&x<=15 && y==gpu(r,t,p,c) && y>=3 && y<=14);
  if(t>=1050 || p>1120)assert(y==3);
  if(p>=1150)assert(x<=7);
  n++;
 }
 printf("PASS %u combinations, zero fan. Simulated one update from full caps, domain 101.1C, GPU 68C: old prime 13->6 new 13->12, old GPU 14->3 new 14->14. No duration or score prediction.\n",n);
}"""
Path('proof89.c').write_text(code)
for compiler in ['clang','gcc']:
 sp.run([compiler,'-O1','-no-pie','-fsanitize=undefined,address','-fno-sanitize-recover=all','proof89.c','-o','proof89'],check=True)
 sp.run(['./proof89'],check=True)
