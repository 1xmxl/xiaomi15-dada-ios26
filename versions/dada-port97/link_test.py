from pathlib import Path as P
p=P('test97.py')
s=p.read_text()
pre="""s+=fn(radio,'mpss_m2_dms_encode_set_op_mode')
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
"""
s=s.replace("s+=r'''\nint main(void)",pre+"s+=r'''\nint main(void)")
s=s.replace(' uint8_t pkt[64];', ''' struct mpss_m1_ctx m={.probe_mode=6,.m2_enabled=true,.efs_ready=true};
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
 uint8_t pkt[64];''')
p.write_text(s)
