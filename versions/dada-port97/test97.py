from pathlib import Path as P
import subprocess as sp
cpu=P('hakios_dada_cpu.c').read_text()
touch=P('hakios_dada_touch.c').read_text()
radio=P('hakios_nx789j_modem.c').read_text()
def fn(c,name):
 a=c.index('\n'+name+'(');return c[c.rindex('\nstatic ',0,a):c.index('\n}',a)+2]+'\n'
def part(a,b):return radio[radio.index(a):radio.index(b,radio.index(a))]+'\n'
s='''#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
'''
a=P('daily97.inc').read_text()
assert a in cpu
s+=a+fn(touch,'d97_touch_wait')
for n in ['dada_touch_boost_stage_v28','dada_cpu_effective_boost_khz','dada_cpu_touch_boost_khz_v28','dada_gpu_touch_boost_idx_v28','dada_gpu_max_mhz_resolve_w22']:s+=fn(cpu,n)
import re
s+=fn(P('redwood_adsp.c').read_text(),'d97_mca_temperature')+fn(cpu,'dada_batt_temp_select_w30')
s+='\n'.join(re.findall(r'^#define (?:DADA_BATT_THERM_CONFIRM_W30|DADA_BOOT_THERM_WINDOW_S_W25) .*$',cpu,re.M))+'\n'
i=cpu.index('struct dada_batt_therm_state_w30 {')
s+=cpu[i:cpu.index('};',i)+2]+'\n'+fn(cpu,'dada_batt_therm_next_level_w30')
s+=part('#define QMI_UIM_SESS_TYPE_GW_PRI','struct mpss_m2_nas_state {')
s+=fn(radio,'mpss_m2_dms_online_eval')+fn(radio,'m1_tlv_find')+fn(radio,'m1_tlv_put')
s+=part('static bool\nm2_validate_tlv_stream(', 'static bool\nmpss_m2_uim_encode_event_reg(')+fn(radio,'mpss_m2_uim_encode_change_prov')
s+='#define QMI_FLAG_RESP 2\n#define QMI_DMS_GET_OP_MODE 45\n#define QMI_UIM_GET_CARD_STATUS 47\n'
s+=part('struct d96i_probe {','static void\nd96i_reply(')
s+=fn(radio,'mpss_m2_dms_encode_set_op_mode')
s+=r'''
struct mpss_qmi_sess {int dms_op_mode; unsigned dms_node,dms_port,uim_node,uim_port; bool dms_found,uim_found;};
struct mpss_m2_state {
 bool dms_lpm_sent,dms_online_attempted,dms_online_enabled;
 enum mpss_m2_dms_online_decision dms_online_dec;
 int dms_online_rc;
 struct mpss_m2_uim_state uim;
};
struct mpss_m1_ctx {
 struct mpss_m2_state m2;
 struct mpss_qmi_sess qmi;
 unsigned probe_mode;
 bool m2_enabled,bb_bridge_active,dpm_opened,dms_hw_restricted,efs_ready,m2_dms_online_attempted_ever,m2_dms_online_sent_this_boot,m2_prov_attempted_ever;
};
static int sent;
#define hakios_bb_efs_ready() true
#define say(...) do {if(0)printf(__VA_ARGS__);}while(0)
#define mpss_m2_prov_decision_name(x) "mock"
#define mpss_m2_dms_online_dec_name(x) "mock"
#define m1_send_qmi(a,b,c,d,e,f,g,h,i,j) (++sent,0)
'''
s+=fn(radio,'mpss_m2_dms_maybe_online')+fn(radio,'mpss_m2_uim_maybe_provision')
s+=r'''
int main(void){
 int32_t prev=-2730;
 for(unsigned v=40;v<=41;v++){
  prev=d97_mca_temperature(prev,true,v);
  assert(dada_batt_temp_select_w30(prev,35)==10*(int)v);
 }
 assert(d97_mca_temperature(prev,false,0)==410&&d97_mca_temperature(prev,true,UINT32_MAX)==410);
 struct dada_batt_therm_state_w30 bt={0};
 assert(!dada_batt_therm_next_level_w30(&bt,true,2,0,410,80,0));
 assert(!dada_batt_therm_next_level_w30(&bt,true,2,0,430,80,0));
 assert(dada_batt_therm_next_level_w30(&bt,true,2,0,430,80,0)==1);
 assert(dada_batt_therm_next_level_w30(&bt,true,2,0,460,80,1)==3);
 puts("PASS Xiaomi MCA raw 40/41, partial failure, thermal L1 and L3");
 struct d97_idle st={0};
 unsigned old=0,tail=0;
 for(unsigned t=0;t<1500;t+=20){
  uint64_t age=(uint64_t)t*1000000;
  unsigned orig=dada_touch_boost_stage_v28(1,2,age,1500);
  unsigned next=d97_stage(&st,orig,age,false,20,10,30,0,0);
  assert(next==(t<160?1:t<300?2:0));
  if(orig)old+=20;
  if(next)tail+=20;
 }
 assert(old==1000&&tail==300);
 printf("quiet tap, forced floor policy ms: %u -> %u\n",old,tail);
 for(int k=0;k<9;k++){
  for(unsigned t=0;t<12000;t+=20){
   uint64_t age=(uint64_t)(t%(k==8?100:1300))*1000000;
   unsigned orig=dada_touch_boost_stage_v28(1,2,age,1500);
   unsigned next=d97_stage(&st,orig,age,k==0,k==1?9:k==2?61:20,k==3?200:0,k==4?400:0,k==5?40:0,k==6?100:0);
   if(k!=7)assert(orig==next);
   if(k!=7)for(int d=0;d<=1;d++)assert(dada_cpu_touch_boost_khz_v28(1,2,2227200,d,next)==dada_cpu_touch_boost_khz_v28(1,2,2227200,d,orig));
   if(k!=7)assert(dada_gpu_touch_boost_idx_v28(1,2,10,next)==dada_gpu_touch_boost_idx_v28(1,2,10,orig));
  }
 }
 assert(dada_gpu_max_mhz_resolve_w22(false,660,true)==1100);
 unsigned loops=0,heat=0,battery=0;
 for(unsigned t=0;t<500;){
  bool pair=d97_pair(t,500,550,400,350);
  if(t%5==0){assert(!pair);heat++;}
  if(t%25==0)battery++;
  t+=pair?2:1;loops++;
 }
 assert(loops==300&&heat==100&&battery==20);
 assert(!d97_pair(1,500,700,400,350)&&!d97_pair(1,500,500,0,350)&&!d97_pair(1,500,500,500,390));
 printf("ideal 10s idle iterations 500 -> %u, thermal %u, battery %u\n",loops,heat,battery);
 unsigned idle=0;
 for(unsigned i=0;i<79;i++)assert(d97_touch_wait(&idle,2000,false,false)==2000);
 assert(d97_touch_wait(&idle,2000,false,false)==4000);
 assert(d97_touch_wait(&idle,2000,false,true)==8000);
 assert(d97_touch_wait(&idle,2000,true,true)==2000&&!idle);
 assert(d97_touch_wait(&idle,1000,false,true)==1000);
 for(int m=0;m<8;m++)for(int mask=0;mask<16;mask++)for(int op=-1;op<10;op++){
  int r=mpss_m2_dms_online_eval(m,mask&1,mask&2,mask&4,mask&8,op);
  assert((r==M2_DMS_ON_ALLOW)==(m==6&&mask==6&&(op==1||op==5)));
 }
 struct mpss_m2_uim_state u={.prov_enabled=true};
 uint8_t buf[100]={2,4,0,0,0,0,0,0x10,30,0,255,255,255,255,255,255,255,255,1,1,3,0,0,0,1,2,1,0,0,0,0,1,42,0,3,0,0,0,0,0};
 for(unsigned n=0;n<40;n++)assert(!mpss_m2_uim_parse_card_status(buf,n,false,&u.card));
 assert(mpss_m2_uim_parse_card_status(buf,40,false,&u.card));
 assert(mpss_m2_uim_eval_prov(&u)==M2_PROV_ALLOW);
 struct mpss_m1_ctx m={.probe_mode=6,.m2_enabled=true,.efs_ready=true};
 m.qmi.dms_found=m.qmi.uim_found=true;m.qmi.dms_op_mode=5;m.m2.uim=u;m.m2.dms_online_enabled=true;
 mpss_m2_dms_maybe_online(&m);assert(!sent);
 m.dpm_opened=true;m.dms_hw_restricted=true;
 mpss_m2_dms_maybe_online(&m);assert(!sent);
 m.dms_hw_restricted=false;
 mpss_m2_dms_maybe_online(&m);mpss_m2_dms_maybe_online(&m);
 mpss_m2_uim_maybe_provision(&m);assert(sent==1);
 m.qmi.dms_op_mode=0;m.m2.uim.card.pin_stop_flag=true;
 mpss_m2_uim_maybe_provision(&m);assert(sent==1);
 m.m2.uim.card.pin_stop_flag=false;
 mpss_m2_uim_maybe_provision(&m);mpss_m2_uim_maybe_provision(&m);assert(sent==2&&m.m2_prov_attempted_ever);
 puts("PASS mock persistent LPM -> online -> slot 1, DPM wait, restricted and PIN stops, no retry");
 uint8_t pkt[64];uint32_t size;
 assert(mpss_m2_uim_encode_change_prov(1,u.card.slot0_first_usim.aid,1,pkt,64,&size)&&size==18&&pkt[17]==42);
 for(unsigned i=0;i<256;i++){
  u.card.slot0_first_usim.effective_pin=i;
  assert((mpss_m2_uim_eval_prov(&u)==M2_PROV_ALLOW)==(i==0||i==2||i==3));
 }
 u.card.slot0_first_usim.effective_pin=3;
 u.prov_attempted=true;assert(mpss_m2_uim_eval_prov(&u)!=0);u.prov_attempted=false;
 u.card.idx_gw_pri=0;assert(mpss_m2_uim_eval_prov(&u)!=0);u.card.idx_gw_pri=65535;
 u.card.pin_stop_flag=true;assert(mpss_m2_uim_eval_prov(&u)!=0);
 buf[40]=0x10;assert(!mpss_m2_uim_parse_card_status(buf,43,false,&u.card));
 struct d96i_probe p={.round=1,.pending=7,.peer={100,200,300}};
 for(unsigned i=0;i<3;i++){
  assert(!d96i_match(&p,i,0,p.peer[i]+1,2,1,d96i_get[i]));
  assert(!d96i_match(&p,i,0,p.peer[i],2,2,d96i_get[i]));
  assert(d96i_match(&p,i,0,p.peer[i],2,1,d96i_get[i]));
  assert(!d96i_match(&p,i,0,p.peer[i],2,1,d96i_get[i]));
 }
 for(int i=0;i<50000;i++){
  unsigned n=rand()%sizeof(buf);
  for(unsigned t=0;t<n;t++)buf[t]=rand();
  struct m2_uim_layout l;
  m2_uim_parse_layout(buf,n,i%2,&l);
  mpss_m2_uim_parse_card_status(buf,n,i%2,&u.card);
 }
 puts("PASS interaction, busy, wake, touch, DMS, UIM, 50000 synthetic records, QRTR");
}
'''
P('test97.c').write_text(s)
for cc in ['clang-21','gcc']:
 flags=['-fsanitize=address,undefined','-no-pie','-fno-sanitize-recover=all'] if cc=='gcc' else []
 sp.run([cc,'-O2','-Wall','-Werror',*flags,'test97.c','-o','test97'],check=True)
 sp.run(['./test97'],check=True)


