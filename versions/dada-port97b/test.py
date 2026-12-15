from pathlib import Path as P
import subprocess as sp,sys,re,hashlib,json
w=P.cwd()
c=P('hakios_nx789j_modem.c').read_text()
b=P('HakiosBaseband.cpp').read_text()
wifi=P('hakios_dada_wifi.c').read_text()
def fun(name):
 k=c.index('\n'+name+'(')
 return c[c.rindex('\n',0,k-1):c.index('\n}',k)+2]+'\n'
def run(name,s):
 p=P('tmp')/(name+'.c')
 p.write_text(s)
 sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','-I../dada-port96c/newinc','-I../dada-port96c/newinc/sys',p,'-o',p.with_suffix('.exe')],check=True)
 sp.run([p.with_suffix('.exe')],check=True)
pre=r'''
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#define PAGE_MASK 0x3fffULL
static unsigned mode96, start, gps, bridge, fail, failedThread, slot=1, efs=1, cc=1, fake, again, old, dada=1;
static bool PE_parse_boot_argn(const char *k,void *p,size_t n){
 assert(n==4);
 #define KEY(x,v) if(!strcmp(k,x)){*(uint32_t*)p=v;return true;}
 KEY("mpss_probe",mode96) KEY("dada_slot",slot) KEY("dada",dada) KEY("dada_cc",cc)
 KEY("bb_efs",efs) KEY("bb_fake_boot",fake) KEY("mpss_probe_again",again) KEY("dadampss",old)
 return false;
}
static uint32_t d96f_starting, mpss_probe_mode;
typedef int thread_t;
#define THREAD_NULL 0
#define KERN_SUCCESS 0
#define say(...)
#define hakios_soc_device() "dada"
#define hakios_soc_is_sm8750() true
#define hakios_bb_bridge_enabled() (mode96==5)
#define hakios_bb_bridge_start() (bridge++,!fail)
#define kernel_thread_start(a,b,c) (start++,failedThread)
#define thread_deallocate(t)
#define redwood_gps_init() gps++
'''
for name in ['MPSS_RMTFS_MEM_SIZE','MPSS_RMTFS_TOP_GUARD','MPSS_STAGE_SPAN','MPSS_M1_DHMS_MAX_ARENA','MPSS_LOWDMA_STAGE_OFF']:
 pre+=re.search('^#define '+name+' .*$',c,re.M).group()+'\n'
for name in ['d96f_wifi_ceiling_mb','d96f_wifi_waiting','d96f_wifi_release','m1_min_u64','m1_ranges_overlap','mpss_m1_memshare_carve_arena','hakios_nx789j_modem_init']:pre+=fun(name)
pre+=r'''
int main(void){
 unsigned long checks=0;
 for(mode96=0;mode96<=6;mode96++)for(unsigned mb=16;mb<=1024;mb++){
  uint64_t cap=d96f_wifi_ceiling_mb(mb);
  if(mode96<4){assert(cap==mb);continue;}
  for(uint64_t off=0;off<16384;off+=4096){
   uint64_t lo=0xc7c54000ULL+off;
   uint64_t end=lo+((uint64_t)mb<<20);
   if(end>0x100000000ULL)continue;
   uint64_t stage=(lo+MPSS_LOWDMA_STAGE_OFF+PAGE_MASK)&~PAGE_MASK;
   uint64_t rm=(end-MPSS_RMTFS_MEM_SIZE-MPSS_RMTFS_TOP_GUARD)&~PAGE_MASK;
   uint64_t wi=(lo+(4ULL<<20)+PAGE_MASK)&~PAGE_MASK;
   uint64_t top=lo+(cap<<20),ar=0,len=0;
   if(mode96==4){if(cap)assert(top<=rm);continue;}
   bool ok=mpss_m1_memshare_carve_arena(lo,mb,4,stage,rm,&ar,&len);
   assert(ok==(mb>=96));
   if(!ok){assert(!cap);continue;}
   assert(stage+MPSS_STAGE_SPAN<=wi && wi<top && top<=ar && ar+len<=rm && rm+MPSS_RMTFS_MEM_SIZE<=end);
   if(lo==0xc7c55000ULL && mb==128 && mode96==5)printf("V96e replay Wi-Fi %llx..%llx DHMS %llx..%llx RMTFS %llx..%llx\n",wi,top&~PAGE_MASK,ar,ar+len,rm,rm+MPSS_RMTFS_MEM_SIZE);
   checks++;
  }
 }
 mode96=5;
 for(int i=0;i<256;i++){
  start=gps=bridge=0;
  slot=i&1?0:1;efs=!(i&2);fake=!!(i&4);again=!!(i&8);old=!!(i&16);cc=!(i&32);fail=!!(i&64);failedThread=!!(i&128);
  hakios_nx789j_modem_init();
  assert(bridge==((i&63)==0));assert(start==((i&127)==0));assert(d96f_wifi_waiting()==(i==0));
  d96f_wifi_release();assert(!d96f_wifi_waiting());
 }
 mode96=6;
 for(int i=0;i<256;i++){
  start=gps=bridge=0;
  slot=i&1?0:2;efs=!(i&2);fake=!!(i&4);again=!!(i&8);old=!!(i&16);cc=0;fail=!!(i&64);failedThread=!!(i&128);
  hakios_nx789j_modem_init();
  assert(!bridge);assert(start==((i&31)==0));assert(d96f_wifi_waiting()==((i&159)==0));
  d96f_wifi_release();
 }
 puts("PASS 512 start combinations");printf("PASS %lu DMA partitions\n",checks);
}
'''
run('boot',pre)
extra=P('../dada-port96c/test_extra.py').read_text()
exec(extra[extra.index("pre='''"):extra.index("c=P('hakios_dada_cpu.c')")].replace("P('gate96.inc')","P('../dada-port96c/gate96.inc')").replace("test('gate96'","run('gate96'"))
for i in ['efs','qmux']:
 run(i,'#include "../../dada-port96c/test_'+i+'.c"\n')
assert wifi.count('mb = d96f_wifi_ceiling_mb(mb);')==2
assert b.index('rt->published = made ==')>b.index('rt->svc_appender = bb_publish_svc')
assert b.count('props->getCount() == 5U')==1 and b.count('bb_dt_set_str(props,')+b.count('bb_dt_set_u32(props,')==5
assert 'return rt->published;' in b
cc=c[c.index('\nmpss_m1_run('):]
assert cc.index('hakios_bb_efs_check_layout()')<cc.index('hakios_dada_fw_check()')<cc.index('hakios_bb_efs_load()')<cc.index('hakios_bb_efs_verify()')<cc.index('mpss_iomap_open(')
assert 'hakios_bb_efs_verify() != 0' in cc
print('PASS bridge and preflight order')

