from pathlib import Path
import subprocess,re
w=Path(__file__).resolve().parent
g=(w/'RedwoodGPU.cpp').read_text();f=(w/'MiniIOMobileFramebuffer.cpp').read_text()
def block(s,a,b):
 i=s.index(a);return s[i:s.index(b,i)]
gate=block(g,'static IOLock *gSplashGate','static uint32_t displayRechecks')
skip=block(f,'bool\nIOMobileFramebuffer::superseded','void\nIOMobileFramebuffer::show(').replace('IOMobileFramebuffer::','')
kick=block(f,'\t\tMiniIOSurface * held = NULL;', '\t\tfScanCopying += mach_absolute_time() - flipBegan;').replace('__asm__ volatile ("dsb sy" ::: "memory");','std::atomic_thread_fence(std::memory_order_seq_cst);')
submit=block(g,'if (splashMask) splashGates(splashMask, true);','\n\treap();')
assert submit.count('redwood_gpu_submit(')==2 and submit.count('splashGates(splashMask, false)')==1
assert submit.rindex('redwood_gpu_submit(')<submit.index('__atomic_store_n(&b->surface->drawn')<submit.index('splashGates(splashMask, false)')
assert not re.search(r'\b(return|goto|IOLockUnlock)\b',submit)
assert 'IOLockSleep' not in kick and 'wait_latch' not in kick
assert f.index('if (defer) { IOLockUnlock(fLock); return; }')<f.index('fShown[slot].drawn = observed[layer]')
def commit():
 return block(f,'\t/* An aborted swap','\tdrawn = mach_absolute_time();')
