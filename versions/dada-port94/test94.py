from base94 import *
import re
orig=(base/'hakios_dada_cpu.c').read_text()
donor=P('donor.c').read_text()
idle=P('idle85.c').read_text()
def fn(s,k):
 i=s.index('\n'+k+'(')+1
 return s[i:s.index('\n}',i)+2]
names=re.findall(r'^(dada_\w+)\(',donor,re.M)
same=[k for k in names if '\n'+k+'(' in orig and fn(orig,k)==fn(donor,k)]
print('donor functions',len(names),'equal',len(same),'differences',sorted(set(names)-set(same)))
P('parity94.json').write_text(json.dumps(dict(donor=h('donor.c'),v93=h(base/'hakios_dada_cpu.c'),same=same,different=sorted(set(names)-set(same))),indent=2))
for k in ('dada_cpu_prime_sc_turbo_cap_w52','dada_cpu_thermal_step_cap_w52','dada_cpu_target_khz_w52','dada_ddr_target_ib_w54','dada_ddr_hold_ticks_w49','dada_cpu_down_hyst_w52','dada_compute_burst_update_w52'):
 assert k in same,k
assert P('hakios_cpu_idle.c').read_text().startswith(idle)
assert fn(idle,'hakios_should_migrate_perf_to_prime_w46') in P('hakios_cpu_idle.c').read_text()
for k in ['main','sched']:
 a=P(k+'/hakios_dada_cpu.c').read_text()
 assert P('diag94.inc').read_text() in a
 assert all(fn(orig,n)==fn(a,n) for n in same)
 assert all(orig.count(n)==a.count(n) for n in ('set_level(','mach_absolute_time(','hottest_of(','hakios_rpmh_write(','thread_block(','thread_wakeup('))
 for f in ['hakios_dada_cpu.o']+(['sched_prim.o'] if k=='sched' else []):
  old=next(i for i in files if i.name==f)
  def deps(p):
   return set(sp.check_output(['llvm-nm','-u',p],text=True).splitlines())
  delta=deps(P(k)/f)-deps(old)
  print(k,f,'new undefined',delta)
  assert delta<={'_d94_dispatch_read','_bzero','_memset'}
code=r'''#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <string.h>
#include <stdarg.h>
#define MAX(a,b) ((a)>(b)?(a):(b))
#define MIN(a,b) ((a)<(b)?(a):(b))
static struct {uint32_t top_sustained;} dom[2]={{15},{13}};
static void absolutetime_to_nanoseconds(uint64_t v,uint64_t *n){*n=v;}
static unsigned lines, bytes, longest;
__attribute__((format(printf,1,2))) static void say(const char *fmt,...) {
 char buf[192];va_list va; va_start(va,fmt);int n=vsnprintf(buf,sizeof buf,fmt,va);va_end(va);
 assert(n>0 && n+6<192);if(n+6>longest)longest=n+6;lines++;bytes+=n+6;
 if(lines<=18)printf("dcpu: %s",buf);
}
#define D94_SCHED 1
#include "sched94.inc"
'''
code+='\n'.join(re.findall(r'^#define DADA_(?:PRIME_(?:TURBO|SC)_\w+|THERM_CRIT_HALVE_DC_W52)\s+.*$',orig,re.M))+'\n'
for k in ['dada_cpu_level_for_max_khz','dada_cpu_prime_sc_boost_cap_w46','dada_cpu_prime_sc_turbo_cap_w52','dada_cpu_thermal_step_cap_w52']:
 code+='static uint32_t '+fn(orig,k)+'\n'
code+='static bool '+fn(idle,'hakios_should_migrate_perf_to_prime_w46')+'\n'
code+=r'''
#include "diag94.inc"
int hakios_prime_bias_get(void){return 1;}
void hakios_prime_sched_stats(uint64_t *p,uint64_t *q,uint64_t *r){*p=20;*q=10;*r=3;}
void hakios_prime_sched_stats_w46(uint64_t *m,uint32_t *b){*m=5;}
int main(void){
 uint32_t khz[16]={[13]=4089600,[14]=4204800,[15]=4320000},count=0;
 for(int f=0;f<=40;f+=40)for(int t=600;t<=1150;t++)for(int b=350;b<=435;b++)
 for(int p=0;p<3;p++){
 uint32_t top=dada_cpu_prime_sc_turbo_cap_w52(true,2,0,0,13,13,13,16,khz,0,p==1?1501:1500,p==2?1251:1250,t,b,0,f);
 assert(top==((p||b>=(f?415:395))?13:t<(f?920:820)?15:t<(f?980:880)?14:13)); count++;
 }
 for(int t=600;t<1150;t++)for(int f=0;f<=40;f+=40)for(int d=0;d<2;d++){
 uint32_t top=d?13:15;
 uint32_t newcap=dada_cpu_thermal_step_cap_w52(1,1,2,f,d,t,t,950,870,1020,1120,top,top);
 assert(newcap==top-(t>(f?1100:1070)?2:t>(f?1030:990)?1:0));count++;
 }
 for(int p=0;p<100;p++)for(int c=0;c<7;c++)for(int m=0;m<128;m++){
 assert(hakios_should_migrate_perf_to_prime_w46(c,m,0x60,p,2,false,true)==(c<5&&(m&96)&&p>=31&&p<80));count++;}
 d94_reset();d94_scheduler(0,96,false);d94_charge(99,0,1);
 for(int i=0;i<100000;i++){
 uint32_t l[]={i?10:16,i<2?12:15},a[]={10,13},e[]={10,15},b[]={950,990},sum[]={4750,990};
 int32_t t[]={1038,810};d94_flags[0]=3;d94_charge(5,0,1);d94_charge(0,1,1);d94_charge(0,2,2000);d94_charge(0,3,1000);
 d94_sample(20,i/50,l,a,e,b,sum,t,390,i%2?0x2000:0x3fff,4,0,127,1,96,0,1038,0,1,2);
 if(i==498){assert(d94_bins[0].pin==9960&&d94_bins[0].ms[16]==20&&d94_bins[1].delay==40&&d94_bins[1].reached==1);}
 if(i%500==499)assert(!d94_span&&!d94_bins[1].high);
 }
 assert(lines==1800);
 fprintf(stderr,"PASS %u policy cases, 100000 diagnostic samples, %u lines, max %u bytes, %u bytes/s synthetic\n",count,lines,longest,bytes/2000);
}
'''
P('unit94.c').write_text(code)
for c in ['clang-14','gcc']:
 sp.run([c,'-O2','-Wall','-Werror','-Wno-sign-compare','-Wno-unused-function','-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all','unit94.c','-o','unit94'],check=True)
 sp.run(['./unit94'],check=True,stdout=open(c+'.samples','w'))
assert h('clang-14.samples')==h('gcc.samples')

