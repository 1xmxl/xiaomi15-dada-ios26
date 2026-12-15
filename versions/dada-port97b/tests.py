from pathlib import Path as P
import subprocess as sp, re
def fun(c,n):
 i=c.index('\n'+n+'(')
 return c[c.rindex('\n',0,i-1):c.index('\n}',i)+2]+'\n'
m=P('hakios_nx789j_modem.c').read_text()
a=P('redwood_adsp.c').read_text()
t=P('hakios_dada_touch.c').read_text()
o=P('orig/hakios_dada_touch.c').read_text()
c='''#include <stdint.h>
#include <stdlib.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <assert.h>
#define HAKIOS_RPMH_CLIENTS 6
#define RPMH_REQUESTS 1
#define lck_mtx_lock(x) ((void)0)
#define lck_mtx_unlock(x) ((void)0)
#define cmd_db_lookup_entry(a,b,c,d) (1u)
#define rpmh_request_of(addr) ((void)(addr),&rpmh_requests[0])
static uint32_t cmd_out;
static bool hw_ok=true;
#define hakios_rpmh_send_raw(name,addr,cmd,d,e) (cmd_out=(cmd),hw_ok)
'''
c+=a[a.index('#define BCM_VOTE_MASK'):a.index('/* Ensure cmd_db is mapped')]+fun(a,'hakios_rpmh_bcm_request')
c+=r'''
static void checkbus(unsigned i,unsigned x,unsigned y,bool flags,bool valid){
 hw_ok=valid;
 struct rpmh_request prev=rpmh_requests[0];
 assert(hakios_rpmh_bcm_request(i,flags?"ACV":"SH0",x,y,false)==valid);
 if(!valid){assert(!memcmp(&prev,rpmh_requests,sizeof(prev)));return;}
 unsigned sx=0,sy=0;
 for(int j=0;j<6;j++){
  unsigned a=rpmh_requests[0].x[j],b=rpmh_requests[0].y[j];
  if(flags){sx|=a;sy|=b;}else{sx+=a;if(b>sy)sy=b;}
 }
 if(sx>16383)sx=16383;
 assert(cmd_out==(BCM_CMD_COMMIT|((sx||sy)?BCM_CMD_VALID:0)|(sx<<14)|sy));
}
#define PIN_CLK 1
#define PIN_MISO 2
#define PIN_MOSI 3
static unsigned nreads,nwait,nrise,nfall,nwrites,lev,phase;
static unsigned char trace[32768];
static void gpio_set(unsigned pin, bool v){
 if(pin==PIN_CLK){
  if(v){assert(!phase);trace[nrise++]=lev;phase=1;}
  else {assert(phase);phase=0;nfall++;}
 }else{assert(!phase);lev=v;nwrites++;}
}
static bool gpio_get(unsigned pin){assert((nreads%3==1)==(pin==PIN_CLK));nreads++;return nreads%7<4;}
static void bitbang_wait(void){nwait++;}
'''
c+=fun(t,'bitbang_bytes')+fun(o,'bitbang_bytes').replace('bitbang_bytes','original')
c+=r'''
static void touch(){
 unsigned char tx[4096],rx[4096],old[4096],wire[32768];
 for(int j=0;j<4096;j++)tx[j]=(j*151+1)&255;
 unsigned sizes[]={0,1,2,4,10,64,1708,2048,4096};
 for(int n=0;n<9;n++)for(int t=0;t<2;t++)for(int r=0;r<2;r++)for(int l=0;l<2;l++){
  unsigned len=sizes[n];
  for(int test=0;test<2;test++){
   nreads=nwait=nrise=nfall=nwrites=phase=0;lev=l;
   (test?bitbang_bytes:original)(t?tx:NULL,r?rx:NULL,len);
   assert(!phase&&nrise==8*len&&nfall==nrise&&nreads==24*len&&nwait==16*len);
   assert(nwrites==((!test||t)?8*len:(len>0)));
   if(!test){memcpy(wire,trace,8*len);if(r)memcpy(old,rx,len);}
   else {assert(!memcmp(wire,trace,8*len));if(r)assert(!memcmp(rx,old,len));}
  }
 }
 puts("PASS 72 SPI cases, same sampled levels, bytes and edge/wait counts, 32 -> 1 MOSI writes per read header");
}
#define QRTR_NODE_APPS 1
#define QMI_FLAG_RESP 2
#define QMI_DPM_OPEN_PORT 32
#define QMI_DPM_ERR_NO_EFFECT 26
struct mpss_m1_ctx { bool dpm_found,dpm_open_sent,dpm_opened; unsigned dpm_node,dpm_port;uint16_t dpm_open_txn; };
'''
for n in ['m2_validate_tlv_stream','m2_le16','mpss_m4_dpm_parse_open_rsp','d97b_dpm_match']:c+=fun(m,n)
c+=r'''
int main(){
 touch();
 for(int mode=0;mode<2;mode++){
  memset(rpmh_requests,0,sizeof(rpmh_requests));
  for(int i=0;i<10000;i++)checkbus(rand()%6,rand()%(mode?2:16384),rand()%(mode?2:16384),mode,i%7!=0);
 }
 memset(rpmh_requests,0,sizeof(rpmh_requests));
 checkbus(1,1,1,true,true);checkbus(0,1,1,true,true);
 assert(cmd_out==0x60004001u);checkbus(0,0,0,true,true);assert(cmd_out==0x60004001u);
 checkbus(1,0,0,true,false);checkbus(1,0,0,true,true);assert(cmd_out==0x40000000u);
 puts("PASS 20000 RPMh flag/bandwidth updates plus dark/restore and rollback");
 for(int i=0;i<2048;i++){
  struct mpss_m1_ctx ctx={!(i&1),!(i&2),!!(i&4),0,33,i&8?0:42};
  assert(d97b_dpm_match(&ctx,i&16,i&32?34:33,i&64?0:1,i&128?41:42,i&256?0:2,i&512?33:32,7,i&1024?15:14)==(i==0));
 }
 uint8_t b[14]={2,4,0,0,0,0,0,2,4,0,0,0,0,0};
 for(int n=0;n<=14;n++)assert(mpss_m4_dpm_parse_open_rsp(b,n,0,0)==(n==7));
 b[5]=26;assert(!mpss_m4_dpm_parse_open_rsp(b,7,0,0));b[3]=1;
 assert(mpss_m4_dpm_parse_open_rsp(b,7,0,0));b[5]=1;assert(!mpss_m4_dpm_parse_open_rsp(b,7,0,0));
 puts("PASS 2048 DPM reply combinations, duplicate, short, ERROR and NO_EFFECT");
}
'''
P('cases.c').write_text(c)
for cc in ['clang-21','gcc']:
 sp.run([cc,'-Wall','-Werror','-O2',*(['-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all'] if cc=='gcc' else []),'cases.c','-o','cases'],check=True)
 sp.run(['./cases'],check=True)

