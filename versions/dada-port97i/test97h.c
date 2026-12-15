#include "hakios_bb_qmux.c"
#include <assert.h>
#include <stdio.h>
static struct hakios_bb_qmux q;
static uint8_t o[3][4096],cid[256];
static unsigned ch;
static struct hakios_bb_qmux_result send_req(uint8_t service,uint16_t message,const uint8_t *data,unsigned len,int expect){
 uint8_t buf[128]={1,12+len,0,0,service,cid[service],0,7,0,message,message>>8,len,0};
 assert(len<=100);
 if(len)memcpy(buf+13,data,len);
 struct hakios_bb_qmux_result r=hakios_bb_qmux_from_host(&q,ch,buf,len+13,o[0],o[1],4096,o[2],4096);
 if(expect==-2)assert(r.action==HAKIOS_BB_ACT_DROP);
 else if(expect==-1){assert(r.action==HAKIOS_BB_ACT_TO_MODEM); assert(bb_rd16(o[2]+3)==message);}
 else {
  assert(r.action==HAKIOS_BB_ACT_TO_HOST&&r.host_count==1&&r.host_ch[0]==ch);
  assert(o[0][4]==service&&o[0][5]==cid[service]&&bb_rd16(o[0]+7)==7&&bb_rd16(o[0]+9)==message);
  assert(bb_rd16(o[0]+16)==!!expect&&bb_rd16(o[0]+18)==expect);
 }
 return r;
}
int main(void){
 for(ch=0;ch<2;ch++){
  hakios_bb_qmux_init(&q);
  uint8_t services[]={1,2,3,11,34,42};
  for(unsigned i=0;i<sizeof services;i++){
   uint8_t svc=services[i];
   assert(hakios_bb_qmux_server_new(&q,svc,1,0,100+svc));
   int slot=qmux_client_alloc(&q,ch,svc);assert(slot>=0);
   cid[svc]=q.clients[slot].cid;
  }
  int deny=HAKIOS_BB_QMI_ERR_NOT_SUPPORTED;
  uint8_t x[]={1,1,0,1};
  send_req(11,0x38,x,4,deny);send_req(11,0x46,x,4,deny);
  send_req(42,0x4e,x,4,deny);send_req(1,0xc8,x,4,0);send_req(1,0xcd,x,4,deny);
  send_req(11,0x2f,NULL,0,-1);
  for(int id=0x40;id<=0x60;id++)
   send_req(34,id,x,4,(id==0x4b||id==0x4d||id==0x4e||id==0x55||id==0x58)?0:deny);
  uint8_t ext[]={0xa5,1,0,2,0xa4,0,0,0xa6,2,0,1,2};
  send_req(3,0x33,ext,sizeof ext,0);
  for(unsigned i=0xa0;i<=255;i++){
   uint8_t p[]={i,1,0,8,0x31,1,0,2,i,2,0,4,9};
   send_req(3,0x33,p,4,0);
   struct hakios_bb_qmux_result r=send_req(3,0x33,p,sizeof p,-1);
   assert(r.modem_len==11&&bb_rd16(o[2]+5)==4&&!memcmp(o[2]+7,p+4,4));
   /* Consume the response to avoid filling the shared NAS transaction table. */
   uint8_t rsp[]={2,o[2][1],o[2][2],0x33,0,7,0,2,4,0,0,0,0,0};
   struct hakios_bb_qmux_result ret=hakios_bb_qmux_from_modem(&q,r.local_port,0,rsp,sizeof rsp,o[0],o[1],4096);
   assert(ret.action==HAKIOS_BB_ACT_TO_HOST&&ret.host_ch[0]==ch);
   send_req(3,0x33,p,3,-2);
  }
  send_req(3,0x33,x,4,-1);
  for(unsigned i=0;i<=4;i++){
   x[3]=i;
   struct hakios_bb_qmux_result r=send_req(2,0x2e,x,4,-1);
   assert(r.evt_ms_a==i&&o[2][10]==i);
  }
 }
 puts("PASS both channels: preserve subscription, local attach, 33 COEX cases, 96 pure/mixed/malformed NAS extension cases each, response routing, DMS passthrough");
}
