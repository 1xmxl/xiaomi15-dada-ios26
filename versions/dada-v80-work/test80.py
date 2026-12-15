from pathlib import Path
import subprocess
w=Path(__file__).resolve().parent
g=(w/'RedwoodGPU.cpp').read_text()
old=(w.parent/'dada-v79/RedwoodGPU.cpp').read_text()
c=(w/'hakios_cpu_idle.c').read_text()
def blk(s,a,b):
 i=s.index(a);return s[i:s.index(b,i)]
def fn(s,a):return blk(s,a,'\n}')+'\n}\n'
def wait(src,name):
 return fn(src,'static bool\ngpuWaitLockFree(').replace('gpuWaitLockFree',name).replace('__asm__ volatile ("yield" ::: "memory");','noop();')
t=r'''#include <cassert>
#include <cstdint>
#include <atomic>
#include <thread>
#include <mutex>
#include <cstring>
#include <vector>
#include <cstdio>
#include <algorithm>
#include <random>
#include <strings.h>
#define MAX_CPUS 8
#define os_atomic_load(p,m) __atomic_load_n(p,__ATOMIC_RELAXED)
#define NSEC_PER_SEC 1000000000ULL
#define NSEC_PER_MSEC 1000000ULL
#define NSEC_PER_USEC 1000ULL
#define GPU_PATIENCE_MS 5000
#define MIN(a,b) ((a)<(b)?(a):(b))
bool gGPUReported;
std::mutex lock1,*gGPULock=&lock1;
void IOLockLock(std::mutex*m){m->lock();}
void IOLockUnlock(std::mutex*m){m->unlock();}
std::atomic<unsigned> reports,throttle;
std::atomic<uint64_t> now;
thread_local unsigned reads;
bool finished,sim;
uint64_t finishAt,disabledAt;
unsigned activeReads,armed,delays;
uint32_t gGPUWaitSpinUs, retryParks,asyncWaits;
uint64_t asyncWaiting;
bool gGPURetryPark;
uint64_t mach_absolute_time(){++reads;if(sim)now+=100;return now;}
uint64_t mach_continuous_time(){++reads;return now+5000000000ULL;}
void nanoseconds_to_absolutetime(uint64_t t,uint64_t*r){*r=t;}
void absolutetime_to_nanoseconds(uint64_t t,uint64_t*r){*r=t;}
void redwood_gpu_report(const char*){++reports;}
bool redwood_gpu_done(unsigned i){return sim?now>=finishAt:finished;}
bool redwood_gpu_ready(){return true;}
bool redwood_gpu_recover(){return true;}
void delay_for_interval(unsigned x,unsigned y){if(sim){now+=x*y;delays++;}else{assert(x==200);++throttle;}}
bool hakios_dada_gpu_fence_irq_active(){activeReads++;return now<disabledAt;}
bool hakios_dada_gpu_wait_fence_irq(unsigned t,uint64_t us){
 if(!hakios_dada_gpu_fence_irq_active()||!us)return false;
 ++armed;if(redwood_gpu_done(t))return true;
 now+=std::min<uint64_t>(us,17)*1000;
 return redwood_gpu_done(t);
}
unsigned redwood_gpu_wait_sleep_us(unsigned i){return i<2?10:60;}
void noop(){}
''' + blk(c,'static struct __attribute__((aligned(128)))','uint64_t hakios_prime_cpu_mask(void);')+fn(c,'void\nhakios_prime_sched_stats(')+blk(g,'struct msm_timespec {','struct msm_param {')+blk(g,'struct msm_gem_cpu_prep {','struct msm_gem_submit_cmd {')+blk(g,'struct msm_wait_fence {','struct msm_gem_madvise {')+blk(g,'static uint32_t deadlineMisses[4];','static uint32_t asyncWaits,')+fn(g,'static uint64_t\nmicrosecondsUntil(')+fn(old,'static uint64_t\nmicrosecondsUntil(').replace('microsecondsUntil','refTime')+wait(old,'refWait')+wait(g,'newWait')+r'''
int main(){
 static_assert(sizeof(hakios_sched_stats[0])==128);
 static_assert(sizeof(msm_wait_fence)==32);
 std::mt19937_64 rng(80);
 uint64_t prime=0,perf=0,mig=0,p,f,m;
 for(unsigned i=0;i<100000;i++){
   auto &s=hakios_sched_stats[rng()%8];
   switch(rng()%5){
    case 0:++s.to_prime;prime++;break;
    case 1:++s.to_perf;perf++;break;
    case 2:++s.hint_migr;mig++;break;
    case 3:++s.override_to_prime;prime++;mig++;break;
    case 4:++s.override_to_perf;perf++;mig++;break;
   }
   hakios_prime_sched_stats(&p,&f,&m);assert(prime==p&&perf==f&&mig==m);
 }
 hakios_prime_sched_stats(nullptr,nullptr,nullptr);
 printf("CPU 100000 mixed counter samples OK\n");
 unsigned n=0;
 for(int up=0;up<2;++up)for(int i=0;i<200000;++i){
  now=rng()%1000000000000ULL;int64_t a=now+(up?0:5000000000LL)+(int64_t)(rng()%7000000000ULL)-1000000000LL;
  int64_t jitter=(int)(rng()%7)-3;
  msm_timespec d{a/1000000000+jitter,a%1000000000-jitter*1000000000};
  assert(microsecondsUntil(&d,up)==refTime(&d,up));n++;
 }
 for(int up=0;up<2;++up)for(int64_t sec:std::vector<int64_t>{INT64_MIN,-1,0,1,5,6,11,INT64_MAX})for(int64_t ns:std::vector<int64_t>{INT64_MIN,-1,0,1,999,1000,1001,INT64_MAX}){
  now=1000000000;reads=0;msm_timespec d{sec,ns};
  __int128 left=(__int128)sec*1000000000+ns-now-(up?0:5000000000LL);
  uint64_t ref=left<=0?0:std::min<__int128>((left+999)/1000,5000000);
  assert(microsecondsUntil(&d,up)==ref);if(!sec&&!ns)assert(!reads);++n;
 }
 printf("clock: %u including unnormalized and extreme deadlines OK\n",n);
 unsigned char buf[144];for(auto &b:buf)b=rng();
 enum{kMsmGemCpuPrep=0x44,kMsmWaitFence=0x47};
 for(int selector:{1,int(kMsmWaitFence),int(kMsmGemCpuPrep)})for(unsigned off=0;off<16;off++)for(size_t size=0;size<=128;size++){
  struct Args{const void*structureInput;} x{buf+off},*args=&x;
  union Payload{msm_gem_cpu_prep cpuPrep;msm_wait_fence waitFence;unsigned char bytes[128];} r,expected{};
  memset(&r,0xa5,sizeof(r));memcpy(&expected,buf+off,size);
''' +blk(g,'\tif (selector == kMsmWaitFence && size == sizeof(r.waitFence))','\n\tswitch (selector)')+r'''
  assert(!memcmp(&r,&expected,(selector==kMsmWaitFence&&size==32)||(selector!=1&&size==24)?size:128));
 }
 printf("payload 6192 cases OK\n");
 std::atomic<int> pending{8};std::vector<std::thread> writers;
 uint64_t sum=0,sh=0,re=0,both=0;
 auto tick=[&](){auto x=takeDeadlineSnapshot();sum+=x.total;sh+=x.shortCount;re+=x.retries;both+=x.shortRetries;
 assert(x.total>=x.retries&&x.shortCount>=x.shortRetries&&x.retries>=x.shortRetries&&x.total-x.retries>=x.shortCount-x.shortRetries);};
 for(unsigned j=0;j<8;j++)writers.emplace_back([&,j]{for(unsigned i=0;i<200000;i++)countDeadlineMiss((i+j)&1?500:501,(i+j)&2);--pending;});
 while(pending){tick();std::this_thread::yield();}for(auto &x:writers)x.join();tick();writers.clear();
 assert(sum==1600000&&sh==800000&&re==800000&&both==400000);
 printf("atomic snapshots: %lu expired, short=%lu retries=%lu intersection=%lu OK\n",sum,sh,re,both);
 now=100;observeStall(2,0);observeStall(3,1);
 now=99;observeStall(2,0);assert(!throttle);
 now=3000000099;observeStall(2,0);observeStall(3,1);assert(!throttle&&!reports);
 now=3000000100;
 for(unsigned j=0;j<8;j++)writers.emplace_back([&,j]{for(int i=0;i<1000;i++)observeStall(2+(j&1),j&1);});
 for(auto &x:writers)x.join();writers.clear();
 assert(reports==2&&throttle==8000);observeStall(4,0);now+=3000000000ULL;finished=true;observeStall(4,0);assert(reports==2);finished=false;
 now=9000000000ULL;
 for(unsigned j=0;j<8;j++)writers.emplace_back([&,j]{for(unsigned i=0;i<50000;i++){now+=100;observeStall(20+2*i+j,j&1);}});
 for(auto &x:writers)x.join();assert(reports==2);
 printf("watchdog clock reversal, 2 rings, 8000 simultaneous stale polls, completed ticket, 400000 rotating polls OK\n");
 sim=true;uint64_t checks[2]={};unsigned cases=0;
 for(auto spin:{0,5,120})for(bool park:{true,false})for(bool retry:{true,false})for(unsigned timeout:{0,1,6,11,50,100,500})for(unsigned done:{0,100,500,7000,10000,21000,100000,999999})for(unsigned cut:{0,100,200,300,2000,12500,999999}){
  gGPUWaitSpinUs=spin;gGPURetryPark=park;finishAt=done;disabledAt=cut;
  bool result[2];unsigned arms[2],sleep[2];uint64_t end[2];
  for(unsigned i=0;i<2;i++){
   now=0;activeReads=armed=delays=0;
   result[i]=(i?newWait:refWait)(3,timeout,retry);end[i]=now;arms[i]=armed;sleep[i]=delays;checks[i]+=activeReads;
  }
  assert(result[0]==result[1]&&arms[0]==arms[1]&&sleep[0]==sleep[1]);
  if(end[0]!=end[1])fprintf(stderr,"spin %d park %d retry %d timeout %u done %u cut %u %lu %lu\n",spin,park,retry,timeout,done,cut,end[0],end[1]);assert(end[0]==end[1]);assert(checks[0]==checks[1]);++cases;
 }
 printf("IRQ %u cases identical completion, arm, delay, time. active queries %lu -> %lu\n",cases,checks[0],checks[1]);
}
'''
(w/'test80.cpp').write_text(t)
subprocess.run(['g++','-std=c++20','-pthread','-no-pie','-O2','-fsanitize=address,undefined','-fno-sanitize-recover=all','test80.cpp','-o','test80'],check=True)
subprocess.run(['./test80'],check=True)