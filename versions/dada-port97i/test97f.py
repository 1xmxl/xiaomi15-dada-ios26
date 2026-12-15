from pathlib import Path as P
import hashlib,subprocess as sp
s=P('HakiosBaseband.cpp').read_text()
assert hashlib.sha256(P('kernel-annibale_bb_sahara.h').read_bytes()).hexdigest()=='99dbc9a72d50e0f59824ef65e5cda4406e63f348c140b86ad4f9dbfe408ba5a5'
code=s[s.index('static void\nd97f_store32'):s.index('/* ---- Host channel write dispatcher')]
test=r'''#include <sys/hakios_bb_bridge.h>
#include "kernel-annibale_bb_sahara.h"
#include <cassert>
#include <cstdio>
#include <cstring>
struct hakios_bb_runtime{
 hakios_bb_sahara_state sahara;
 uint32_t d97f_remaining,d97f_requests,d97f_chunks,d97f_done,d97f_error;
};
''' +code+r'''
int main(){
 uint8_t reply[48]={2,0,0,0,48,0,0,0,2,0,0,0,1},done[8]={5,0,0,0,8},buf[4097]={};
 hakios_bb_sahara_state old{};
 hakios_bb_sahara_out out{};
 hakios_bb_sahara_init(&old,21);
 hakios_bb_sahara_start(&old,&out);
 hakios_bb_sahara_rx(&old,reply,48,&out);
 assert(out.count==1&&out.pkt[0][0]==4);
 for(unsigned split=1;split<=4096;split++){
  hakios_bb_runtime x{};
  hakios_bb_sahara_init(&x.sahara,21);
  bbs_dev ref{};bbs_init(&ref);
  uint8_t msg[48]={};
  unsigned n=bbs_hello(msg,48);ref.state=BBS_WAIT_HELLO_RESP;
  d97f_start(&x,&out);
  assert(n==48&&out.count==1&&out.len[0]==n&&!memcmp(msg,out.pkt[0],n));
  auto check=[&](uint8_t *p,unsigned len){
   bbs_result r=bbs_host_write(&ref,p,len,msg,sizeof(msg));
   d97f_receive(&x,p,len,&out);
   assert(out.count==(r.action==BBS_SEND?1u:0u));
   if(out.count)assert(r.len==out.len[0]&&!memcmp(out.pkt[0],msg,r.len));
  };
  check(reply,48);
  assert(x.d97f_requests==1&&x.d97f_remaining==4096);
  check(buf,split);
  if(split<4096){assert(x.d97f_remaining==4096-split&&!x.d97f_chunks);check(buf+split,4096-split);}
  assert(x.d97f_chunks==1&&x.d97f_done==0&&x.sahara.bootstage==1);
  check(done,8);
  assert(x.d97f_done==1&&!x.d97f_error&&x.sahara.bootstage==2&&ref.state==BBS_COMPLETE);
 }
 for(unsigned n=0;n<4096;n++){
  hakios_bb_runtime x{};
  hakios_bb_sahara_init(&x.sahara,21);d97f_start(&x,&out);
  d97f_receive(&x,reply,48,&out);if(n)d97f_receive(&x,buf,n,&out);
  d97f_abandon(&x);d97f_abandon(&x);
  assert(!x.d97f_remaining&&x.d97f_error==1&&x.sahara.phase==HAKIOS_BB_SAHARA_IDLE);
  d97f_start(&x,&out);d97f_receive(&x,reply,48,&out);
  assert(x.d97f_remaining==4096&&out.pkt[0][0]==3);
 }
 for(int trial=0;trial<10;trial++){
  hakios_bb_runtime x{};
  hakios_bb_sahara_init(&x.sahara,21);
  d97f_start(&x,&out);
  uint8_t r[48];memcpy(r,reply,48);
  if(trial==0)r[16]=1;
  if(trial==1)r[4]=36;
  if(trial==2)r[20]=2;
  if(trial==3)r[0]=5;
  if(trial==4)r[4]=49;
  d97f_receive(&x,r,48,&out);
  if(trial==5)d97f_receive(&x,buf,4097,&out);
  if(trial==6)d97f_receive(&x,buf,0,&out);
  if(trial==7)d97f_receive(&x,nullptr,16,&out);
  if(trial==8){d97f_receive(&x,buf,4096,&out);d97f_receive(&x,r,48,&out);}
  if(trial==9){d97f_receive(&x,buf,64,&out);d97f_receive(&x,buf,4096,&out);}
  assert(!out.count&&x.d97f_error==1&&!x.d97f_done&&x.sahara.bootstage!=2);
  d97f_start(&x,&out);assert(x.d97f_remaining==0&&out.count==1);
 }
 puts("PASS V97e omitted READ_DATA; V97f 4096 payload splits byte-identical to K90 for HELLO/READ_DATA/END/DONE, 4096 abandoned transfers restarted, 10 invalid sequences rejected");
}'''
P('exchange.cpp').write_text(test)
for cc,cxx in [('clang-21','clang++-21'),('gcc','g++')]:
 flags=['-I../dada-port96f/newinc','-O1','-g','-fno-pie']
 if cc=='gcc': flags+=['-fsanitize=address,undefined','-fno-sanitize-recover=all']
 sp.run([cc,*flags,'-c','hakios_bb_qmux.c','-o','protocol.o'],check=True)
 sp.run([cxx,*flags,'-no-pie','-Wall','-Werror','exchange.cpp','protocol.o','-o','exchange'],check=True)
 sp.run(['./exchange'],check=True)

