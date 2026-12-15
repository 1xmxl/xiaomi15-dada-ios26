#include <cstdint>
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
static void
waitOver(const struct msm_timespec * when, uint32_t fence, bool uptime = false)
{
	static uint32_t told;
	uint64_t now;

	__atomic_fetch_add(&asyncOver, 1u, __ATOMIC_RELAXED);
	if (__atomic_load_n(&told, __ATOMIC_RELAXED) < 4 &&
	    __atomic_fetch_add(&told, 1u, __ATOMIC_RELAXED) < 4) {
		absolutetime_to_nanoseconds(uptime ? mach_absolute_time() : mach_continuous_time(), &now);
		IOLog("RedwoodGPU: a wait for submission %u, which is not done, until %lld.%09lld s, asked for at %llu.%09llu s: "
		    "over before it began\n", fence, when->seconds, when->nanoseconds, now / NSEC_PER_SEC, now % NSEC_PER_SEC);
	}
}
static void
oldWaitOver(const struct msm_timespec * when, uint32_t fence, bool uptime = false)
{
	static uint32_t told;
	uint64_t now;

	gGPUStat.over++;
	if (told < 4) {
		told++;
		absolutetime_to_nanoseconds(uptime ? mach_absolute_time() : mach_continuous_time(), &now);
		IOLog("RedwoodGPU: a wait for submission %u, which is not done, until %lld.%09lld s, asked for at %llu.%09llu s: "
		    "over before it began\n", fence, when->seconds, when->nanoseconds, now / NSEC_PER_SEC, now % NSEC_PER_SEC);
	}
}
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
