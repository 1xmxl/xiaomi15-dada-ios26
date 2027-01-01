#include <cassert>
#include <cstdint>
#include <cstring>
#include <cstdio>

using thread_call_param_t=void*;
using io_user_reference_t=uint64_t;
using mach_port_t=void*;
using OSAsyncReference64=void*[8];
using IOReturn=int;
enum {kFBNotifyVSync=0,kIOReturnSuccess=0,kIOUserNotifyOptionCanDrop=1,kFBMethodSupportedFrameInfo=2};
#define MACH_PORT_NULL nullptr
static int lock,oldRight,newRight;
static unsigned rights, releases, deliveries, arms;
static bool invalid, replacePort;
static void IOLockLock(int *l){assert(!*l); *l=1;}
static void IOLockUnlock(int *l){assert(*l); *l=0;}
static mach_port_t ipc_port_copy_send_mqueue(mach_port_t p){
    assert(lock && p==&oldRight);
    if(invalid)return (mach_port_t)~(uintptr_t)0;
    ++rights;
    return p;
}
static void setAsyncReference64(OSAsyncReference64 ref,mach_port_t p,int cb,int,int){
    assert(lock && cb && p==&oldRight && rights==2);
    ref[0]=p;
}
static void ipc_port_release_send(mach_port_t p){assert(!lock && p==&oldRight && rights);--rights;++releases;}
static bool gVSyncTrace;
static uint64_t mach_absolute_time(){return 0;}
static bool traceTouch(uint64_t){return false;}
static uint64_t micros(uint64_t x){return x;}
template<class... T> static void redwood_tl(T...){assert(false);}
static mach_port_t portNow;
static uint64_t expected;
static int sendAsyncResult64WithOptions(OSAsyncReference64 ref,int,io_user_reference_t *a,int n,int){
    assert(!lock && n==6);
    if(replacePort){portNow=&newRight;ipc_port_release_send(&oldRight);}
    assert(rights && ref[0]==&oldRight);
    assert((a[0] | a[1]<<32)==expected && a[0]==a[2] && a[1]==a[3]);
    ++deliveries;
    return replacePort ? -1 : 0;
}
struct IOMobileFramebufferUserClient {
    int *fLock=&lock,fCallbacks[1]={1},fTask=0,fRefcons[1]={0};
    mach_port_t *fPorts=&portNow;
    uint64_t fVSyncTime=0,fVSyncLastSent=0,fVSyncCount=0;
    bool fClosed=false,fVSyncRunning=true;
    void armVSync(){assert(lock);++arms;fVSyncTime+=160000;}
    void vsync(uint64_t);
    static void vsyncFired(thread_call_param_t,thread_call_param_t);
};
#include "callback.inc"
struct Call {unsigned scalarOutputCount;char *structureOutput;unsigned structureOutputSize;};
struct Owner {bool fScan, fRetireStarted;};
static size_t strlcpy(char *d,const char *s,size_t n){
    if(n){size_t k=strlen(s)<n-1?strlen(s):n-1;memcpy(d,s,k);d[k]=0;}
    return strlen(s);
}
static int info(int which,bool gDadaFrameInfo,Owner *fOwner,bool gFBClientsLock,Call *args,uint64_t *out){
    switch(which){
#include "info.inc"
    default:return -1;
    }
}
static bool gGPUReported, recover, gpuPublishing;
static unsigned attempts, reports;
static uint32_t first, retry, fLastFence;
struct Surface {uint32_t drawn,drawnOn[2];};
struct gpu_buffer {uint32_t fence;Surface *surface;};
static Surface surface;
static gpu_buffer b0={0,&surface};
static gpu_buffer *buffer(int h){return h==1?&b0:nullptr;}
static void dada_gpu_next_ring(int){}
static uint32_t redwood_gpu_submit(int,int,int){assert(gpuPublishing);return attempts++?retry:first;}
static void redwood_gpu_report(const char *){++reports;}
static bool redwood_gpu_recover(){return recover;}
static bool rings;
static bool dada_gpu_rings(){return rings;}
static void submit(){
    struct Req {uint32_t fence,nr_bos;} req{0,2},*request=&req;
    struct BO {int handle;} bos[]={{1},{0}};
    bool fYields=false;
    int addresses=0,words=0,count=0;
#include "retry.inc"
    assert(!gpuPublishing);
}
int main(){
    for(unsigned mode=0;mode<32;++mode){
        IOMobileFramebufferUserClient c;
        portNow=&oldRight;rights=1;arms=deliveries=releases=0;
        c.fClosed=mode&1;c.fCallbacks[0]=!(mode&2);
        if(mode&4)portNow=nullptr;
        invalid=mode&8;replacePort=mode&16;
        expected=c.fVSyncTime=0xabc12345678ULL;
        auto fire=[&](uint64_t t){c.vsyncFired(&c,(void*)(uintptr_t)t);assert(!lock);};
        fire(expected-160000);fire(expected+160000);
        assert(!arms && !deliveries && !c.fVSyncCount && c.fVSyncRunning);
        fire(expected);
        bool running=!(mode&7), sent=running&&!invalid;
        assert(c.fVSyncRunning==running && arms==running && deliveries==sent);
        assert(rights==unsigned(!(sent&&replacePort)) && releases==unsigned(sent)*(1+unsigned(replacePort)));
        fire(expected);
        assert(arms==running && deliveries==sent);
    }
    for(unsigned flags=0;flags<32;++flags)for(unsigned n=0;n<4;++n){
        char name[40];memset(name,0xee,sizeof name);
        uint64_t out[3]={7,7,7}; Call args{n,name,sizeof name};
        Owner owner{bool(flags&4),bool(flags&8)};
        assert(!info(2,flags&1,flags&2?&owner:nullptr,flags&16,&args,out));
        bool supported=flags==31;
        assert(args.scalarOutputCount==(n?1+unsigned(supported&&n>=2):0));
        assert(out[0]==(n?unsigned(supported):7) && out[1]==(args.scalarOutputCount==2?0:7) && out[2]==7);
        assert(!strcmp(name,supported?"Presentation_time":""));
    }
    for(unsigned i=0;i<64;++i){
        first=i&1?70:0;retry=i&2?73:0;recover=i&4;gGPUReported=i&8;rings=i&16;
        fLastFence=12;attempts=reports=0;b0.fence=12;surface={12,{12,9}};
        bool failed=!first && !gGPUReported;
        bool again=failed&&recover;
        unsigned want=first?first:again&&retry?retry:12;
        submit();
        assert(attempts==1+unsigned(again) && reports==unsigned(failed));
        assert(fLastFence==want && b0.fence==want && surface.drawn==want);
        assert(surface.drawnOn[0]==(rings && want==70?70:12));
        assert(surface.drawnOn[1]==(rings && want==73?73:9));
    }
    puts("PASS stale timers, replaced ports, FrameInfo shape, failed and recovered GPU submits");
}
