from pathlib import Path as P
import subprocess as sp,sys
s=P("hakios_nx789j_modem.c").read_text()
for f in ['probe.inc','poll.inc']:assert P(f).read_text() in s
assert 'mpss_m1_vote_proxy(attempt == 0U);' in s
t=P('../dada-port85/test_mpss_m2_host.py').read_text()
pre=r'''#define HAKIOS_MODEM_M1_HOST_TEST 1
#define HAKIOS_MODEM_M2_HOST_TEST 1
#include <assert.h>
#include "../hakios_nx789j_modem.c"
#define say(...) printf(__VA_ARGS__)
#include "../probe.inc"
struct mpss_qmi_sess {bool dms_found,uim_found;uint32_t dms_node,dms_port,uim_node,uim_port;};
struct mpss_m1_ctx {
 struct d96i_probe d96i;
 struct mpss_qmi_sess qmi;
 struct {struct mpss_m2_nas_state nas;} m2;
 bool ipa_hw_started,dpm_opened;
 struct mpss_bb_ready_gate bb_ready_gate;
};
static void put_u16_le(uint8_t *p,uint16_t x){p[0]=(uint8_t)x;p[1]=x>>8;} static int calls;
static int m1_cb_qmi_tx(void *arg,uint32_t local,uint32_t node,uint32_t port,const uint8_t *p,uint32_t len){
 struct mpss_m1_ctx *ctx=arg;unsigned i=local-D96I_BASE;
 assert(i<3&&port==i+11&&!node&&len==7&&p[0]==0&&p[1]==ctx->d96i.round&&!p[2]);
 assert(p[3]==d96i_get[i]&&!p[4]&&!p[5]&&!p[6]);
 calls++;return 0;
}
static bool mpss_m4_ipa_is_data_ready(struct mpss_m1_ctx *ctx){return false;}
#include "../poll.inc"
'''
pre+=t[t.index('struct test_app_spec {'):t.index('test_uim_card_status_formats(void)')].rsplit('static void',1)[0]
pre+=r'''
int main(void){
 struct mpss_m1_ctx ctx={0};struct d96i_probe *d=&ctx.d96i;
 ctx.qmi.dms_found=ctx.qmi.uim_found=ctx.m2.nas.found=true;
 ctx.qmi.dms_port=11;ctx.qmi.uim_port=12;ctx.m2.nas.port=13;
 for(unsigned ms=0;ms<=60000;ms++){
  d96i_poll(&ctx,ms);
  assert(calls==3*((ms>=5000)+(ms>=20000)+(ms>=50000)));
 }
 for(unsigned i=0;i<3;i++){
  uint16_t msg=d96i_get[i];
  assert(!d96i_match(d,i,1,11+i,2,3,msg));
  assert(!d96i_match(d,i,0,12+i,2,3,msg));
  assert(!d96i_match(d,i,0,11+i,2,2,msg));
  assert(!d96i_match(d,i,0,11+i,4,3,msg));
  assert(!d96i_match(d,i,0,11+i,2,3,msg+1));
  assert(d96i_match(d,i,0,11+i,2,3,msg));
  assert(!d96i_match(d,i,0,11+i,2,3,msg));
 }
 assert(!d->pending);
 uint8_t dm[]={2,4,0,0,0,0,0,1,1,0,1};
 uint8_t nas[]={2,4,0,0,0,0,0,1,6,0,1,1,1,2,1,QMI_NAS_RAT_LTE};
 d96i_reply(d,0,dm,sizeof(dm));d96i_reply(d,2,nas,sizeof(nas));
 for(int i=0;i<3;i++)d96i_reply(d,i,dm,3);
'''
pre+=t[t.index('struct test_card_spec cards[2];'):t.index('struct mpss_m2_uim_card_status st;')]
pre+=r'''
 d96i_reply(d,1,tlvs,pos);
 ctx.qmi.dms_found=false;ctx.qmi.uim_node=5;ctx.m2.nas.port=0;
 memset(d,0,sizeof(*d));d96i_poll(&ctx,5000);assert(!d->pending&&calls==9);
 puts("PASS status host queries, timing, port isolation and parsing");
}
'''
P('tmp/status.c').write_text(pre)
sp.run([sys.executable,'-m','ziglang','cc','-O2','-UNDEBUG','-I../dada-port96c/newinc','-I../dada-port96c/newinc/sys','tmp/status.c','-o','tmp/status.exe'],check=True)
out=sp.check_output(['tmp/status.exe'],text=True)
print(out)
for word in ['reg=1 cs=1 ps=1','slots=2 card0=1','op=1','PASS status']:assert word in out
assert out.count('D96i invalid')==3
P('probe.log').write_text(out)

