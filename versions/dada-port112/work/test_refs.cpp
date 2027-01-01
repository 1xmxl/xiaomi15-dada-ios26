/* Stand-ins only for task mappings, notifications and the IOUserClient ABI. */
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>
enum {kIOReturnSuccess,kIOReturnBadArgument,kIOReturnNoMemory,kIOReturnNotFound};
enum {kIOMapAnywhere=1,kIOMapWriteCombineCache=2,MINISURF_TABLE_SIZE=4096};
using IOReturn=int; using OSAsyncReference64=int;
static std::mutex gSurfaceLock;
static thread_local bool locked;
static void lockSurfaceRefs(){assert(!locked);gSurfaceLock.lock();locked=true;}
static void IOLockUnlock(std::mutex &l){assert(locked);locked=false;l.unlock();}
static std::atomic<int> maps, released, waiting, lookups, known;
static std::atomic<bool> pauseMapping;
static bool failArray;
#define IONew(t,n) (failArray ? nullptr : new t[n])
#define IODelete(p,t,n) delete[] p
#define OSSafeReleaseNULL(p) do{if(p){(p)->release();(p)=nullptr;}}while(0)
struct IOMemoryMap {
    IOMemoryMap(){++maps;}
    void release(){assert(!locked);--maps;delete this;}
};
struct Memory {
    bool fail=false;
    IOMemoryMap *createMappingInTask(int,int,int){
        assert(!locked);
        if(pauseMapping){
            ++waiting;
            while(pauseMapping)std::this_thread::yield();
        }
        return fail?nullptr:new IOMemoryMap;
    }
} base,pixels,bad{true};
struct MiniIOSurface {
    uint32_t sid,holders;
    struct {uint32_t allocSize;bool prohibitUseCount=false;} info{64};
    uint32_t useCount[2]{};
    struct Shared {uint64_t useCount=0;} state;
    void *kbase=this;
    Shared *shared(){return &state;}
    MiniIOSurface *nextZero=nullptr;
    MiniIOSurface *useParent=nullptr;
    Memory *memory=&base,*splashMem=nullptr,*client=nullptr;
    int clientTask=2;
    void release(){assert(!locked && holders==0);++released;delete this;}
};
static MiniIOSurface *gSurfaceTable[MINISURF_TABLE_SIZE];
static uint32_t gSurfaceCount,gSurfaceBytes;
static MiniIOSurface *make(uint32_t sid){
    auto s=new MiniIOSurface{sid,1};
    lockSurfaceRefs();assert(!gSurfaceTable[sid]);gSurfaceTable[sid]=s;
    ++gSurfaceCount;gSurfaceBytes+=64;IOLockUnlock(gSurfaceLock);return s;
}
static void surfaceHold(MiniIOSurface *s){assert(locked && s->holders);s->holders++;}
static MiniIOSurface *gZeroHead,*gZeroTail;
static bool gSendingZeroUses;
static unsigned notifications,wakes;
using io_user_reference_t=uint64_t;
enum {kIOUserNotifyOptionCanDrop=1};
static void IOLockLock(std::mutex &){lockSurfaceRefs();}
static void IOLockWakeup(std::mutex &,bool *,bool){assert(locked && !gSendingZeroUses);++wakes;}
static void sendAsyncResult64WithOptions(int,int,uint64_t *payload,int n,int){
    assert(!locked && gSendingZeroUses && n==2 && payload[0]==0 && payload[1]);++notifications;
}
static void releaseAsyncReference64(int){assert(!locked);}
struct IOExternalMethodArguments {uint32_t scalarInputCount=1;uint64_t scalarInput[1]={1};bool badOutput=false;};
struct IOSurfaceRootUserClient;
#include "refs.inc"
static minisurf_notifier *gNotifiers;
struct IOSurfaceRootUserClient {
    int fTask=1;
    uint32_t fRefCount=0,fRefCapacity=0;
    uint16_t fSurfaceHint[128]={};
    bool fClosing=false;
    minisurf_client_ref *fRefs=nullptr;
    minisurf_client_ref *findRef(uint32_t,bool);
    minisurf_client_ref *attachRefLocked(MiniIOSurface *,IOMemoryMap *,IOMemoryMap *);
    IOReturn mapAndReturn(MiniIOSurface *,bool,IOExternalMethodArguments *);
    void dropRefDeferred(minisurf_client_ref *,IOMemoryMap **,IOMemoryMap **,MiniIOSurface **,unsigned *,unsigned);
    void closeSurfaceRefs();
    static void deliverZeroUses();
    IOReturn methodLookup(IOExternalMethodArguments *);
    IOReturn returnSurface(minisurf_client_ref *r,bool isKnown,IOExternalMethodArguments *a){
        assert(locked && r && r->surface && r->map);
        ++lookups;
        if(isKnown)++known;
        return a->badOutput?kIOReturnBadArgument:kIOReturnSuccess;
    }
    ~IOSurfaceRootUserClient(){assert(!fRefCount);delete[] fRefs;}
};
#include "methods.inc"
static void dropCreator(MiniIOSurface *s){
    MiniIOSurface *dead[4];unsigned n=0;
    lockSurfaceRefs();surfaceUnholdDeferred(s,dead,&n,4);IOLockUnlock(gSurfaceLock);
    for(unsigned i=0;i<n;i++)dead[i]->release();
}
static void clean(){assert(!locked && !gSurfaceBytes && !gSurfaceCount && !maps && !gNotifiers);}
int main(){
    for(unsigned failure=0;failure<8;failure++){
        IOSurfaceRootUserClient c;IOExternalMethodArguments args;
        auto s=make(1);
        if(failure==0)s->memory=&bad;
        if(failure==1)s->splashMem=&bad;
        if(failure==2)s->client=&bad;
        if(failure==3)s->splashMem=&pixels;
        args.badOutput=failure==3;
        failArray=failure==4;
        if(failure==5)c.closeSurfaceRefs();
        if(failure==6){s->client=&bad;s->clientTask=c.fTask;}
        if(failure==7)s->client=&pixels;
        int rc=c.mapAndReturn(s,false,&args);
        assert(rc==(failure>=6?kIOReturnSuccess:failure==3?kIOReturnBadArgument:kIOReturnNoMemory));
        assert(c.fRefCount==unsigned(failure>=6));
        c.closeSurfaceRefs();c.closeSurfaceRefs();clean();
    }
    for(unsigned n: {1u,15u,16u,17u,31u,32u,127u,2048u}){
        IOSurfaceRootUserClient c;IOExternalMethodArguments args;
        for(unsigned i=1;i<=n;i++){
            auto s=make(i);s->splashMem=&pixels;
            assert(c.mapAndReturn(s,false,&args)==kIOReturnSuccess);
        }
        assert(c.fRefCount==n && maps==int(2*n));
        lockSurfaceRefs();
        for(unsigned i=1;i<=n;i++)assert(c.findRef(i,false)==&c.fRefs[i-1]);
        c.fRefs[n-1].detached=true;
        assert(!c.findRef(n,false) && c.findRef(n,true)==&c.fRefs[n-1]);
        c.fRefs[n-1].detached=false;
        if(n>1){
            IOMemoryMap *m,*p;MiniIOSurface *dead[4];unsigned nd=0;
            c.dropRefDeferred(&c.fRefs[0],&m,&p,dead,&nd,4);
            assert(!c.findRef(1,false) && c.findRef(n,false)==&c.fRefs[0]);
            IOLockUnlock(gSurfaceLock);
            m->release();p->release();assert(nd==1);dead[0]->release();
        } else IOLockUnlock(gSurfaceLock);
        c.closeSurfaceRefs();clean();
    }
    for(unsigned mode=0;mode<4;mode++){
        IOSurfaceRootUserClient c;auto s=make(1);
        waiting=0;pauseMapping=true;known=0;lookups=0;
        std::vector<std::thread> threads;
        for(unsigned i=0;i<12;i++)threads.emplace_back([&]{
            IOExternalMethodArguments a;int r;
            if(mode&2){
                lockSurfaceRefs();surfaceHold(s);IOLockUnlock(gSurfaceLock);
                r=c.mapAndReturn(s,true,&a);
            }else r=c.methodLookup(&a);
            assert(r==((mode&1)?kIOReturnNoMemory:kIOReturnSuccess));
        });
        while(waiting!=12)std::this_thread::yield();
        dropCreator(s);
        if(mode&1)c.closeSurfaceRefs();
        pauseMapping=false;
        for(auto &t:threads)t.join();
        assert(c.fRefCount==unsigned(!(mode&1)) && maps==int(c.fRefCount));
        assert(known==(mode==2?11:0) && lookups==((mode&1)?0:12));
        c.closeSurfaceRefs();clean();
    }
    {
        IOSurfaceRootUserClient c,listener;
        IOExternalMethodArguments args;
        minisurf_notifier watcher{&listener,1,nullptr};
        gNotifiers=&watcher;
        for(unsigned i=1;i<=65;i++){
            auto s=make(i);assert(c.mapAndReturn(s,false,&args)==0);
            if(i%2==0){args.scalarInput[0]=i;assert(listener.methodLookup(&args)==0);}
            lockSurfaceRefs();c.findRef(i,false)->use[0]=1;changeSurfaceUse(s,0,1);
            assert(s->shared()->useCount==1);IOLockUnlock(gSurfaceLock);
        }
        c.closeSurfaceRefs();
        assert(!locked && !gSendingZeroUses && !gZeroHead && !gZeroTail);
        assert(wakes==5 && notifications==32 && gSurfaceCount==32);
        gNotifiers=nullptr;
        listener.closeSurfaceRefs();clean();
        MiniIOSurface *parent=nullptr;
        for(unsigned i=1;i<=128;i++){
            auto s=make(i);s->useParent=parent;parent=s;
        }
        gNotifiers=&watcher;
        lockSurfaceRefs();changeSurfaceUse(parent,1,1);changeSurfaceUse(parent,1,-1);
        assert(gZeroHead==parent && gZeroTail==gSurfaceTable[1]);
        --parent->holders;
        c.deliverZeroUses();assert(locked && !gSendingZeroUses && !gZeroHead && !gZeroTail);
        IOLockUnlock(gSurfaceLock);gNotifiers=nullptr;clean();
        printf("PASS zero-use notifications, mixed ownership, 128 related surfaces, wakes=%u, deliveries=%u\n",wakes,notifications);
    }
    printf("PASS mappings, allocation failure, 12 simultaneous lookups, late close, %d surfaces released outside lock\n",int(released));
}
