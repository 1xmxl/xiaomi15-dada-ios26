from pathlib import Path as P
p=P('test97.py')
s=p.read_text()
s=s.replace("s+=part('#define QMI_UIM_SESS",'''import re
s+=fn(P('redwood_adsp.c').read_text(),'d97_mca_temperature')+fn(cpu,'dada_batt_temp_select_w30')
s+='\\\\n'.join(re.findall(r'^#define (?:DADA_BATT_THERM_CONFIRM_W30|DADA_BOOT_THERM_WINDOW_S_W25) .*$',cpu,re.M))+'\\\\n'
i=cpu.index('struct dada_batt_therm_state_w30 {')
s+=cpu[i:cpu.index('};',i)+2]+'\\\\n'+fn(cpu,'dada_batt_therm_next_level_w30')
s+=part('#define QMI_UIM_SESS''')
s=s.replace(' struct d97_idle st={0};',''' int32_t prev=-2730;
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
 struct d97_idle st={0};''')
p.write_text(s)
p=P('test.py');s=p.read_text().replace('hakios_bb_bridge_enabled() true','hakios_bb_bridge_enabled() (mode96==5)').replace(' puts("PASS 256 start combinations");',''' mode96=6;
 for(int i=0;i<256;i++){
  start=gps=bridge=0;
  slot=i&1?0:2;efs=!(i&2);fake=!!(i&4);again=!!(i&8);old=!!(i&16);cc=0;fail=!!(i&64);failedThread=!!(i&128);
  hakios_nx789j_modem_init();
  assert(!bridge);assert(start==((i&31)==0));assert(d96f_wifi_waiting()==((i&159)==0));
  d96f_wifi_release();
 }
 puts("PASS 512 start combinations");''')
p.write_text(s)
