#include "hakios_bb_qmux.c"
#include <assert.h>
#include <stdio.h>
static struct hakios_bb_qmux q;
static unsigned char o[3][4096];
int main(void) {
 hakios_bb_qmux_init(&q);
 for(int n=0;n<5000;n++){
  unsigned service=n%2?HAKIOS_BB_SVC_DMS:HAKIOS_BB_SVC_NAS;
  assert(hakios_bb_qmux_server_new(&q,service,1,0,93));
  int i=qmux_client_alloc(&q,0,service);assert(i>=0);
  unsigned char msg[]={1,12,0,0,service,q.clients[i].cid,0,9,0,0x20,0,0,0};
  struct hakios_bb_qmux_result r=hakios_bb_qmux_from_host(&q,0,msg,sizeof(msg),o[0],o[1],4096,o[2],4096);
  assert(r.action==HAKIOS_BB_ACT_TO_MODEM && r.owner_slot==(unsigned)i && r.node==0 && r.port==93);
  assert(hakios_bb_qmux_current96(&q,i,r.owner_generation,0,93));
  assert(!hakios_bb_qmux_current96(&q,i,r.owner_generation,5,93));
  assert(!hakios_bb_qmux_current96(&q,i,r.owner_generation,0,94));
  assert(!hakios_bb_qmux_current96(&q,192,r.owner_generation,0,93));
  uint8_t res[]={2,o[2][1],o[2][2],0x20,0,7,0,2,4,0,0,0,0,0};
  struct hakios_bb_qmux_result z=hakios_bb_qmux_from_modem(&q,r.local_port,0,res,sizeof(res),o[0],o[1],4096);
  assert(z.action==HAKIOS_BB_ACT_TO_HOST && o[0][5]==msg[5] && o[0][7]==9);
  qmux_client_free(&q,i);assert(!hakios_bb_qmux_current96(&q,i,r.owner_generation,0,93));
  q.clients[i].release_pending=0;
  assert(qmux_client_alloc(&q,0,service)==i);
  assert(!hakios_bb_qmux_current96(&q,i,r.owner_generation,0,93));
  uint64_t g=q.generation[i];
  assert(hakios_bb_qmux_current96(&q,i,g,0,93));
  hakios_bb_qmux_server_del(&q,service,0,93,NULL,NULL,NULL,0);
  assert(!hakios_bb_qmux_current96(&q,i,g,0,93));
  uint8_t sb[HAKIOS_BB_QMUX_CHANNELS][32];uint32_t sl[HAKIOS_BB_QMUX_CHANNELS];
  hakios_bb_qmux_ssr_reset(&q,sb,sl);
 }
 puts("PASS QMUX 5000 DMS/NAS forward, return, reuse, missing server, SSR");
}
