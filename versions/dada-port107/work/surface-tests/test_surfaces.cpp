// Hardware-free import, handle reuse and lifetime checks. Run from surface-tests/.
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include <functional>
#include <utility>
#include <random>
using vm_size_t=uint64_t;
using IOPhysicalAddress=uint64_t;
using addr64_t=uint64_t;
using IOByteCount=uint64_t;
using IOReturn=int;
constexpr int kIOReturnSuccess=0,kIOReturnNoMemory=1,kIOReturnNotFound=2;
constexpr int PAGE_SIZE=16384,kIODirectionInOut=0,kIOMemoryKernelUserShared=0,kIOMapWriteCombineCache=0;
constexpr int MSM_BO_GPU_READONLY=1,kIOMemoryMapperNone=0,kernel_task=0,gGPULock=1;
static bool held,failAlloc,failMap,needReclaim,done=true,gGPUCached,gGPUClientSnapshot=true;
static unsigned calls,live,addresses;
static std::function<void()> onAlloc,onReclaim,onWait;
static void once(std::function<void()>&f){auto call=std::exchange(f,{}); if(call)call();}
static void IOLockLock(int){assert(!held);held=true;}
static void IOLockUnlock(int){assert(held);held=false;}
static uint64_t round_page_64(uint64_t n){return (n+PAGE_SIZE-1)&~uint64_t(PAGE_SIZE-1);}
static uint64_t nowTicks;
static uint64_t mach_absolute_time(){return ++nowTicks;}
#define IOLog(...) ((void)0)
#define redwood_tl(...) ((void)0)
#define OSSafeReleaseNULL(p) do{if(p){(p)->release();(p)=nullptr;}}while(0)
struct IOMemoryDescriptor {
    unsigned refs=1;
    uint64_t len;
    explicit IOMemoryDescriptor(uint64_t n):len(n){++live;}
    virtual ~IOMemoryDescriptor(){assert(refs==0);--live;}
    void retain(){assert(refs);++refs;}
    void release(){assert(refs);if(!--refs)delete this;}
    uint64_t getLength()const{return len;}
    uint64_t getPhysicalSegment(uint64_t at,uint64_t *got,int){
        assert(at<len); *got=len-at;return 0x100000+at;
    }
    static IOMemoryDescriptor* withPhysicalAddress(uint64_t,uint64_t n,int){
        assert(!held);++calls; once(onAlloc);return failAlloc?nullptr:new IOMemoryDescriptor(n);
    }
};
struct IOSubMemoryDescriptor {
    static IOMemoryDescriptor* withSubRange(IOMemoryDescriptor*m,int from,uint64_t n,int){
        assert(m && n+from<=m->len);return IOMemoryDescriptor::withPhysicalAddress(0,n,0);
    }
};
struct IOBufferMemoryDescriptor: IOMemoryDescriptor {
    std::vector<uint8_t> bytes;
    explicit IOBufferMemoryDescriptor(uint64_t n):IOMemoryDescriptor(n),bytes(n){}
    void *getBytesNoCopy(){return bytes.data();}
    static IOBufferMemoryDescriptor*inTaskWithOptions(int,int,uint64_t n,int){
        assert(!held);++calls;once(onAlloc);return failAlloc?nullptr:new IOBufferMemoryDescriptor(n);
    }
};
using IOMemoryMap=IOMemoryDescriptor;
static uint8_t pixels[2*PAGE_SIZE];
struct MiniIOSurface {
    uint32_t drawn=0,drawnOn[2]={};
    uint32_t sid=0,refs=0,seed=1,snapshotSeed=1;
    struct {uint32_t allocSize=PAGE_SIZE,offset=0,bytesPerRow=256,width=64,height=64,pixelFormat=1,planeCount=1;}info;
    IOMemoryDescriptor *client=nullptr,*splashMem=nullptr,*memory=nullptr;
    IOBufferMemoryDescriptor *snapshot=nullptr;
    uint64_t clientAddress=0x200005,splashBytes=3*PAGE_SIZE,splashPa=0x100000;
    uint8_t *kpixels=pixels,*kbase=pixels;
    MiniIOSurface *shared(){return this;}
};
static MiniIOSurface surfaces[16384];
static MiniIOSurface*MiniIOSurfaceCopy(uint32_t id){
    if(!id || id>=16384 || !surfaces[id].sid)return nullptr;
    auto *s=&surfaces[id];++s->refs;return s;
}
static void MiniIOSurfaceDrop(MiniIOSurface*s){assert(s && s->refs);--s->refs;}
#include "finished.inc"
struct {uint64_t taking=0,surfaces=0;}gGPUStat;
static bool redwood_gpu_ready(){return true;}
static bool hakios_dada_gpu_ready(){return true;}
static bool dada_gpu_iocoher_ready(){return true;}
static bool redwood_bo_is_coherent_w54(uint32_t,bool){return false;}
static uint32_t completed;
static bool rings;
static uint32_t retired[2];
static bool redwood_gpu_done(uint32_t f){
    if(done || !f)return true;
    if(rings)return int32_t(retired[f&1]-f)>=0;
    return completed && f==completed;
}
static bool dada_gpu_rings(){return rings;}
static unsigned waits;
static uint64_t remaining;
static bool gpuWaitLockFree(uint32_t f,uint64_t us){
    assert(!held);
    if (!us) return redwood_gpu_done(f);
    assert(us<remaining);
    remaining=us;++waits;completed=f;
    if(rings)retired[f&1]=f;
    once(onWait);
    return true;
}
#define GPU_PATIENCE_MS 5000
#define NSEC_PER_USEC 1000
#define MIN(a,b) ((a)<(b)?(a):(b))
static void absolutetime_to_nanoseconds(uint64_t t,uint64_t *ns){*ns=t*1000;}
#define gGPULock (&::gGPULock)
static std::function<void()> onPublish;
static void IOLockLock(const int *p){once(onPublish);IOLockLock(*p);}
static void IOLockUnlock(const int *p){IOLockUnlock(*p);}
#include "wait.inc"
#undef gGPULock
static unsigned syncUnmaps, deferredUnmaps;
static void redwood_gpu_unmap(uint64_t,uint64_t){++syncUnmaps;}
static void redwood_gpu_address_free(uint64_t a,uint64_t){assert(a&&addresses);--addresses;}
static uint64_t redwood_gpu_address(uint64_t){assert(held);if(std::exchange(needReclaim,false))return 0;++addresses;return 0x100000;}
static bool dada_gpu_map_range_ex(uint64_t,uint64_t,uint64_t,bool,bool){return !failMap;}
static bool dada_gpu_map_ex(uint64_t,uint64_t,bool,bool){return !failMap;}
static bool redwood_gpu_map(uint64_t,uint64_t,bool){return !failMap;}
static void redwood_gpu_mapped(){}
static bool gpuWait(uint32_t,int){IOLockUnlock(gGPULock);once(onWait);IOLockLock(gGPULock);return true;}
static bool gpuZeroPoolStage(gpu_zpool_batch*,IOMemoryDescriptor*,uint64_t,uint32_t){return false;}
#include "types.inc"
static_assert(sizeof(gpu_buffer)==80, "per-handle footprint changed");
struct RedwoodGPUUserClient {
    gpu_buffer table[GPU_BUFFERS]{},*fBuffers=table;
    gpu_left fLeft[GPU_LEFT]{};
    uint32_t fLeftCount=0,fNextBuffer=0,fBufferCount=0;
    uint64_t fBufferBytes=0;
    bool fClosed=false,fCamera=false;
    uint64_t fKeptBytes=0;
    struct gpu_kept { IOMemoryDescriptor *memory; uint64_t address,size,since; uint32_t flags=0; };
    void dropKeptDeferred(gpu_kept*,gpu_zpool_batch*);
    gpu_kept fKept[96]{};
    static void trimIdle();
    uint16_t fSurfaceHeads[GPU_SURFACE_BUCKETS]{};
    bool keep(IOMemoryDescriptor*,uint8_t*,uint64_t,uint64_t,uint32_t,gpu_zpool_batch*){return false;}
    uint64_t reclaimSpace(uint64_t n){IOLockUnlock(gGPULock);once(onReclaim);IOLockLock(gGPULock);return redwood_gpu_address(n);}
    gpu_buffer* findSurface(MiniIOSurface*,uint32_t*);
    void unlinkSurface(gpu_buffer*);
    void freeBuffer(gpu_buffer*,gpu_zpool_batch* = nullptr);
    void reap(gpu_zpool_batch* = nullptr);
    gpu_buffer* newBuffer(IOMemoryDescriptor*,uint64_t,uint64_t,uint32_t,uint32_t*,uint64_t,uint64_t,MiniIOSurface*);
    int surfaceBuffer(redwood_surface*);
    void release(uint32_t handle){
        assert(handle && handle<=GPU_BUFFERS && table[handle-1].memory);
        gpu_zpool_batch batch={};
        IOLockLock(gGPULock);freeBuffer(&table[handle-1], &batch);IOLockUnlock(gGPULock);
        gpuDrainFinished(&batch);
    }
    redwood_surface import(uint32_t sid,int expected=0,bool describe=false){
        redwood_surface r{};r.surface=sid;r.handle=describe?kRedwoodDescribe:0;
        assert(surfaceBuffer(&r)==expected && !held);
        if(!expected)assert(describe ? r.handle==0 : r.handle>0 && table[r.handle-1].surface==&surfaces[sid]);
        return r;
    }
    bool submit(uint32_t handle){
        auto *b=&table[handle-1];uint64_t began=mach_absolute_time(),again=10;
        do{
#include "submit.inc"
            return true;
        }while(false);
        return false;
    }
};
#include "methods.inc"
static RedwoodGPUUserClient a,b;
static bool streaming, busyLock;
static unsigned flushes;
static bool IOLockTryLock(int l){if (busyLock) return false; IOLockLock(l); return true;}
static void dada_gpu_tlb_flush(){assert(held); ++flushes;}
static void dada_gpu_unmap_deferred(uint64_t addr,uint64_t size){assert(held && addr && size);++deferredUnmaps;}
static bool hakios_dada_camera_streaming(){return streaming;}
static void nanoseconds_to_absolutetime(uint64_t t,uint64_t *out){*out=t;}
constexpr int GPU_CLIENTS=2, GPU_KEPT=96, GPU_KEPT_SECONDS=120;
constexpr uint64_t NSEC_PER_SEC=1000000000ull;
static RedwoodGPUUserClient *gGPUClients[]={&a,&b};
#include "trim.inc"
static void testUnmapOrder(){
    gpu_zpool_batch batch{};
    unsigned sync=syncUnmaps, deferred=deferredUnmaps;
    IOLockLock(gGPULock);
    for(unsigned i=0;i<GPU_ZPOOL_BATCH_MAX+2;i++){
        auto &k=a.fKept[0];
        k={new IOMemoryDescriptor(4096),4096ull*(i+1),4096,1};
        a.fKeptBytes+=4096;++addresses;
        a.dropKeptDeferred(&k, i ? &batch : nullptr);
        assert(!k.memory && !a.fKeptBytes && !addresses);
        assert(live==batch.nfinished);
    }
    assert(deferredUnmaps-deferred==GPU_ZPOOL_BATCH_MAX && syncUnmaps-sync==2);
    dada_gpu_tlb_flush();
    IOLockUnlock(gGPULock);
    gpuDrainFinished(&batch);
    assert(!live && !held);
}
static void testIdle(){
    a.fCamera=true;
    for (unsigned i=0;i<65;++i){
        a.fKept[i]={new IOMemoryDescriptor(4096),4096ull*(i+1),4096,1};
        a.fKeptBytes+=4096;++addresses;
    }
    b.fKept[0]={new IOMemoryDescriptor(4096),4096*66,4096,1};
    b.fKeptBytes=4096;++addresses;
    streaming=true;a.trimIdle();assert(!flushes && live==66);
    streaming=false;busyLock=true;a.trimIdle();assert(!flushes && live==66);
    busyLock=false;a.trimIdle();assert(flushes==1 && live==2 && a.fKeptBytes==4096 && !held);
    a.trimIdle();assert(flushes==2 && live==1 && !a.fKeptBytes && b.fKeptBytes==4096);
    b.fCamera=true;b.fClosed=true;a.trimIdle();assert(live==1);
    b.fClosed=false;a.trimIdle();assert(!live && !addresses && !held && flushes==3);
    a.fCamera=b.fCamera=false;
    b.fKept[0]={new IOMemoryDescriptor(4096),4096,4096,50};
    b.fKeptBytes=4096;++addresses;
    nowTicks=50+120000000000ull-2;
    b.trimIdle(); assert(live==1);
    b.trimIdle(); assert(live==1);
    b.trimIdle(); assert(!live && !b.fKeptBytes && !addresses && !held);
    puts("OK: cache retention at 120 seconds, expiry at +1 tick, idle camera, busy lock, batch limit");
}
int main(){
    testIdle();
    testUnmapOrder();
    MiniIOSurface screen;
    uint32_t shown=99;
    auto ready=[&](uint64_t ms){return MiniIOSurfaceDrawn(&screen,ms,shown);};
    assert(ready(0) && shown==0);
    screen.drawn=6;done=false;remaining=1001;
    assert(!ready(0)&&!waits && shown==0);
    onWait=[&](){screen.drawn=7;};
    assert(ready(1)&&waits==2&&completed==7&&shown==7);
    assert(ready(0)&&waits==2);
    screen.drawn=0;gpuPublishing=true;remaining=1001;
    onPublish=[&](){screen.drawn=8;gpuPublishing=false;};
    assert(ready(1)&&waits==3&&completed==8&&!held&&shown==8);
    rings=true;screen.drawnOn[0]=8;screen.drawn=screen.drawnOn[1]=9;
    remaining=1001;
    onWait=[&](){screen.drawn=screen.drawnOn[0]=10;};
    assert(ready(1));
    assert(retired[0]==10 && retired[1]==9 && waits==6 && !held && shown==10);
    assert(ready(0)&&waits==6);
    remaining=1001;
    screen.drawn=screen.drawnOn[1]=11;
    onWait=[&](){screen.drawn=screen.drawnOn[1]=13;nowTicks+=1000;};
    assert(!ready(1)&&waits==7&&shown==10&&!held);
    assert(!ready(0)&&shown==10);
    remaining=1001;
    assert(ready(1)&&shown==13&&waits==8);
    const uint32_t wrap[]={0xfffffffdU,0xffffffffU,0,1,1,3,0xffffffffU};
    assert(redwood_newest_ring_fence(wrap,7)==3);
    puts("OK: concurrent submission, bounded dual-ring wait, completed generation, ticket wrap");
    rings=false;done=true;completed=0;
    gpu_zpool_batch batch={};
    IOLockLock(gGPULock);
    for(unsigned i=0;i<GPU_ZPOOL_BATCH_MAX+1;i++){
        ++screen.refs;
        gpuFinishLater(&batch,new IOMemoryDescriptor(1),new IOMemoryDescriptor(1),&screen);
    }
    assert(screen.refs==GPU_ZPOOL_BATCH_MAX && live==2*GPU_ZPOOL_BATCH_MAX);
    IOLockUnlock(gGPULock);
    gpuDrainFinished(&batch);gpuDrainFinished(&batch);
    assert(!batch.nfinished&&!screen.refs&&!live);
    auto *backing=new IOMemoryDescriptor(2*PAGE_SIZE);
    for(uint32_t i=1;i<16384;i++){surfaces[i].sid=i;surfaces[i].memory=backing;}
    auto &s=surfaces[1];
    a.import(0,kIOReturnNotFound);
    s.info.allocSize=0;a.import(1,kIOReturnNoMemory);s.info.allocSize=PAGE_SIZE;
    assert(a.import(1,0,true).size==3*PAGE_SIZE && calls==0);
    failAlloc=true;a.import(1,kIOReturnNoMemory);failAlloc=false;
    failMap=true;a.import(1,kIOReturnNoMemory);failMap=false;
    assert(s.refs==0 && !addresses && live==1);
    // A competing import wins while the descriptor is created, or while VA is reclaimed.
    for(int mode=0;mode<2;mode++){
        uint32_t winner=0;
        (mode?onReclaim:onAlloc)=[&](){winner=a.import(1).handle;};
        needReclaim=mode;
        assert(a.import(1).handle==winner && winner && a.fBufferCount==1 && s.refs==1 && addresses==1);
        unsigned allocated=calls;
        assert(a.import(1).handle==winner && calls==allocated);
        auto other=b.import(1);assert(s.refs==2);b.release(other.handle);
        a.release(winner);assert(s.refs==0 && live==1 && addresses==0);
    }
    onAlloc=[](){a.fClosed=true;};a.import(1,kIOReturnNoMemory);a.fClosed=false;
    s.splashMem=backing;
    s.splashBytes=PAGE_SIZE;a.import(1,kIOReturnNoMemory);s.splashBytes=3*PAGE_SIZE;
    auto r=a.import(1);assert(!a.table[r.handle-1].kernel);a.release(r.handle);s.splashMem=nullptr;
    s.client=backing;gGPUClientSnapshot=false;
    r=a.import(1);assert(r.offset==5 && r.size==3*PAGE_SIZE);a.release(r.handle);
    gGPUClientSnapshot=true;
    for(bool shared:{true,false}){
        if(shared)s.snapshot=new IOBufferMemoryDescriptor(3*PAGE_SIZE);
        pixels[0]=42;++s.seed;
        r=a.import(1);auto &slot=a.table[r.handle-1];assert(slot.kernel[0]==42);
        a.submit(r.handle);pixels[0]=73;assert(!a.submit(r.handle)&&slot.kernel[0]==42);
        ++s.seed;assert(a.submit(r.handle)&&slot.kernel[0]==73);
        a.release(r.handle);OSSafeReleaseNULL(s.snapshot);
    }
    s.client=nullptr;
    // Fill the delayed queue. A waiter drops the lock; its old slot can already be reused.
    done=false;
    for(unsigned i=1;i<=GPU_LEFT;i++){
        auto x=a.import(i);a.table[x.handle-1].fence=1;a.release(x.handle);
    }
    assert(a.fLeftCount==GPU_LEFT && a.fBufferCount==0);
    auto old=a.import(1);a.table[old.handle-1].fence=2;
    onWait=[&](){a.fNextBuffer=old.handle-1;assert(a.import(1).handle==old.handle);};
    a.release(old.handle);assert(a.fBufferCount==1 && a.table[old.handle-1].memory);
    done=true;IOLockLock(gGPULock);a.reap(&batch);IOLockUnlock(gGPULock);
    assert(batch.nfinished==GPU_ZPOOL_BATCH_MAX && !a.fLeftCount);
    gpuDrainFinished(&batch);a.release(old.handle);
    assert(!a.fLeftCount && live==1 && !addresses);
    // Compare against a direct table for collisions, full capacity and arbitrary release order.
    std::vector<uint32_t> handles(GPU_BUFFERS+1);
    for(unsigned i=1;i<=GPU_BUFFERS;i++)handles[i]=a.import(i).handle;
    a.import(GPU_BUFFERS+1,kIOReturnNoMemory);
    std::mt19937 gen(105);
    for(unsigned i=0;i<65536;i++){
        uint32_t id=1+gen()%GPU_BUFFERS;
        if(handles[id] && (gen()&1)){a.release(handles[id]);handles[id]=0;}
        else{
            auto h=a.import(id).handle;
            assert(!handles[id] || handles[id]==h);handles[id]=h;
        }
    }
    for(auto h:handles)if(h)a.release(h);
    for(auto h:a.fSurfaceHeads)assert(h==0);
    for(auto &surface:surfaces)assert(!surface.refs);
    assert(!addresses && a.fBufferCount==0 && a.fBufferBytes==0 && backing->refs==1);
    backing->release();assert(live==0 && !held);
    puts("OK: surface import, describe, racing imports, close, 64 delayed frees, snapshots, 8192 handles, 65536 mixed operations, no references left");
}

