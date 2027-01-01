// Linux host. Use the generated submit and presentation paths, faking only
// hardware completion, kernel locks and the timebase. No frame-rate inference.
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <random>
#include <thread>
using namespace std::chrono;
using namespace std::this_thread;
using Clock = steady_clock;
constexpr uint64_t NSEC_PER_USEC=1000, GPU_PATIENCE_MS=5000;
#define MIN(a,b) ((a)<(b)?(a):(b))
static std::mutex gpu;
static auto *gGPULock=&gpu;
static thread_local bool held;
static void IOLockLock(std::mutex *lock){assert(!held); lock->lock(); held=true;}
static void IOLockUnlock(std::mutex *lock){assert(held); held=false; lock->unlock();}
static uint64_t mach_absolute_time(){return duration_cast<nanoseconds>(Clock::now().time_since_epoch()).count();}
static void absolutetime_to_nanoseconds(uint64_t t,uint64_t *ns){*ns=t;}
static bool dada_gpu_rings(){return true;}
static bool redwood_gpu_ready(){return true;}
struct MiniIOSurface {uint32_t drawn=0,drawnOn[2]={};};
static MiniIOSurface frame;
static std::atomic<uint32_t> retired[2];
static bool redwood_gpu_done(uint32_t f){return !f || int32_t(retired[f&1].load()-f)>=0;}
static bool gpuWaitLockFree(uint32_t f, uint64_t us){
    assert(!held);
    auto end=Clock::now()+microseconds(us);
    while(!redwood_gpu_done(f)){
        if(Clock::now()>=end)return false;
        sleep_for(100us);
    }
    return true;
}
#include "surface-tests/wait.inc"

struct gpu_buffer {uint32_t fence=0; MiniIOSurface *surface=&frame;};
static gpu_buffer buf[2];
static unsigned ring;
static gpu_buffer *buffer(int){assert(held);return &buf[ring];}
static bool gGPUReported;
static void redwood_gpu_report(const char*){std::abort();}
static bool redwood_gpu_recover(){std::abort();}
static void dada_gpu_next_ring(unsigned r){assert(held);ring=r;}
static uint32_t ticket=0xfffffe00u;
static uint32_t redwood_gpu_submit(int,int,int){
    assert(held && __atomic_load_n(&gpuPublishing,__ATOMIC_ACQUIRE));
    ++ticket;
    if((ticket&1)!=ring)++ticket;
    if(!ticket)ticket=2;
    if((ticket & 63)<2)sleep_for(50us);
    return ticket;
}
struct Snapshot {uint32_t published, pair[2];};
static Snapshot history[4096];
static uint64_t submissions[2];
static void producer(bool fYields, Clock::time_point end){
    std::mt19937 random(107+fYields);
    uint32_t fLastFence=0;
    while(Clock::now()<end){
        struct Req {uint32_t fence,nr_bos;} req{0,1},*request=&req;
        struct BO {int handle;} bos[]={{1}};
        int addresses=0,words=0,count=0;
        IOLockLock(gGPULock);
#include "sync-tests/retry.inc"
        assert(!gpuPublishing && ring==unsigned(fYields) && fLastFence==ticket);
        assert(__atomic_load_n(&frame.drawn,__ATOMIC_ACQUIRE)==ticket && frame.drawnOn[ring]==ticket);
        history[ticket%4096]={ticket,{frame.drawnOn[0],frame.drawnOn[1]}};
        ++submissions[ring];
        IOLockUnlock(gGPULock);
        // Mix fast draws with the longer waits observed in the V106c samples.
        unsigned delay=200+random()%5200;
        if(random()%100==0)delay+=35000;
        sleep_for(microseconds(delay));
        retired[fYields].store(fLastFence);
        sleep_for(microseconds(1000+random()%(fYields?24500:8700)));
    }
}
int main(int argc,char **argv){
    const int duration=argc>1?std::atoi(argv[1]):5;
    assert(duration>0);
    retired[0]=ticket;retired[1]=ticket-1;
    const auto start=Clock::now(), end=start+seconds(duration);
    auto report=start;
    std::thread app(producer,true,end), desktop(producer,false,end);
    uint32_t shown=0;
    unsigned ready=0,expired=0;
    while(Clock::now()<end){
        auto next=Clock::now()+8333us;
        uint32_t before=shown;
        unsigned ms=(ready+expired)%32==0?0:((ready+expired)%4==0?3:500);
        bool ok=MiniIOSurfaceDrawn(&frame,ms,shown);
        assert(!held);
        if(ok){
            ++ready;
            // Record completion before taking the producer lock for history.
            uint32_t at[2]={retired[0].load(),retired[1].load()};
            std::lock_guard<std::mutex> lock(gpu);
            auto snap=history[shown%4096];
            assert(snap.published==shown);
            for(int r=0;r<2;++r)
                assert(!snap.pair[r] || int32_t(at[r]-snap.pair[r])>=0);
        }else{
            ++expired;
            assert(before==shown);
        }
        if(Clock::now()>=report){
            std::printf("%lld s ready=%u expired=%u\n",(long long)duration_cast<seconds>(Clock::now()-start).count(),ready,expired);
            std::fflush(stdout);
            report+=300s;
        }
        sleep_until(next);
    }
    app.join();desktop.join();
    assert(MiniIOSurfaceDrawn(&frame,0,shown) && shown==ticket);
    std::printf("PASS %d s compositor=%llu app=%llu ready=%u expired=%u\n",duration,
        (unsigned long long)submissions[0],(unsigned long long)submissions[1],ready,expired);
}
