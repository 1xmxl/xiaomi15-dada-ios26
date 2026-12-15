from pathlib import Path as P
import subprocess as sp
s=P('HakiosBaseband.cpp').read_text()
def extract(t,old):
 i=t.index('case 0U: { /* open(flags) */',t.index('AppleBasebandPCIUserClient::externalMethod'))
 j=t.index('return ok ? kIOReturnSuccess : kIOReturnExclusiveAccess;',i)
 body=t[i:j]
 body=body[body.index('bool ok = false;'):body.index('if (!ok && fChannel < 32U)')]
 return 'bool '+('before' if old else 'after')+'() {\n'+body+'(void)cur_stage;return ok;\n}'
test=r'''#include <sys/hakios_bb_bridge.h>
#include <cassert>
#include <cstdio>
#include <cstring>
struct bb_channel_queue {void *owner;unsigned opens;};
struct state {
 int lock,bootstage; uint64_t d97e_open_ms;
 bool fake_boot,pbl_image_sent,modem_ready;
 uint32_t d97f_remaining; unsigned d97d_success_mask,d97d_reopens,d97d_hellos;
 hakios_bb_sahara_state sahara;
 bb_channel_queue ch[HAKIOS_BB_CH_COUNT];
} store,*g_bb=&store;
static unsigned frames=0; uint64_t bb_now_ms(){return 123;}
void IOLockLock(int& l){assert(l++==0);}
void IOLockUnlock(int& l){assert(--l==0);}
void bb_ch_flush_locked(int c){assert(store.lock&&c==1);frames=0;}
void bb_ch_push_unlocked(int c,const uint8_t*p,uint32_t n){assert(!store.lock&&c==1&&n==48&&p[0]==1);++frames;}
void d97f_start(state *rt,hakios_bb_sahara_out *out){rt->d97f_remaining=0;hakios_bb_sahara_start(&rt->sahara,out);}
void bb_publish_bootstage(int s,bool){assert(!store.lock&&s==store.bootstage);}
'''
test+=s[s.index('static inline bool\nd97d_retry_hello'):s.index('IOReturn\nAppleBasebandPCIUserClient::externalMethod')]
test+='struct client {unsigned fChannel=1;\n'+extract(s,False)+extract(P('../dada-port97d/orig/HakiosBaseband.cpp').read_text(),True)+r'''};
int main(){
 client a,b;
 for(int old=1;old>=0;old--){
  store={};frames=0;
  assert(old?a.before():a.after());assert(frames==1);
  assert(!(old?b.before():b.after()));
  frames=0;store.ch[1].owner=nullptr;
  assert(old?b.before():b.after());
  assert(frames==(old?0U:1U));
 }
 assert(store.d97d_reopens==1&&store.d97d_hellos==2);
 uint8_t reply[24]={2,0,0,0,24};hakios_bb_sahara_out out={};
 hakios_bb_sahara_rx(&store.sahara,reply,sizeof reply,&out);
 assert(store.sahara.phase==HAKIOS_BB_SAHARA_WAIT_DONE);
 unsigned count=0,diff=0;
 for(int owner=0;owner<3;++owner)for(int stage=-1;stage<=2;++stage)
 for(int phase=0;phase<6;++phase)for(unsigned flags=0;flags<16;++flags)
 for(unsigned c=0;c<HAKIOS_BB_CH_COUNT;++c){
  a.fChannel=c;
  store={};store.ch[c].owner=owner==0?nullptr:owner==1?&a:&b;
  store.bootstage=stage;store.sahara.phase=(hakios_bb_sahara_phase)phase;
  store.modem_ready=flags&1;store.fake_boot=flags&2;store.pbl_image_sent=flags&4;
  state prior=store;frames=flags>>3;
  bool prev=a.before();unsigned old_frames=frames;
  store=prior;frames=flags>>3;
  bool cur=a.after();assert(prev==cur);
  bool changed=owner==0&&stage==1&&phase==1&&!(flags&7)&&c==1;
  assert(store.d97d_reopens==unsigned(changed));
  if(changed){assert(frames==1);++diff;}else assert(frames==old_frames);
  assert(store.d97d_success_mask==(cur?(1U<<c):0));++count;
 }
 printf("PASS old missed HELLO, new resend, accepted response, %u cases, %u retry cases, no duplicate on owner reuse\n",count,diff);
}
'''
P('reopen.cpp').write_text(test)
for cc,cxx in [('clang-21','clang++-21'),('gcc','g++')]:
 flags=['-I../dada-port96f/newinc','-O1','-g','-fsanitize=address,undefined','-fno-sanitize-recover=all','-fno-pie']
 if cc=='clang-21':flags=flags[:3]+['-fno-pie']
 sp.run([cc,*flags,'-c','hakios_bb_qmux.c','-o','protocol.o'],check=True)
 sp.run([cxx,*flags,'-no-pie','-Wall','-Werror','reopen.cpp','protocol.o','-o','reopen'],check=True)
 sp.run(['./reopen'],check=True)



