from pathlib import Path
import subprocess,shutil
w=Path(__file__).resolve().parent
base=w.parent/'dada-v74'
assert 'v75 hold swap=' in (w/'MiniIOMobileFramebuffer.cpp').read_text()
old=(base/'test74.py').read_text()
old=old.replace('sleeps==2&&frame==0','sleeps==0&&frame==0xffffffff&&sc.guards==1').replace('sleeps==3&&sc.guard_expired==1','sleeps==0&&sc.guards==2').replace('test74','scan75')
old=old.replace('ack=true;assert(return_to_panel(false)', 'ack=true;sc.track_frame=true;sc.frame_before=0xffffffff;frame=0;assert(return_to_panel(false)').replace('assert(reserve_driver_slot(0));sc.pending=true;', 'assert(sc.guards==1);assert(reserve_driver_slot(0));sc.pending=true;')
old=old.replace('static unsigned scan_zc_cfg=1,','static unsigned scan_ack_probe_ms=0,scan_zc_cfg=1,')
old=old.replace('assert(claim()==1);assert(claim()==2);', 'scan_ack_probe_ms=3;sc.pending=true;sc.track_frame=true;sc.frame_before=frame=0xffffffff;edge=2;assert(await_scanout_flush(1)&&frame==0&&sleeps==2);scan_ack_probe_ms=0;assert(claim()==1);assert(claim()==2);')
old=old.replace('bounded edge wait','observe frame without sleep')
exec(compile(old,'scan75.py','exec'),globals())
producer=fn(g,'IOReturn\nRedwoodGPUUserClient::waitProducer(')
poll=fn(g,'static bool\ngpuWaitLockFree(').replace('__asm__ volatile ("yield" ::: "memory");','++spins;')
interval=fn(g,'static inline uint32_t\nredwood_gpu_wait_sleep_us(')
oldgpu=(base/'RedwoodGPU.cpp').read_text()
oldwait=oldgpu[oldgpu.index('	if (gGPURingSyncMs != 0 && !fYields && dada_gpu_rings()) {'):]
oldwait=oldwait[:oldwait.index('	/*\n	 * The GPU reads memory')].replace('request->nr_bos','count')
present=fn(g,'bool\nMiniIOSurfaceDrawn(').replace("gGPULock == NULL","false")
oldpresent=fn(oldgpu,'bool\nMiniIOSurfaceDrawn(').replace("gGPULock == NULL","false").replace('MiniIOSurfaceDrawn(', 'oldPresent(')
dedup=fn(g,'static inline uint32_t\nredwood_dedup_fences(')
waitList=fn(g,'static bool\ngpuWaitListLockFree(')
p=r'''#include <cstdint>
#include <cassert>
#include <cstdio>
#include <vector>
#include <algorithm>
#include <random>
#include <functional>
#define NSEC_PER_USEC 1000ULL
#define GPU_ASK_AGAIN_US 150u
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define redwood_tl(...) ((void)0)
struct MiniIOSurface{uint32_t drawnOn[2],drawn;};
struct gpu_buffer{MiniIOSurface *surface;uint64_t generation;bool closed;};
using IOReturn=int;enum {kIOReturnSuccess=0,kIOReturnBadArgument=1,kIOReturnTimeout=2};
struct msm_gem_submit_bo{uint32_t flags,handle;uint64_t presumed;};
static uint64_t gGPURingSyncWaits,gGPURingSyncWaited,ringPeak,asyncWaiting,clockUs,finishUs;
static unsigned gGPURingSyncMs=3,ringRescans,ringSlow,ringTimeout,ringInvalid,retryParks,gGPURetryPark=1;
static unsigned asyncWaits,gGPUWaitSpinUs=250,spins,parks,reads,finished;
static bool gGPUReported,irq=true,rings=true,ready=true;
static bool redwood_gpu_ready(){return ready;}
static bool dada_gpu_rings(){return rings;}
static bool hakios_dada_gpu_fence_irq_active(){return irq;}
static void redwood_gpu_report(const char*){assert(false);}
static bool redwood_gpu_recover(){assert(false);return false;}
static int gGPULock=1;
#define GPU_PATIENCE_MS 5000
static unsigned displayRechecks,displayRejected;
static void IOLockUnlock(int){assert(gGPULock==1);--gGPULock;}
static void IOLockLock(int){assert(!gGPULock);++gGPULock;}
static bool tryBusy=false;
static bool IOLockTryLock(int v){if(tryBusy)return false;IOLockLock(v);return true;}
static void absolutetime_to_nanoseconds(uint64_t n,uint64_t *v){*v=n;}
static void nanoseconds_to_absolutetime(uint64_t n,uint64_t *v){*v=n;}
static uint64_t mach_absolute_time(){return 1000*clockUs++;}
static void delay_for_interval(unsigned n,uint64_t){assert(!gGPULock);clockUs+=n;}
static std::function<void()> post;
static std::vector<unsigned> events;
static bool perRing=false; static unsigned completeByRing[2];
static bool redwood_gpu_done(uint32_t n){
 if(perRing){auto a=completeByRing[n&1];return !n||(a&&int32_t(a-n)>=0);}
 ++reads;return !n || (finished && int32_t(finished-n)>=0);
}
static bool hakios_dada_gpu_wait_fence_irq(uint32_t n,uint64_t us){
 assert(!gGPULock);++parks;events.push_back(n);
 clockUs+=std::min<uint64_t>(std::min<uint64_t>(2000,us), finishUs>clockUs?finishUs-clockUs:0);
 if(clockUs>=finishUs){
  finished=n;if(perRing)completeByRing[n&1]=n;
  if(post)post();
 }
 return redwood_gpu_done(n);
}
struct RedwoodGPUUserClient{
 gpu_buffer *fBuffers; bool fYields=false;
 gpu_buffer *buffer(unsigned h){return h && h<=128 && !fBuffers[h-1].closed?&fBuffers[h-1]:nullptr;}
 IOReturn waitProducer(msm_gem_submit_bo*,uint32_t);
 bool waitOK(msm_gem_submit_bo *bo,uint32_t n){return waitProducer(bo,n)==kIOReturnSuccess;}
 void before(msm_gem_submit_bo*,uint32_t);
};
''' +interval+'\n'+poll+'\n'+dedup+'\n'+waitList+'\n'+oldpresent+'\n'+present+'\n'+producer+'''
void RedwoodGPUUserClient::before(msm_gem_submit_bo *bos,uint32_t count){
'''+oldwait+r'''
}
int main(){
 MiniIOSurface surf[128]{};
 gpu_buffer b[128]{};msm_gem_submit_bo bo[128]{};
 RedwoodGPUUserClient c{b};
 for(unsigned i=0;i<128;++i){b[i].surface=surf+i;bo[i].handle=i+1;}
 assert(c.waitOK(bo,128)&&!parks);
 surf[0].drawnOn[1]=1;finishUs=6000;
 c.before(bo,1);
 assert(!redwood_gpu_done(1)&&clockUs<finishUs&&gGPULock);
 clockUs=0;assert(c.waitOK(bo,1)&&redwood_gpu_done(1)&&clockUs>=6000&&ringSlow==1);
 puts("6 ms producer: reproduced early return in v74, v75 waits for completion");
 finished=0;surf[0].drawnOn[1]=3;finishUs=clockUs+200;
 post=[&](){if(finished==3){surf[1].drawnOn[1]=5;finishUs=clockUs+200;}};
 assert(c.waitOK(bo,2)&&finished==5&&gGPULock);post={};
 finished=0;surf[0].drawnOn[1]=7;finishUs=clockUs+400;
 post=[&](){++b[1].generation;};
 assert(c.waitProducer(bo,2)==kIOReturnBadArgument&&ringInvalid==1&&gGPULock);
 post={};assert(c.waitOK(bo,2));
 finished=0;finishUs=clockUs+400;post=[&](){b[0].closed=true;};
 assert(c.waitProducer(bo,2)==kIOReturnBadArgument&&ringInvalid==2&&gGPULock);
 post={};b[0].closed=false;assert(c.waitOK(bo,2));
 puts("handle recycled and released during unlocked wait: rejected, new request valid");
 finished=0;surf[0].drawnOn[1]=0xffffffff;surf[1].drawnOn[1]=1;finishUs=clockUs+200;
 assert(c.waitOK(bo,2)&&finished==1);
 std::mt19937 rng(75);
 for(unsigned i=0;i<128;i++)surf[i].drawnOn[1]=2*i+3;
 for(unsigned n=0;n<2000;n++){
  std::shuffle(bo,bo+128,rng);finished=0;finishUs=clockUs+500;
  events.clear();assert(c.waitOK(bo,128)&&finished==257&&gGPULock);
  assert(events.size()==1&&events[0]==257);
 }
 puts("FIFO, wrap, revalidation, 2000 input permutations passed");
 finishUs=clockUs+500000;finished=0;uint64_t t=clockUs;
 assert(c.waitProducer(bo,128)==kIOReturnTimeout&&gGPULock&&clockUs-t<=250010&&ringTimeout==1);
 finishUs=clockUs+4000;post=[&](){surf[127].drawnOn[1]+=2;finishUs=clockUs+4000;};
 t=clockUs;assert(!c.waitOK(bo,128)&&gGPULock&&clockUs-t<=250010);post={};
 ready=false;assert(!c.waitOK(bo,128)&&gGPULock);ready=true;
 gGPUReported=true;assert(!c.waitOK(bo,128)&&gGPULock);gGPUReported=false;
 rings=false;assert(!c.waitOK(bo,128)&&gGPULock);rings=true;
 puts("stalled producer, continuous replacement, GPU unavailable, failed ring: no unsafe submit");
 IOLockUnlock(gGPULock);
 MiniIOSurface screen{};
 assert(MiniIOSurfaceDrawn(&screen,0));
 for (bool dual:{false,true}){
  rings=dual;
  for(bool current:{false,true}){
   screen={{2,0},2};finished=0;finishUs=clockUs+500;
   post=[&](){if (finished==2){screen.drawnOn[1]=3;screen.drawn=3;finishUs=clockUs+1000;}};
   assert(current?MiniIOSurfaceDrawn(&screen,5):oldPresent(&screen,5));
   assert(finished==(current?3u:2u)&&!gGPULock);post={};
  }
 }
 assert(displayRechecks==2);
 perRing=true;screen={{42,7},42};events.clear();
 completeByRing[0]=42;completeByRing[1]=5;finishUs=clockUs+400;
 assert(!MiniIOSurfaceDrawn(&screen,0)&&events.empty());
 assert(MiniIOSurfaceDrawn(&screen,2)&&events.size()==1&&events.back()==7);
 screen={{44,7},44};finishUs=clockUs+500;
 assert(!MiniIOSurfaceDrawn(&screen,0));assert(MiniIOSurfaceDrawn(&screen,3)&&events.back()==44);
 perRing=false;assert(displayRejected==2);displayRejected=0;
 puts("display: independent rings and pending recheck at zero deadline passed");
 screen={{12,0},12};finished=0;finishUs=clockUs+1500;
 post=[&](){screen.drawn+=2;screen.drawnOn[0]=screen.drawn;finishUs=clockUs+1500;};
 t=clockUs;assert(!MiniIOSurfaceDrawn(&screen,5)&&!gGPULock&&clockUs-t<5020&&displayRejected==1);
 post={};assert(!MiniIOSurfaceDrawn(&screen,0));
 finished=screen.drawn;assert(MiniIOSurfaceDrawn(&screen,0));
 tryBusy=true;assert(!MiniIOSurfaceDrawn(&screen,0)&&!gGPULock);tryBusy=false;
 puts("display: contended zero-deadline check never takes a blocking GPU lock");
 ready=false;assert(!MiniIOSurfaceDrawn(&screen,500));ready=true;
 puts("display: v74 accepts superseded fence, v75 waits latest on 1 and 2 rings, bounded churn, zero timeout and GPU unavailable passed");
 finished=0;finishUs=clockUs+10000;spins=parks=reads=retryParks=0;
 assert(!gpuWaitLockFree(555,500,false));unsigned first=spins,before=reads;
 assert(first>0&&parks);spins=parks=reads=0;
 assert(!gpuWaitLockFree(555,500,true));assert(!spins&&parks&&retryParks==1);
 printf("simulated 500 us IRQ timeout: poll checks %u -> %u on retry; yield cycles %u -> %u\n",before,reads,first,spins);
 finishUs=clockUs+350;assert(gpuWaitLockFree(555,500,true));
 unsigned keep=parks;assert(gpuWaitLockFree(555,0,true)&&parks==keep);
 assert(!gpuWaitLockFree(557,0,true)&&parks==keep);
 irq=false;spins=0;assert(!gpuWaitLockFree(557,500,true)&&spins>0&&parks==keep);
 irq=true;gGPURetryPark=0;finishUs=clockUs+450;spins=0;
 assert(gpuWaitLockFree(557,500,true)&&spins>0);
 puts("retry success, zero deadline, IRQ-off and opt-out regression checks passed");
}
'''
(w/'sync75.cpp').write_text(p)
subprocess.run(['g++','-std=c++17','-O2','-fsanitize=undefined','-fno-sanitize-recover=all','sync75.cpp','-o','sync75'],check=True)
subprocess.run(['./sync75'],check=True,timeout=20)
# Extract only the accounting path. Exercise it concurrently with snapshot reads.
over=fn(g,'static void\nwaitOver(')
before=fn(oldgpu,'static void\nwaitOver(')
assert 'gGPUStat.over' not in over and g.count('waitOver(&')==2
for line in ('waitOver(&r.waitFence.timeout','waitOver(&r.cpuPrep.timeout'):
 at=g.index(line)
 assert 'IOLockLock(gGPULock)' not in g[at-45:at]
