from pathlib import Path as P
import subprocess as sp
s=P('HakiosBaseband.cpp').read_text()
def cut(a,b):
 i=s.index(a);return s[i:s.index(b,i)]
guard=cut('if (g_bb->d97g_wait_qmux && (!g_bb->modem_ready','g_bb->ch[ch_idx].frames_in++;')
assert 'rt->d97g_wait_qmux = !rt->fake_boot && mpss_probe == 5U;' in s
c=r'''#include <sys/hakios_bb_bridge.h>
#include <mutex>
#include <cassert>
#include <atomic>
#include <vector>
#include <thread>
#include <cstdio>
#include <cstring>
thread_local bool locked;
std::mutex lock;
void IOLockLock(std::mutex*m){assert(!locked);m->lock();locked=true;}
void IOLockUnlock(std::mutex*m){assert(locked);locked=false;m->unlock();}
struct AppleBasebandPCIInterface {std::atomic<unsigned> calls{0};void registerService(){assert(!locked);calls++;}};
struct AppleBaseband {void messageClients(unsigned){assert(!locked);}};
void bb_publish_bootstage(int,bool){assert(!locked);}
#define IOLog(...) (void)nservers
struct hakios_bb_runtime {
 std::mutex *lock;
 bool modem_ready,tx_fn,transport_ctx,published;
 AppleBasebandPCIInterface *svc_ifaces[HAKIOS_BB_CH_COUNT];
 AppleBaseband *svc_bb;
 struct{unsigned in_reset;}ctrl;
 int bootstage;
 hakios_bb_qmux qmux;
 '''+cut('bool                          d97g_wait_qmux','uint32_t                      d97e_starts')+r'''
} st{},*g_bb=&st;
'''+cut('static bool\nd97g_deferred','static IOReturn\nbb_host_write_dispatch')+cut('static inline void\nbb_next_modem_ready_state','static inline __attribute__')+cut('static uint32_t\nbb_count_servers_locked','static uint32_t\nbb_count_clients_locked')+cut('extern "C" void\nhakios_bb_bridge_set_modem_ready','extern "C" void\nhakios_bb_bridge_set_bootstage')+r'''
unsigned freed=0;
void IOFreeData(void*,unsigned){assert(!locked);freed++;}
constexpr int kIOReturnNotReady=17;
uint8_t o[3][4096];
int sendframe(unsigned ch,uint8_t *p,unsigned len){
 int scratch=0,*stage=&scratch;
 IOLockLock(st.lock);
 '''+guard+r'''
 auto r=hakios_bb_qmux_from_host(&st.qmux,ch,p,len,o[0],o[1],4096,o[2],4096);
 d97g_result_locked(&st,r,o[0]);
 IOLockUnlock(st.lock);
 if(r.action==HAKIOS_BB_ACT_TO_MODEM)return -1;
 return r.cid;
}
int request(unsigned ch,uint8_t svc){
 uint8_t p[]={1,15,0,0,0,0,0,1,0x22,0,4,0,1,1,0,svc};return sendframe(ch,p,sizeof p);
}
int main(){
 for(unsigned i=0;i<HAKIOS_BB_CH_COUNT;i++){
  assert(d97g_deferred(true,i)==(i==HAKIOS_BB_CH_QMUX1||i==HAKIOS_BB_CH_QMUX2));
  assert(!d97g_deferred(false,i));
 }
 AppleBasebandPCIInterface a,b;
 st.lock=&lock;st.d97g_wait_qmux=true;
 st.svc_ifaces[HAKIOS_BB_CH_QMUX1]=&a;
 st.svc_ifaces[HAKIOS_BB_CH_QMUX2]=&b;
 hakios_bb_qmux_init(&st.qmux);
 const uint8_t core[]={2,3,11,1,26};
 for(unsigned i=0;i<635;i++)assert(request(i%2,core[i%5])==17);
 assert(st.d97g_early==635&&freed==635&&st.qmux.ctl_reqs==0&&!st.d97g_matched);
 for(unsigned i=0;i<5;i++)assert(hakios_bb_qmux_server_new(&st.qmux,core[i],1,0,93+i));
 for(int i=0;i<7;i++){
  st.published=i&1;st.tx_fn=i&2;st.transport_ctx=i&4;
  hakios_bb_bridge_set_modem_ready(true);assert(!st.d97g_matched&&!a.calls&&!b.calls);
 }
 st.published=st.tx_fn=st.transport_ctx=true;
 hakios_bb_bridge_set_modem_ready(false);assert(!st.d97g_matched);
 std::vector<std::thread> threads;
 for(int i=0;i<16;i++)threads.emplace_back([](){for(int k=0;k<1000;k++)hakios_bb_bridge_set_modem_ready(true);});
 for(auto &t:threads)t.join();
 assert(st.d97g_matched&&a.calls==1&&b.calls==1&&st.modem_ready);
 for(unsigned ch=0;ch<2;ch++){
  for(auto svc:core){
   int id=request(ch,svc);assert(id>0&&id<256);
   if(svc==2||svc==3){
    uint8_t msg[]={1,12,0,0,svc,(uint8_t)id,0,9,0,0x20,0,0,0};assert(sendframe(ch,msg,sizeof msg)==-1);
   }
  }
  assert(request(ch,HAKIOS_BB_SVC_BSP)>0);
  assert(!request(ch,0));
 }
 assert(st.d97g_physical==10&&st.d97g_assigned==31&&st.d97g_bad_svc==2);
 assert(st.d97g_route==4&&st.d97g_forwarded==3);
 hakios_bb_bridge_set_modem_ready(false);assert(request(0,2)==17&&freed==636);
 hakios_bb_bridge_set_modem_ready(true);assert(a.calls==1&&b.calls==1);
 assert(request(0,2)>0&&st.d97g_physical==11);
 puts("PASS 635 simulated premature writes blocked, no control side effects, incomplete transport, 16000 ready calls, one registration per channel, five core services each, DMS/NAS routes, local and BAD_SVC counters, offline/online cycle");
}
'''
P('match.cpp').write_text(c)
for cc,cxx in [('clang-21','clang++-21'),('gcc','g++')]:
 flags=['-I../dada-port96f/newinc','-O1','-g','-fno-pie']
 if cc=='gcc':flags+=['-fsanitize=address,undefined','-fno-sanitize-recover=all']
 sp.run([cc,*flags,'-c','hakios_bb_qmux.c','-o','protocol.o'],check=True)
 sp.run([cxx,*flags,'-pthread','-no-pie','-std=c++17','-Wall','-Werror','match.cpp','protocol.o','-o','match'],check=True)
 sp.run(['./match'],check=True)

