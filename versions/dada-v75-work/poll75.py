from pathlib import Path
f=Path('kernel75.py')
s=f.read_text()
idx=s.index("# The private copy")
s=s[:idx]+r"""# In the shipping driver a wait-any iteration probes with zero timeout,
# then retries one pending fence for up to 500 us. These two paths have
# different semantics. The statistics on a failed probe need no GPU lock.
change('static uint32_t told;\n\tuint64_t now;\n\n\tgGPUStat.over++;\n\tif (told < 4) {\n\t\ttold++;',r'''static uint32_t told;
	uint64_t now;

	__atomic_fetch_add(&asyncOver, 1u, __ATOMIC_RELAXED);
	if (__atomic_load_n(&told, __ATOMIC_RELAXED) < 4 &&
	    __atomic_fetch_add(&told, 1u, __ATOMIC_RELAXED) < 4) {''')
change('static uint32_t asyncWaits,','static uint32_t asyncOver, shortExpired, retryExpired;\nstatic uint32_t asyncWaits,')
for call in ('waitOver(&r.waitFence.timeout, r.waitFence.fence, gGPUFenceUptime);','waitOver(&r.cpuPrep.timeout, fences[0]);'):
 change('IOLockLock(gGPULock);\n\t\t\t\t\t'+call+'\n\t\t\t\t\tIOLockUnlock(gGPULock);',call)
change('if (patience_us) __atomic_fetch_add(&v73TimedOut, 1u, __ATOMIC_RELAXED);',r'''if (patience_us) {
					__atomic_fetch_add(&v73TimedOut, 1u, __ATOMIC_RELAXED);
					if (patience_us <= 500) __atomic_fetch_add(&shortExpired, 1u, __ATOMIC_RELAXED);
					if (retry) __atomic_fetch_add(&retryExpired, 1u, __ATOMIC_RELAXED);
				}''')
change('gGPUStat.waits += __atomic_exchange_n(&asyncWaits',r'''gGPUStat.over = __atomic_exchange_n(&asyncOver, 0u, __ATOMIC_RELAXED);
		gGPUStat.waits += __atomic_exchange_n(&asyncWaits''')
"""+s[idx:]
s=s.replace('		redwood_tl("v75 spans',r'''		redwood_tl("v75 polls us=%llu probe_expired=%u short_expired=%u retry_expired=%u\n",
		    v73At / 1000, gGPUStat.over, __atomic_exchange_n(&shortExpired, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&retryExpired, 0u, __ATOMIC_RELAXED));
		redwood_tl("v75 spans''')
s=s.replace("b'v75 spans us=',","b'v75 spans us=',b'v75 polls us=',")
s=s.replace(" 'waitProducer orders", " 'waitProducer orders")
f.write_text(s)
f=Path('test75.py')
s=f.read_text()
s+=r"""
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
"""
f.write_text(s)