test=r'''#include <cassert>
#include <thread>
#include <mutex>
#include <cstdio>
#include <atomic>
#include <cstring>
#include <cstdint>
#include <array>
using IOLock=std::mutex;
IOLock all,locks[3],swaps,*gGPULock=&all,*fSwapLock=&swaps;
void IOLockLock(IOLock*l){l->lock();}
void IOLockUnlock(IOLock*l){l->unlock();}
bool IOLockTryLock(IOLock*l){return l->try_lock();}
struct MiniIOSurface{
 unsigned sid, drawn;int splashSlot;
 struct {unsigned width=1206,height=2622,bytesPerElement=4,planeCount=0,bytesPerRow=4864,pixelFormat=0;}info;
 uint8_t *pixels(){return (uint8_t*)this;}
};
'''+gate+r'''
enum{SWAP_QUEUE=2,SWAP_LAYERS=4,SHOWN_SLOTS=8,SWAP_LAYERS_SET=0x104,SWAP_LAYERS_CLEARED=0x108};
#define SWAP_DEST(n) (0xc4+16*(n))
uint32_t swapWord(const uint8_t*s,unsigned i){uint32_t n;memcpy(&n,s+i,4);return n;}
unsigned fWidth=1206,fHeight=2622,fSwapsWaiting=2,fSwapFirst=0,fShownNext=0;
uint8_t fSwap[2][0x110]={};uint32_t fEnqueuedDraw[2][4]={};
struct {unsigned sid,drawn,staleStreak;} fShown[SHOWN_SLOTS]={};
MiniIOSurface *fSwapSurfaces[2][4]={};
struct {MiniIOSurface*surface;} fRetained[4];
void recordShown(MiniIOSurface **surfaces,uint32_t *observed){
'''+commit()+r'''
}
int readiness=0;unsigned queries=0;
bool MiniIOSurfaceDrawn(MiniIOSurface *s,uint64_t time){
 assert(time==0);assert(fSwapLock->try_lock());fSwapLock->unlock();++queries;
 if(readiness==2) __atomic_add_fetch(&s->drawn,1,__ATOMIC_RELEASE);
 return readiness!=1;
}
'''+skip+r'''
MiniIOSurface item{1,9,0},other{2,12,1},*fScanLiveSurface;
unsigned fScanChangedBeforeKick,fGateBusy,fKickFailed,refs,uses,flips,masks,reported;
bool fGraphics=true,success;int kPEGraphicsMode;
struct Island{int h=1,y0=0,x0=0,w=2;} fIsland;
void fb_island_row_zc(Island*,int,uint32_t*,bool){++masks;}
static void PE_initialize_console(void*,int){}
MiniIOSurface *MiniIOSurfaceCopy(uint32_t sid){assert(sid==1);++refs;return &item;}
void MiniIOSurfaceDrop(MiniIOSurface*){assert(refs);refs--;}
void MiniIOSurfaceSetKernelUse(MiniIOSurface*,int n){uses+=n;}
bool hakios_dada_scanout_present_slot(int,unsigned,unsigned,unsigned){++flips;return success;}
void hakios_dada_scanout_report_slot(){++reported;}
bool attempt(MiniIOSurface*s,bool *defer,uint32_t prepared){
'''+kick+r'''
 return true;
}
int main(){
 for(int i=0;i<3;++i)gSplashGate[i]=&locks[i];
 unsigned n=0,skips=0;
 for(bool live:{false,true})for(bool change:{false,true})for(bool ok:{false,true})
 for(bool busy:{false,true})for(uint32_t t:{0u,1u,20u,0xfffffffeu,0xffffffffu}){
  refs=uses=flips=reported=masks=fGateBusy=fKickFailed=fScanChangedBeforeKick=0;
  item.drawn=change?t+2:t;fScanLiveSurface=live?&item:nullptr;
  success=ok;bool defer=false;
  std::atomic<int> phase{0};std::thread worker([&]{
   splashGates(busy?5:6,true);phase=1;while(phase==1)std::this_thread::yield();
   splashGates(busy?5:6,false);
  });
  while(!phase)std::this_thread::yield();
  bool result=attempt(&item,&defer,t);phase=2;worker.join();
  assert(result==(!change&&!busy&&ok)&&defer==!result);
  assert(refs==uses&&refs==(result&&!live));
  assert(masks==flips&&flips==(!change&&!busy)&&reported==result);
  assert(fScanChangedBeforeKick==(!busy&&change)&&fGateBusy==busy&&fKickFailed==(!change&&!busy&&!ok));++n;
 }
 for(int head=0;head<2;++head)for(int layer=0;layer<4;++layer)
 for(unsigned flags=0;flags<4096;++flags){
  fSwapFirst=head;fSwapsWaiting=(flags&1)?1:2;
  int next=1-head;auto put=[&](unsigned i,unsigned v){memcpy(fSwap[next]+i,&v,4);};
  fEnqueuedDraw[head][layer]=(flags&2)?0:42;
  fSwapSurfaces[next][layer]=(flags&4)?&item:&other;
  put(SWAP_LAYERS_SET,(flags&8)?15:1u<<layer);put(SWAP_LAYERS_CLEARED,(flags&16)?1:0);
  put(SWAP_DEST(layer)+4,(flags&32)?10:0);
  other.drawn=(flags&64)?0:44;
  fEnqueuedDraw[next][layer]=(flags&128)?32:44;
  fShown[0]={other.sid,(flags&256)?44u:18u,0};
  other.info.planeCount=(flags&512)?1:0;
  other.splashSlot=(flags&1024)?-1:1;
  other.info.width=(flags&2048)?1:fWidth;
  queries=0;bool got=superseded(layer,&item,42,42);assert(got==(flags==0));skips+=got;assert(queries==(flags==0));
  if(got){
   readiness=1;assert(!superseded(layer,&item,42,42));
   readiness=2;assert(!superseded(layer,&item,42,42));assert(other.drawn==45);
   other.drawn=44;readiness=0;
  }
  assert(superseded(layer,&item,46,40)==got);
  assert(!superseded(layer,&item,46,42)&&!superseded(layer,&item,42,40));
 }
 MiniIOSurface *surf[4]={&item};uint32_t stamp[4]={0xffffffff};
 fRetained[0].surface=&item;recordShown(surf,stamp);
 assert(fShown[0].sid==1&&fShown[0].drawn==0xffffffff);
 fRetained[0].surface=nullptr;stamp[0]=3;recordShown(surf,stamp);assert(fShown[0].drawn==0xffffffff);
 fRetained[0].surface=&item;recordShown(surf,stamp);assert(fShown[0].drawn==3&&fShownNext==1);
 // A render may enter before a display attempt, but never inside a held gate.
 item.drawn=0;std::atomic<bool> end{false};std::atomic<unsigned> done{0};unsigned held=0;
 std::thread producer([&]{
   for(unsigned i=1;i<=200000;i++){splashGates((i&7)|1,true);done=i;
    __atomic_store_n(&item.drawn,i,__ATOMIC_RELEASE);splashGates((i&7)|1,false);}
   end=true;
 });
 do{
  unsigned t=__atomic_load_n(&item.drawn,__ATOMIC_ACQUIRE);bool changed;
  auto p=MiniIOSurfaceBeginPresent(&item,t,&changed);
  if(p){assert(!changed&&t==done&&item.drawn==t);++held;IOLockUnlock(p);}
 }while(!end);
 producer.join();assert(done==200000);
 gSplashGate[0]=nullptr;bool changed=false;
 auto p=MiniIOSurfaceBeginPresent(&item,200000,&changed);assert(p==gGPULock);IOLockUnlock(p);
 printf("present: %u gate/ownership/mask/flip failure cases; %d queue decisions (%u repeated-frame suppressions); %u submits, %u concurrent validated reads; allocation fallback and commit checks passed\n",n,2*4*4096*4,skips,done.load(),held);
}
'''
(w/'guard80.cpp').write_text(test)
subprocess.run(['g++','-std=c++20','-pthread','-no-pie','-O2','-fsanitize=address,undefined','-fno-sanitize-recover=all','guard80.cpp','-o','guard80'],check=True)
subprocess.run(['./guard80'],check=True)
