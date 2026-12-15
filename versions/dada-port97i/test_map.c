#define main run_previous
#include "test97h.c"
#undef main
static void check_map(uint8_t *p,unsigned n,unsigned expected,unsigned slot){
 struct hakios_bb_qmux_result r=send_req(11,0x6e,p,n,expected==255?HAKIOS_BB_QMI_ERR_MISSING_ARG:0);
 assert(r.uim_prov_fired&&r.uim_prov_session==expected&&r.uim_prov_slot==slot);
}
int main(void){
 for(ch=0;ch<2;ch++){
  hakios_bb_qmux_init(&q);
  assert(hakios_bb_qmux_server_new(&q,11,1,0,111));
  int slot=qmux_client_alloc(&q,ch,11);assert(slot>=0);cid[11]=q.clients[slot].cid;
  for(unsigned i=0;i<256;i++)for(unsigned j=0;j<256;j++){
   uint8_t xy[]={16,1,0,i,17,1,0,j},yx[]={17,1,0,j,16,1,0,i};
   int valid=i>0&&i<=3&&j>0&&j<=3&&i!=j;
   check_map(xy,8,valid?0:255,valid?i:255);
   check_map(yx,8,valid?0:255,valid?i:255);
  }
  uint8_t primary[]={16,1,0,1,16,1,0,1},secondary[]={17,1,0,2};
  check_map(primary,4,0,1);check_map(secondary,4,2,2);
  check_map(primary,8,255,255);check_map(NULL,0,255,255);
  for(int t=0;t<256;t++){
   primary[0]=t;check_map(primary,4,t==16?0:t==17?2:255,(t==16||t==17)?1:255);
  }
  uint8_t broken[]={16,2,0,1,0};
  check_map(broken,5,255,255);
  for(unsigned i=1;i<5;i++)send_req(11,0x6e,broken,i,-2);
 }
 puts("PASS 262144 dual-slot combinations and orderings, secondary-only, duplicate, empty, unknown types and bad lengths on both QMUX channels");
 return 0;
}