p=r'''#include <cstdint>
#include <cassert>
#include <thread>
#include <atomic>
#include <mutex>
#include <vector>
#include <cstdio>
#include <chrono>
#include <algorithm>
#define NSEC_PER_SEC 1000000000ULL
struct msm_timespec { int64_t seconds,nanoseconds; };
static uint32_t asyncOver;
static std::atomic<uint32_t> logs;
#define IOLog(...) (++logs)
static uint64_t mach_absolute_time(){return 0;}
static uint64_t mach_continuous_time(){return 0;}
static void absolutetime_to_nanoseconds(uint64_t n,uint64_t *v){*v=n;}
struct {uint32_t over;} gGPUStat;
static std::mutex lock;
'''+over+'\n'+before.replace('waitOver(','oldWaitOver(')+r'''
int main(){
 constexpr int count=100000;
 std::atomic<unsigned> done{0};
 std::thread threads[8];
 msm_timespec t{};
 for(auto &th:threads)th=std::thread([&](){for(int i=0;i<count;++i)waitOver(&t,i);++done;});
 uint64_t sum=0;
 while(done!=8){sum+=__atomic_exchange_n(&asyncOver,0u,__ATOMIC_RELAXED);std::this_thread::yield();}
 for(auto &th:threads)th.join();
 sum+=__atomic_exchange_n(&asyncOver,0u,__ATOMIC_RELAXED);
 assert(logs==4&&sum==800000);
 printf("failed probe accounting: 8 concurrent writers, %llu exact, 4 messages; no GPU lock\n",(unsigned long long)sum);
 auto bench=[&](bool old) {
  auto begin=std::chrono::steady_clock::now();
  for(int n=0;n<1000000;n++){
   if(old){std::lock_guard<std::mutex> guard(lock);oldWaitOver(&t,n);}
   else waitOver(&t,n);
  }
  return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-begin).count()/1000000.0;
 };
 std::vector<double> a,b;
 for(int i=0;i<11;i++){if(i%2){b.push_back(bench(false));a.push_back(bench(true));}
 else{a.push_back(bench(true));b.push_back(bench(false));}}
 std::sort(a.begin(),a.end());std::sort(b.begin(),b.end());
 assert(gGPUStat.over==11000000&&asyncOver==11000000&&logs==8);
 printf("x86 Linux std::mutex proxy, 11x1M accounting only, median ns/probe %.2f -> %.2f (not iOS latency)\n",a[5],b[5]);
}
'''
(w/'probe75.cpp').write_text(p)
subprocess.run(['g++','-pthread','-std=c++17','-O2','probe75.cpp','-o','probe75'],check=True)
subprocess.run(['./probe75'],check=True,timeout=30)

