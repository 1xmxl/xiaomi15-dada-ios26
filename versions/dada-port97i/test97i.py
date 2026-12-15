from pathlib import Path as P
import subprocess as sp
radio=P('hakios_nx789j_modem.c').read_text()
def fn(name):
 a=radio.index('\n'+name+'(');return radio[radio.rindex('\nstatic ',0,a):radio.index('\n}',a)+2]+'\n'
def part(a,b):return radio[radio.index(a):radio.index(b,radio.index(a))]+'\n'
s=r'''#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define __unused __attribute__((unused))
#define QMI_FLAG_RESP 2
#define QMI_FLAG_IND 4
#define QMI_UIM_GET_CARD_STATUS 47
#define QMI_FLAG_REQ 0
#define QRTR_LOCAL_PORT_UIM 0x4002
'''
s+=part('#define QMI_UIM_EVENT_REG ','struct mpss_m2_nas_state {')+fn('m1_tlv_find')+fn('m1_tlv_put')
s+=part('static bool\nm2_validate_tlv_stream(', 'static bool\nmpss_m2_uim_encode_event_reg(')+fn('mpss_m2_uim_encode_change_prov')
s+=r'''
struct mpss_qmi_sess {int dms_op_mode; unsigned dms_node,dms_port,uim_node,uim_port; bool dms_found,uim_found;};
struct mpss_m1_ctx {
 struct {bool dms_lpm_sent;struct mpss_m2_uim_state uim;} m2;
 struct mpss_qmi_sess qmi;
 unsigned probe_mode;
 bool m2_enabled,bb_bridge_active,dpm_opened,dms_hw_restricted,efs_ready,m2_prov_attempted_ever;
 struct {bool published;} bb_ready_gate;
 struct {bool open,broken;} gl;
 '''+part('struct {\n\t\tuint32_t enabled, pending, queried, invalid','struct mpss_gl_ctx       gl;')+r'''
};
static int sent,reads,refresh,fail;
static uint64_t tick;
static volatile uint32_t mpss_bb_uim_prov_req,mpss_m1_stop_req;
static bool ipa,efs;
#define hakios_bb_efs_ready() efs
#define mpss_m4_ipa_is_data_ready(ctx) ipa
#define now_ms() tick
#define say(...) do {if(0)printf(__VA_ARGS__);}while(0)
#define mpss_m2_prov_decision_name(x) "mock"
#define mpss_m2_pin_name(x) "mock"
#define mpss_m1_wake() ((void)0)
#define qmi_handle_uim_resp(...) ((void)0)
#define qmi_send_empty_req(...) (++refresh)
#define m1_send_qmi(a,b,c,d,e,f,g,h,i,j) record(c,d,e,g,h,i,j)
static int record(int port,int node,int dst,int txn,int id,uint8_t *pkt,unsigned len){
 assert(port==0x4002&&!node&&dst==200);
 if(id==47){assert(len==7&&txn==0x2111+reads);reads++;return fail;}
 assert(id==56&&txn==0x2100&&len==18);
 const uint8_t ref[]={1,2,0,0,1,16,3,0,1,1,42};assert(!memcmp(pkt+7,ref,11));sent++;return fail;
}
'''
for f in ['m1_bb_uim_prov_cb','d97i_cancel','d97i_online','d97i_step','d97i_status','mpss_m2_uim_maybe_provision','mpss_m2_uim_handle_rx']:s+=fn(f)
s+=r'''
static struct mpss_m1_ctx st;
static uint8_t data[100],base[]={2,4,0,0,0,0,0,0x10,30,0,255,255,255,255,255,255,255,255,1,1,3,0,0,0,1,2,1,0,0,0,0,1,42,0,3,0,0,0,0,0};
static void init(void){
 memset(&st,0,sizeof st);memcpy(data,base,40);
 st.probe_mode=5;st.bb_bridge_active=st.dpm_opened=st.efs_ready=st.bb_ready_gate.published=true;
 st.gl.open=st.qmi.uim_found=st.qmi.dms_found=st.m2.uim.prov_enabled=true;
 st.qmi.dms_port=100;st.qmi.uim_port=200;st.d97i.enabled=1;st.d97i.deadline=55000;
 tick=100;ipa=efs=true;reads=sent=refresh=fail=mpss_m1_stop_req=mpss_bb_uim_prov_req=0;
}
static void step(void){d97i_step(&st,tick,__atomic_exchange_n(&mpss_bb_uim_prov_req,0,__ATOMIC_ACQ_REL));}
static void ask(void){m1_bb_uim_prov_cb(NULL,1,0);step();}
static void reply(unsigned n){mpss_m2_uim_handle_rx(&st,0,200,2,0x2111,47,data,n);}
int main(void){
 for(unsigned slot=0;slot<256;slot++)for(unsigned sess=0;sess<256;sess++){
  init();m1_bb_uim_prov_cb(NULL,slot,sess);step();reply(40);
  assert(sent==(slot==1&&sess==0));
 }
 init();st.qmi.dms_op_mode=5;ask();assert(!reads);st.qmi.dms_op_mode=0;tick=2600;step();assert(reads==1);
 mpss_m2_uim_handle_rx(&st,0,201,2,0x2111,47,data,40);
 mpss_m2_uim_handle_rx(&st,0,200,2,0x2112,47,data,40);
 assert(!sent);reply(40);assert(sent==1&&st.m2_prov_attempted_ever);
 for(int j=0;j<10;j++){ask();reply(40);}
 assert(sent==1&&reads==1);
 uint8_t ok[]={2,4,0,0,0,0,0};
 for(unsigned n=0;n<7;n++)mpss_m2_uim_handle_rx(&st,0,200,2,0x2100,56,ok,n);
 assert(!refresh);
 for(int j=0;j<2;j++)mpss_m2_uim_handle_rx(&st,0,200,2,0x2100,56,ok,7);
 assert(refresh==1&&st.m2.uim.prov_resp_rx);d97i_status(&st,4);
 for(int i=0;i<26;i++){
  init();ask();assert(reads==1);
  switch(i){
  case 0:st.d97i.enabled=0;break;case 1:st.probe_mode=6;break;case 2:st.m2_enabled=true;break;
  case 3:st.bb_bridge_active=false;st.m2.uim.prov_enabled=false;break;case 4:st.bb_ready_gate.published=false;break;
  case 5:st.gl.broken=true;break;case 6:st.gl.open=false;break;case 7:tick+=2001;break;
  case 8:mpss_m1_stop_req=1;break;case 9:st.qmi.dms_port++;break;case 10:st.qmi.dms_op_mode=4;break;
  case 11:st.dms_hw_restricted=true;break;case 12:st.dpm_opened=false;break;case 13:efs=false;break;
  case 14:ipa=false;break;case 15:d97i_cancel(&st);break;case 16:data[10]=data[11]=0;break;
  case 17:data[34]=1;break;case 18:data[26]=7;break;case 19:data[5]=1;break;
  case 20:m1_bb_uim_prov_cb(NULL,2,0);break;case 21:m1_bb_uim_prov_cb(NULL,255,255);step();break;
  case 22:st.m2.uim.prov_enabled=false;break;case 23:st.m2.dms_lpm_sent=true;break;
  case 24:st.qmi.uim_port++;break;case 25:tick=55000;break;}
  reply(40);assert(!sent);
 }
 for(unsigned i=0;i<40;i++){init();ask();reply(i);assert(!sent);}
 init();for(int i=0;i<10;i++){ask();tick+=2200;}assert(reads==3&&!sent);
 init();ask();fail=1;reply(40);ask();assert(sent==1&&reads==1);
 init();st.bb_bridge_active=false;st.m2_enabled=true;st.probe_mode=6;
 mpss_m2_uim_handle_rx(&st,0,200,2,11,47,data,40);assert(sent==1);
 init();for(int i=0;i<50000;i++){unsigned n=rand()%sizeof(data);for(unsigned j=0;j<n;j++)data[j]=rand();
 mpss_m2_uim_parse_card_status(data,n,i%2,&st.m2.uim.card);}
 puts("PASS 65536 slot/session pairs, fresh status, online delay, duplicate map, 26 blocks, truncations, expiry, no retry, matched ack and refresh, standalone control, 50000 parser cases");
}
'''
P('prim.c').write_text(s)
for cc in ['clang-21','gcc']:
 flags=['-fsanitize=address,undefined','-no-pie','-fno-sanitize-recover=all'] if cc=='gcc' else []
 sp.run([cc,'-O2','-Wall','-Werror',*flags,'prim.c','-o','prim'],check=True)
 sp.run(['./prim'],check=True)

