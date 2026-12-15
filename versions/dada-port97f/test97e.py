from pathlib import Path as P
import subprocess as sp
s=P('HakiosBaseband.cpp').read_text()
old=P('../dada-port97d/HakiosBaseband.cpp').read_text()
def cut(t,a,b):
 i=t.index(a);return t[i:t.index(b,i)]
test=r'''#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>
#include <atomic>
using IOReturn=int;
using io_user_reference_t=uint64_t;
using OSAsyncReference64=uint64_t[8];
constexpr unsigned kOSAsyncRef64Count=8,HAKIOS_BB_CH_SAHARA=1,MACH_PORT_NULL=0;
constexpr int kIOReturnSuccess=0,kIOReturnOverrun=4;
struct IOExternalMethodArguments {unsigned asyncWakePort;uint64_t*asyncReference;unsigned asyncReferenceCount;uint64_t*scalarInput;unsigned scalarInputCount;};
unsigned releases=0, deliveries=0;
int result=0;
struct IOUserClient {static void releaseAsyncReference64(uint64_t *r){assert(r[0]==7);++releases;}};
struct HakiosBBAsyncHelper {static int deliver(uint64_t*r,int, uint64_t*ptr,unsigned count){assert(r[0]==7&&((count==0&&!ptr)||(count==1&&ptr)));++deliveries;return result;}};
thread_local bool locked=false;
struct AppleBasebandPCIInterface {std::atomic<unsigned> n{0};void registerService(){assert(!locked);n++;}};
struct state {unsigned d97e_sync,d97e_starts[3],d97e_sent,d97e_errors;bool d97e_registered; AppleBasebandPCIInterface*svc_ifaces[2];std::mutex lock;} st{},*g_bb=&st;
void IOLockLock(std::mutex& l){l.lock();locked=true;}
void IOLockUnlock(std::mutex& l){locked=false;l.unlock();}
struct mockmem {unsigned wrote=0,done=0,freed=0;unsigned writeBytes(unsigned,const uint8_t*,unsigned n){return wrote=n;}void complete(){done++;}void release(){freed++;}};
struct bb_pending_read {unsigned max_len;mockmem*mem;OSAsyncReference64 ref;};
'''
test+=cut(s,'static bool\nbb_is_async','/* ---- Channel ring buffer')
test+=cut(s,'static IOReturn\nd97e_start','/* A new SAHARA owner')
test+=cut(s,'static void\nd97e_publish_sahara','static uint32_t\nbb_count_servers_locked')
test+=cut(s,'static void\nbb_finish_read','static void\nbb_complete_reads_call')
test+='namespace old {\n'+cut(old,'static bool\nbb_is_async','/* ---- Channel ring buffer')
test+='int start(IOExternalMethodArguments *args){switch(7U){'+cut(old,'case 7U:  /* startChannelAsync','case 11U: /* registerTimeEvent')+'default: return -1;}}}\n'
first,sep,part=test.partition('namespace old {')
test=first+sep+part.replace('bb_', 'legacy_bb_')
test+=r'''int main(){
 AppleBasebandPCIInterface service;
 d97e_publish_sahara();assert(!st.d97e_registered);
 st.svc_ifaces[1]=&service;
 std::vector<std::thread> threads;
 for(int i=0;i<16;i++)threads.emplace_back([](){for(int j=0;j<1000;j++)d97e_publish_sahara();});
 for(auto &t:threads)t.join();
 assert(service.n==1);
 OSAsyncReference64 ref={7,1,2};uint64_t dir=0;
 IOExternalMethodArguments a{7,ref,3,&dir,1};
 result=77;assert(old::start(&a)==0&&deliveries==1&&releases==0);
 assert(d97e_start(1,&a)==77&&st.d97e_errors==1&&releases==0);
 for(int channel=0;channel<18;channel++)for(int r=0;r<4;r++)for(dir=0;dir<3;dir++)
 for(unsigned count=1;count<=8;count++){
  result=r;a.asyncReferenceCount=count;
  unsigned rel=releases,sent=deliveries;
  assert(d97e_start(channel,&a)==r);
  assert(releases==rel+unsigned(r==0)&&deliveries==sent+1);
 }
 assert(st.d97e_sent==24&&st.d97e_errors==73&&st.d97e_starts[0]==33&&st.d97e_starts[1]==32);
 a.asyncWakePort=0;unsigned prev=releases;
 assert(d97e_start(1,&a)==0&&releases==prev&&st.d97e_sync==1);
 for(int abort=0;abort<=1;abort++)for(int r=0;r<2;r++){
  result=r;mockmem m{};bb_pending_read rd{4,&m,{7,1,2}};
  uint8_t data[8]={};prev=releases;
  bb_finish_read(&rd,abort?1:0,abort?nullptr:data,abort?0:8);
  assert(m.done==1&&m.freed==1&&!rd.mem&&releases==prev+1);
 }
 puts("PASS old masked failure, 1728 completion paths, one release per accepted read, 16000 publication attempts/one match");
}'''
assert 'if (ch_idx != HAKIOS_BB_CH_SAHARA || g_bb->fake_boot)' in s
assert 'if (fChannel == HAKIOS_BB_CH_PBL && !g_bb->fake_boot)\n\t\t\td97e_publish_sahara();' in s
assert 'return d97e_start(fChannel, args);' in s
P('transport.cpp').write_text(test)
for cc in ['clang++-21','g++']:
 flags=['-O1','-Wall','-Werror','-std=c++17','-pthread']
 if cc=='g++':flags+=['-fsanitize=address,undefined','-no-pie','-fno-sanitize-recover=all']
 sp.run([cc,*flags,'transport.cpp','-o','t97e'],check=True)
 sp.run(['./t97e'],check=True)



