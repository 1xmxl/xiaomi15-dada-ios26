from pathlib import Path as P
import re,sys,subprocess as sp
s=P('hakios_nx789j_modem.c').read_text()
run=s[s.index('\nmpss_m1_run('):]
items=['dsm_assigned = mpss_dsm_assign_to_mss','held_mask |= mpss_m1_vote_proxy','if (!rails_voted)','if (ok_rails !=','aop_on = hakios_aop_send','smp2p_out_off = mpss_smp2p_setup_out_ex','"pre-auth"','dtb_loaded = mpss_pas_load_stream','mod_loaded = mpss_pas_load_stream','"post-auth"','"timeout" : "ready"','attempt_teardown:','mpss_dsm_unassign','mpss_m1_drop_proxy(&']
pos=[run.index(i) for i in items]
assert pos==sorted(pos)
h=P('../dada-port96c/newinc/sys/hakios_rpmh.h').read_text()
code='''#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <stdbool.h>
#include <assert.h>
#define say(...) ((void)0)
'''
code+='\n'.join(re.findall(r'^#define (?:MPSS_PROXY_\w+|MPSS_L1_(?:BB_)?DEFAULT_DELAY_S\w*|MPSS_IPA_BCM_VOTE_MAX|HAKIOS_RPMPD_LEVEL_\w+|HAKIOS_RPMH_CLIENT_MODEM)\s+.*',s+h,re.M))+'\n'
code+='''
static uint32_t fail, cold;
static bool hakios_rpmh_write(const char *key, uint32_t cmd){return true;}
static uint32_t hakios_rpmh_bcm_kbps(const char *key,uint64_t rate,uint32_t div){return strcmp(key,"CE0")?333:16383;}
static bool hakios_rpmh_arc_request(uint32_t client,const char *key,uint32_t level){
 assert(client==HAKIOS_RPMH_CLIENT_MODEM);
 int cx=!strcmp(key,"cx.lvl");assert(!level||level==(cx?384:320));return !(fail&(cx?1:2));
}
static bool hakios_rpmh_bcm_request(uint32_t client,const char *key,uint32_t x,uint32_t y,bool keep){
 assert(client==HAKIOS_RPMH_CLIENT_MODEM);
 if(!strcmp(key,"ACV")){assert(!keep&&x==y&&x<=1);return !(fail&32);}
 if(!strcmp(key,"CE0")){assert(!keep&&x==y&&(!y||y==16383));return !(fail&16);}
 assert(keep&&x==y&&(!x||x==(cold?4096:333)));return !(fail&(!strcmp(key,"MC0")?4:8));
}
'''
for n in ['mpss_l1_default_delay_s','mpss_proxy_bcm_vote_or_fallback','mpss_proxy_apply_drop_result','mpss_m1_vote_proxy','mpss_m1_drop_proxy_bits']:
 i=s.index('\n'+n+'(');code+=s[s.rindex('\n',0,i-1):s.index('\n}',i)+2]+'\n'
code+='''
int main(void){
 assert(mpss_l1_default_delay_s(5,true)==50&&mpss_l1_default_delay_s(5,false)==45);
 for(cold=0;cold<2;cold++)for(unsigned i=0;i<64;i++)for(unsigned j=0;j<64;j++){
  fail=i;uint32_t mask=mpss_m1_vote_proxy(cold),errors=0;assert(mask==(63&~i));fail=j;
  mpss_m1_drop_proxy_bits(&mask,63,"shutdown",&errors);assert(mask==(63&~i&j));
  fail=0;mpss_m1_drop_proxy_bits(&mask,63,"shutdown",&errors);assert(!mask);
 }
 puts("PASS board order, delay, 8192 RPMh vote/drop combinations and retry cleanup");
}
'''
P('tmp/board.c').write_text(code)
sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','tmp/board.c','-o','tmp/board.exe'],check=True)
out=sp.check_output(['tmp/board.exe'],text=True)
P('board.log').write_text(out);print(out)

