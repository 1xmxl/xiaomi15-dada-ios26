from pathlib import Path
import subprocess
w=Path(__file__).resolve().parent
x=w.parent/'xnu-v64/src/osfmk/arm64/hakios_cpu_idle.c'
old=x.read_text()
new=(w/x.name).read_text()
def fun(s,key):
    a=s.index(key)
    return s[a:s.index('\n}',a)+2]
f='bool\nhakios_should_promote_running_thread('
src='''#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#define os_atomic_load(p,m) (*(p))
static int hakios_sched_panel_dark,hakios_prime_bias_mode;
static uint64_t pm;
static uint64_t hakios_prime_cpu_mask(void){return pm;}
'''
src+='\n'.join((fun(old,'static inline int\nhakios_prime_tier_for_pri('),fun(old,'static inline bool\nhakios_should_override_idle_hint_pure_ex('),fun(old,f).replace('hakios_should_promote_running_thread','baseline'),fun(new,f)))
src+=r'''
int main(void){
 unsigned long n=0;
 for(int cores=7;cores<=8;cores++)
 for(int scenario=0;scenario<3;scenario++){
 pm=scenario==0 ? 3ULL<<(cores-2) : scenario==1?0:3;
 for(int mode=0;mode<=2;mode++)
 for(int dark=0;dark<=1;dark++)
 for(int cpu=0;cpu<cores;cpu++)
 for(int pri=0;pri<128;pri++)
 for(unsigned idle=0;idle<(1u<<cores);idle++){
  hakios_prime_bias_mode=mode;hakios_sched_panel_dark=dark;
  assert(baseline(cpu,idle,pri)==hakios_should_promote_running_thread(cpu,idle,pri));
  if(!(idle&~(1ULL<<cpu))) assert(!hakios_should_override_idle_hint_pure_ex(cpu,idle,pm,pri,mode,dark));
  n++;
 }
 }
 printf("scheduler cases: %lu\n",n);
}
'''
(w/'test.c').write_text(src)
subprocess.run(['clang-21','-O1','-fsanitize=undefined','-fsanitize-trap=undefined',str(w/'test.c'),'-o',str(w/'test')],check=True)
subprocess.run([str(w/'test')],check=True)
