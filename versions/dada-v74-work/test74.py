from pathlib import Path
import subprocess
w=Path(__file__).resolve().parent
g=(w/'RedwoodGPU.cpp').read_text()
d=(w/'hakios_dada_dpu.c').read_text()
f=(w/'MiniIOMobileFramebuffer.cpp').read_text()
def fn(src,key):
 a=src.index(key)
 return src[a:src.index('\n}',a)+2]
body=g[g.index('	static_assert(GPU_BUFFERS <='):g.index('	struct gpu_buffer * buffer(uint32_t handle);')]
src=r'''#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <thread>
#include <atomic>
#include <cstring>
#define GPU_BUFFERS 8192
struct MiniIOSurface { alignas(32) uint32_t sid; };
struct gpu_buffer {void *memory; MiniIOSurface *surface; uint16_t nextSurface;};
struct {uint64_t lookups, probes, hits;}gGPUStat;
struct Client {gpu_buffer fBuffers[GPU_BUFFERS];
'''+body+r'''
};
static Client client,other;
static MiniIOSurface pool[2*GPU_BUFFERS];
static uint64_t linear;
void check(MiniIOSurface *s){
 uint32_t h=99999,expected=99999;
 gpu_buffer *match=nullptr;
 for(unsigned i=0;i<GPU_BUFFERS;i++){
  linear++;
  if(client.fBuffers[i].memory && client.fBuffers[i].surface==s){expected=i+1;match=client.fBuffers+i;break;}
 }
 assert(client.findSurface(s,&h)==match && h==expected);
}
void insert(unsigned n,MiniIOSurface *s){
 auto b=client.fBuffers+n; assert(!b->memory);
 b->memory=s;client.indexSurface(b,s);
}
void erase(unsigned n){
 auto b=client.fBuffers+n;assert(b->memory);
 client.unindexSurface(b);*b={};
}
void indexTest(){
 std::mt19937 rng(74);
 for(unsigned i=0;i<GPU_BUFFERS;i++)insert(i,pool+i);
 for(unsigned i=0;i<GPU_BUFFERS;i++)check(pool+i);
 uint32_t handle=0;
 assert(!other.findSurface(pool,&handle) && !handle);
 for(unsigned round=0;round<150000;round++){
  unsigned i=rng()%GPU_BUFFERS;
  if(client.fBuffers[i].memory)erase(i);
  else insert(i,pool+i+(rng()&1)*GPU_BUFFERS);
  check(pool+i);check(pool+i+GPU_BUFFERS);
 }
 for(unsigned i=0;i<GPU_BUFFERS;i++)if(client.fBuffers[i].memory)erase(i);
 for(auto n:client.fSurfaceHeads)assert(n==0);
 printf("index: %llu reference lookups, %llu probes vs %llu linear checks; two clients isolated\n",
  (unsigned long long)gGPUStat.lookups-1,(unsigned long long)gGPUStat.probes,(unsigned long long)linear);
}
#define BUFFERS 3
#define BUFFERS_COPY 2
#define INTF(n) (n)
#define INTF_FRAME_COUNT 0
#define INTF_LINE_COUNT 1
#define say(...) ((void)0)
static unsigned scan_zc_cfg=1,frame,sleeps,edge;
static bool ack;
static bool flush_taken(uint32_t){return ack;}
static void IOSleep(int){if(++sleeps==edge) ++frame;}
static unsigned dpu(unsigned){return frame;}
static uint64_t mach_absolute_time(){return 0;}
static void absolutetime_to_nanoseconds(uint64_t n, uint64_t *out){*out=n;}
static struct {
 bool pending,ready,track_frame,on_panel,sample_latch;
 uint32_t zc_slots,zc_claimed,driver_slots,buffer_bytes,frame_before,intf,buffer_pa[3];
 uint64_t programmed_at,guards,guard_expired,waits_long,busy_panel;
 int shown;
 uint8_t *buffer[3];
}sc;
static void pipes_to_panel(){sc.on_panel=true;}
'''+'\n'.join(fn(d,k) for k in ('static bool\nreserve_driver_slot(', 'static bool\nawait_scanout_flush(', 'int\nhakios_dada_scanout_claim_slot(', 'void hakios_dada_scanout_release_slot(int slot)\n{','static bool\nreturn_to_panel('))+r'''
int claim(){return hakios_dada_scanout_claim_slot(1024,nullptr,nullptr,nullptr);}
void scanTest(){
 sc.ready=true;sc.zc_slots=3;sc.buffer_bytes=2048;sc.on_panel=true;sc.shown=-1;
 assert(reserve_driver_slot(2));assert(claim()==0);assert(claim()==1);assert(claim()==-1);
 sc.on_panel=false;sc.pending=true;sc.shown=0;ack=false;
 assert(!await_scanout_flush(1)&&sc.pending&&sc.zc_claimed==7&&claim()==-1);
 ack=true;sc.track_frame=true;sc.frame_before=frame=0xffffffff;edge=2;
 assert(await_scanout_flush(1)&&!sc.pending&&sc.driver_slots==0&&sc.zc_claimed==3&&sleeps==2&&frame==0);
 assert(claim()==2);assert(!return_to_panel(false)&&!sc.on_panel&&sc.busy_panel==1);
 hakios_dada_scanout_release_slot(2);
 ack=false;assert(!return_to_panel(false)&&sc.pending&&sc.driver_slots==4&&sc.zc_claimed==7);
 ack=true;assert(return_to_panel(false)&&!sc.pending&&sc.on_panel&&sc.driver_slots==4);
 hakios_dada_scanout_release_slot(0);hakios_dada_scanout_release_slot(1);
 assert(reserve_driver_slot(0));sc.pending=true;sc.on_panel=false;sc.shown=0;
 edge=99;sleeps=0;sc.track_frame=true;sc.frame_before=frame;
 assert(await_scanout_flush(1)&&sc.driver_slots==1&&sleeps==3&&sc.guard_expired==1);
 assert(claim()==1);assert(claim()==2);assert(claim()==-1);
 assert(!reserve_driver_slot(1));assert(!reserve_driver_slot(2));
 // For each mask of active surfaces, the first available slot must be disjoint from any driver's reservation.
 for(unsigned mask=0;mask<8;mask++)for(unsigned i=0;i<3;i++){
  sc.zc_claimed=mask;sc.driver_slots=0;
  assert(reserve_driver_slot(i)==!(mask&(1u<<i)));
  int s=claim();
  assert(s==-1 || (i!=(unsigned)s && !(mask&(1u<<s))));
 }
 for(unsigned n=0;n<2000;n++){
  sc.zc_claimed=3;sc.driver_slots=0;int sid=-1;
  std::thread competitor([&]{sid=claim();});
  bool ok=reserve_driver_slot(2);
  competitor.join();
  assert((ok&&sid==-1)||(!ok&&sid==2));
 }
 puts("scan: timeout, retry, wrap, stopped counter, slot masks and 2000 concurrent claims passed");
}
static int uses,drops;
#define THREAD_UNINT 0
#define redwood_tl(...) ((void)0)
static void IOLockLock(void*){}
static void IOLockUnlock(void*){}
static void IOLockSleep(void*,void*,int){assert(false);}
static void MiniIOSurfaceSetKernelUse(MiniIOSurface*,int v){uses+=v;}
static void MiniIOSurfaceDrop(MiniIOSurface*){drops++;}
static bool hakios_dada_scanout_wait_latch(uint32_t limit){return await_scanout_flush(limit);}
struct IOMobileFramebuffer{
 bool fRetireStarted;void *fRetireLock;uint64_t fRetireDoneGen,fRetireGen,fScanZcPipeWait;
 MiniIOSurface *fScanDeferred;unsigned fScanDeferredCount;
 bool drainScanRetire();
};
'''+fn(f,'bool\nIOMobileFramebuffer::drainScanRetire(')+r'''
int main(){
 indexTest();scanTest();
 for(bool async:{true,false}){
  IOMobileFramebuffer fb{};fb.fRetireStarted=async;fb.fRetireLock=&fb;
  fb.fScanDeferred=pool;sc.pending=true;ack=false;uses=1;drops=0;
  assert(!fb.drainScanRetire());assert(!fb.drainScanRetire());
  assert(fb.fScanDeferred==pool&&uses==1&&!drops);
  ack=true;assert(fb.drainScanRetire());assert(fb.drainScanRetire());
  assert(!fb.fScanDeferred&&!uses&&drops==1);
 }
 puts("retire: sync and async retry hold, single drop on recovery passed");
}
'''
(w/'test74.cpp').write_text(src)
subprocess.run(['g++','-O2','-std=c++17','-pthread','-fsanitize=undefined','-fno-sanitize-recover=all','test74.cpp','-o','test74'],cwd=w,check=True)
subprocess.run([str(w/'test74')],cwd=w,check=True,timeout=30)
