from base95 import *
def fn(s,k):
 a=s.index('\n'+k+'(');return s[a:s.index('\n}',a)+2]
old=(root/'dada-port94/hakios_cpu_idle.c').read_text()
new=P('hakios_cpu_idle.c').read_text()
co=(base/'hakios_dada_cpu.c').read_text()
cn=P('hakios_dada_cpu.c').read_text()
code=r'''#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>
#define MAX(a,b) ((a)>(b)?(a):(b))
#define MIN(a,b) ((a)<(b)?(a):(b))
#define os_atomic_load(p,m) (*(p))
#define os_atomic_inc(p,m) (++*(p))
#define os_atomic_load_wide(p,m) (*(p))
static uint64_t mask;
static int hakios_prime_bias_mode,hakios_sched_panel_dark,hakios_sched_quiet_light;
static int hakios_sched_compute_mig,hakios_sched_to_prime,hakios_sched_to_perf,hakios_sched_quiet_perf,hakios_sched_prime_guard,hakios_sched_hint_migr,hakios_sched_quiet_keep;
static uint64_t hakios_prime_cpu_mask(void){return mask;}
static int touch_state,burst_state;
static bool hakios_compute_burst_active_now_w46(void){return burst_state;}
static bool hakios_touch_active_now(void){return touch_state==1;}
static bool hakios_gpu_burst_active_now_w32(void){return touch_state==2;}
static bool hakios_boot_boost_active_now_w29(void){return touch_state==3;}
'''
code+=old[old.index('/* ---- Pure Oryon'):old.index('/* W46_COMPUTE_UPMIGRATE_PURE_END */')]
for k,ty in [('hakios_should_override_idle_hint','bool'),('hakios_pick_idle_cpu','int'),('hakios_should_migrate_perf_to_prime','bool')]:
 for s,suffix in [(old,'_old'),(new,'_new')]:code+='\nstatic '+ty+fn(s,k).replace('\n'+k+'(','\n'+k+suffix+'(')+'\n'
code+='\nstatic uint32_t '+fn(cn,'opp_ceiling95')+'\n'
for k in ['dada_cpu_effective_boost_khz','dada_cpu_touch_boost_khz_v28']:
 code+='\nstatic uint32_t '+fn(cn,k)+'\n'
for src95,label in [(co,'old'),(cn,'new')]:
 start=src95.index('\t\t\tuint32_t '+('want = 0;' if label=='old' else 'top95 ='),src95.index('uint64_t want_khz = dada_cpu_target_khz_v72'))
 middle=src95.index('\t\t\tif (eff_cap[d] < pre_dark_cap',start)
 end=src95.index('\t\t\tif (boost_khz != 0 && level[d] <',middle)
 code+='static unsigned opp_'+label+'''(uint32_t d,uint32_t profile,uint32_t eff_mode,uint32_t boost_khz,uint32_t touch_stage,uint64_t want_khz,uint32_t eff,uint32_t lvl){
 uint32_t g_cpu_profile=profile,eff_cap[2]={eff,eff},level[2]={lvl,lvl};bool boosted=touch_stage!=0,cpu_below_boost=false;
'''+src95[start:middle]+src95[end:src95.index('\t\t\tif (!short_sample)',end)]+'''
 return want*2+cpu_below_boost;
}
'''
code=code.replace('static unsigned opp_old','static struct{uint32_t top_sustained,khz[64];}dom[2];static bool opp_sorted95[2];\nstatic unsigned opp_old')
code+=r'''
struct recount_processor{uint64_t rpr_idle_time_mach,rpr_state_last_abs_time;};
struct proc{struct recount_processor pr_recount;};
static struct proc p0;
typedef struct proc *processor_t;
#define PROCESSOR_NULL NULL
static processor_t cpu_to_processor(int cpu){return cpu?&p0:NULL;}
static uint64_t stamp;
static uint64_t mach_absolute_time(void){return stamp;}
static uint64_t '''+fn(new,'hakios_cpu_idle_mach')+r'''
static unsigned seed=314159;
static unsigned rng(void){seed=seed*1664525u+1013904223u;return seed;}
int main(void){
 unsigned long long n=0;
 int primes[]={0,96,192,1,3,64,48};int ids[]={-1,0,2,4,5,6,7,63,64};
 int ps[]={-1,0,4,20,21,30,31,32,36,37,45,46,47,79,80,85,86,92,93,96,97,127};
 for(unsigned mi=0;mi<7;mi++)for(int mode=0;mode<3;mode++)for(unsigned state=0;state<32;state++){
 mask=primes[mi];hakios_prime_bias_mode=mode;hakios_sched_panel_dark=state&1;hakios_sched_quiet_light=(state>>1)&1;burst_state=(state>>2)&1;touch_state=state>>3;
 for(unsigned p=0;p<sizeof(ps)/sizeof(*ps);p++)for(unsigned m=0;m<128;m++){
 int pri=ps[p],prev=(int)((m+p)%9)-1,prev2=prev;
 int a=hakios_pick_idle_cpu_old(m,pri,&prev),b=hakios_pick_idle_cpu_new(m,pri,&prev2);
 assert(a==b&&prev==prev2);n++;
 for(int j=0;j<9;j++){int hint=ids[j];
 assert(hakios_should_override_idle_hint_old(hint,m,pri)==hakios_should_override_idle_hint_new(hint,m,pri));
 assert(hakios_should_migrate_perf_to_prime_old(hint,m,pri,true)==hakios_should_migrate_perf_to_prime_new(hint,m,pri,true));n+=2;}
 }}
 printf("PASS %llu scheduler decisions and cursor comparisons\n",n);
 for(unsigned j=0;j<2000000;j++){
 unsigned d=rng()>>31,top=(rng()>>16)%64;dom[d].top_sustained=top;
 for(unsigned i=0;i<64;i++)dom[d].khz[i]=(300000+i*65000);
 if(j%4==1)dom[d].khz[3]=dom[d].khz[2];if(j%4==2)dom[d].khz[2]=6000000;
 opp_sorted95[d]=(j%4==0||j%4==3);
 uint64_t want=(j%11==0)?UINT64_MAX:(j%3==0?dom[d].khz[top]:rng()%5500000);
 unsigned cap=(rng()>>16)%64,lvl=(rng()>>16)%64,mode=(rng()>>16)%3,profile=(rng()>>16)%3,b=rng()%4200000,t=(rng()>>16)%3;
 if(j%17==0)b=0;
 assert(opp_old(d,profile,mode,b,t,want,cap,lvl)==opp_new(d,profile,mode,b,t,want,cap,lvl));
 stamp=rng();uint64_t z=rng(),tm=rng(),is_idle=(j&1);
 p0.pr_recount=(struct recount_processor){z,tm|(is_idle<<63)};
 assert(hakios_cpu_idle_mach(1)==z+(is_idle?stamp-tm:0));
 assert(hakios_cpu_idle_mach(0)==0);
 }
 puts("PASS 2000000 OPP/boost and 2000000 idle counter inputs");
}
'''
P('proof95.c').write_text(code)
for ccname in ['clang-14','gcc']:
 sp.run([ccname,'-O2','-Wall','-Werror','-Wno-unused-function','-Wno-misleading-indentation','-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all','proof95.c','-o','proof95'],check=True)
 print(ccname,flush=True);sp.run(['./proof95'],check=True)

