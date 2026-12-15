#define main regression_efs
#include "../dada-port96c/test_efs.c"
#undef main
int main(void){
 const char *names[]={"modem_a","modem_b","modemfirmware_a","modemfirmware_b","modemst1","modemst2","fsg","fsc"};
 unsigned count=0;
 for(int i=0;i<8;i++)for(int transport=0;transport<4;transport++){
  struct hakios_efs_gate_target t={0};
  t.name=names[i]; t.lun=transport&1?255:i<4?4:5;t.unit=transport&2?65535:i<4?4:5;
  t.count=1;
  assert(hakios_bb_efs_gate_eval(&t,HAKIOS_UFS_OP_READ)==HAKIOS_EFS_ALLOW);
  for(int op=1;op<=5;op++){assert(hakios_bb_efs_gate_eval(&t,op)!=HAKIOS_EFS_ALLOW);count++;}
 }
 printf("PASS %u denied firmware and EFS write-class requests, 32 read cases\n",count);
 return 0;
}