block=f[f.index('			MiniIOSurface *candidate = fRetained'):f.index('			scanned = scanout(')]
src=r'''#include <cassert>
#include <cstdint>
#define redwood_tl(...) ((void)0)
struct MiniIOSurface{uint32_t drawn; int splashSlot;};
static unsigned unlocked, flips, checks, fScanRetried, fScanPreempted;
static bool completed;
static bool MiniIOSurfaceDrawn(MiniIOSurface*,unsigned ms){assert(!ms);++checks;return completed;}
static void IOLockUnlock(int){++unlocked;}
static void show(MiniIOSurface *held, MiniIOSurface* in,uint32_t seen) {
 struct {MiniIOSurface* surface;} fRetained[1]={{held}};
 MiniIOSurface *surfaces[1]={in};uint32_t observed[1]={seen};
 int singleIdx=0,fLock=1;
'''+block+r'''
 ++flips;
}
int main(){
 MiniIOSurface s{4,2};show(&s,&s,4);assert(flips==1&&!checks);
 s.drawn=6;show(&s,&s,4);assert(flips==1&&checks==1&&unlocked==1);
 completed=true;show(&s,&s,4);assert(flips==2&&checks==2&&unlocked==1);
 show(&s,nullptr,0);assert(flips==3&&checks==2);
 s.splashSlot=-1;show(&s,&s,0);assert(flips==4&&checks==2);
 assert(fScanPreempted==1&&fScanRetried==2);
}
'''
(w/'hold75.cpp').write_text(src)
subprocess.run(['g++','-std=c++17','-O2','hold75.cpp','-o','hold75'],check=True)
subprocess.run(['./hold75'],check=True)
print('pre-present check: pending single-layer update skips both flip and CPU fallback, completed and retained input paths passed')
