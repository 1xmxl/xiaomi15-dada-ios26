#include "hakios_bb_qmux.c"
#include <stdio.h>
#include <assert.h>
static struct hakios_bb_qmux q;
static unsigned char o[3][4096];
static struct hakios_bb_qmux_result request(unsigned ch, unsigned svc, int available){
 uint8_t frame[]={1,15,0,0,0,0,0,1,0x22,0,4,0,1,1,0,svc};
 struct hakios_bb_qmux_result r=hakios_bb_qmux_from_host(&q,ch,frame,sizeof frame,o[0],o[1],4096,o[2],4096);
 assert(r.action==HAKIOS_BB_ACT_TO_HOST&&r.host_count==1&&r.host_ch[0]==ch);
 assert(o[0][6]==1&&o[0][7]==1&&o[0][8]==0x22&&o[0][12]==2);
 assert(bb_rd16(o[0]+15)==(available?0:1));
 assert(bb_rd16(o[0]+17)==(available?0:HAKIOS_BB_QMI_ERR_BAD_SVC));
 if(available)assert(r.host_len[0]==24&&o[0][22]==svc&&r.cid==o[0][23]&&r.cid);
 return r;
}
int main(void){
 const uint8_t core[]={HAKIOS_BB_SVC_NAS,HAKIOS_BB_SVC_DMS,HAKIOS_BB_SVC_WDS,HAKIOS_BB_SVC_WDA,HAKIOS_BB_SVC_UIM};
 for(unsigned ch=0;ch<2;ch++){
  hakios_bb_qmux_init(&q);
  for(unsigned i=0;i<sizeof core;i++)request(ch,core[i],0);
  for(unsigned i=0;i<sizeof core;i++){
   assert(hakios_bb_qmux_server_new(&q,core[i],1,0,93+i));
   struct hakios_bb_qmux_result r=request(ch,core[i],1);
   assert(qmux_client_find(&q,ch,core[i],r.cid)>=0);
  }
  struct hakios_bb_qmux_result b=request(ch,HAKIOS_BB_SVC_BSP,1);
  uint8_t query[]={1,12,0,0,HAKIOS_BB_SVC_BSP,b.cid,0,1,0,1,0xb0,0,0};
  struct hakios_bb_qmux_result r=hakios_bb_qmux_from_host(&q,ch,query,sizeof query,o[0],o[1],4096,o[2],4096);
  assert(r.action==HAKIOS_BB_ACT_TO_HOST&&r.host_count==1&&r.host_len[0]>=20);
  assert(o[0][4]==HAKIOS_BB_SVC_BSP&&o[0][5]==b.cid&&bb_rd16(o[0]+9)==0xb001&&bb_rd16(o[0]+16)==0);
 }
 puts("PASS QMUX1/2: five core services absent before announcement, assigned after announcement, BSP initial request handled locally");
}
