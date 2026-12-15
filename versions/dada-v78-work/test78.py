from pathlib import Path
import subprocess
w=Path(__file__).resolve().parent
def extract(s,a,b):
 i=s.index(a);return s[i:s.index(b,i)]
def fn(s,a):return extract(s,a,'\n}')+'\n}\n'
def test(name,body):
 (w/(name+'.cpp')).write_text(body)
 subprocess.run(['g++','-std=c++20','-no-pie','-O2','-fsanitize=undefined,address','-fno-sanitize-recover=all',name+'.cpp','-o',name],check=True)
 subprocess.run(['./'+name],check=True)
src=(w/'hakios_dada_gpu.c').read_text()
irq=fn(src,'bool\nhakios_dada_gpu_wait_fence_irq(')
old=fn((w.parent/'dada-v68/hakios_dada_gpu.c').read_text(),'bool\nhakios_dada_gpu_wait_fence_irq(').replace('hakios_dada_gpu_wait_fence_irq','before')
test('interrupt78',r'''#include <cstdio>
#include <cstdint>
#include <cassert>
#include <algorithm>
#define MIN(x,y) ((x)<(y)?(x):(y))
using event_t=void*;
enum { THREAD_UNINT, NSEC_PER_USEC, THREAD_AWAKENED, THREAD_CONTINUE_NULL };
static int dada_gpu_fence_event;
static unsigned delta,cap,reads,blocks,stage,marks;
static bool irq,pending,done;
static bool hakios_dada_gpu_fence_irq_active(){return irq;}
static int current_thread(){return 1;}
static bool dada_gpu_done(uint32_t n){assert(n);reads++;return done;}
static void assert_wait_timeout(event_t,int,unsigned slice,int){
 assert(slice<=2000 && slice<=cap);pending=true;++marks;
 if(stage==1)done=true;
}
static void clear_wait(int,int){assert(pending);pending=false;}
static void thread_block(int){assert(pending);++blocks;pending=false;if(stage==2)done=true;}
'''+old+irq+r'''
int main(){
 unsigned a=0,b=0,n=0;
 for(unsigned ticket:{1u,42u,0x80000000u,0xffffffffu})
 for(unsigned us:{1u,9u,59u,500u,1999u,2000u,2001u,9999u})
 for(unsigned s:{0u,1u,2u,3u}){
   cap=us;stage=s;irq=true;
   for(bool newer:{false,true}){
    done=s==0;pending=false;blocks=reads=marks=0;
    bool ok=newer?hakios_dada_gpu_wait_fence_irq(ticket,us):before(ticket,us);
    assert(ok==(s!=3)&&!pending&&blocks==(s>=2)&&marks<=1);
    if(s>0){if(newer)b+=reads;else a+=reads;}
   }
   n++;
 }
 assert(a-b==96);
 irq=false;pending=done=false;assert(!hakios_dada_gpu_wait_fence_irq(1,5)&&!pending);
 irq=true;assert(!hakios_dada_gpu_wait_fence_irq(1,0)&&!pending);
 assert(hakios_dada_gpu_wait_fence_irq(0,50)&&!pending);
 printf("IRQ races: %u pairs, reads on 96 outstanding waits %u -> %u, inactive, zero deadline and spurious wake OK\n",n,a,b);
}
''')
fb=(w/'MiniIOMobileFramebuffer.cpp').read_text()
body=extract(fb,'\t\tMiniIOSurface * held = NULL;', '\t\tfScanCopying += mach_absolute_time() - flipBegan;')
test('present78',r'''#include <cstdint>
#include <cstdio>
#include <cassert>
#include <initializer_list>
struct MiniIOSurface{
 uint32_t sid,drawn;int splashSlot;struct {unsigned bytesPerRow,width,height;}info;
};
MiniIOSurface item{1,9,0,{4864,1206,2670}},*fScanLiveSurface;
unsigned fScanChangedBeforeKick,fScanChangedDuringKick,refs,uses,flips;
bool fGraphics=true,success,mutate;
int kPEGraphicsMode;
static void PE_initialize_console(void*,int){}
MiniIOSurface *MiniIOSurfaceCopy(uint32_t sid){assert(sid==1);++refs;return &item;}
void MiniIOSurfaceDrop(MiniIOSurface*){assert(refs);refs--;}
void MiniIOSurfaceSetKernelUse(MiniIOSurface*,int n){uses+=n;}
bool hakios_dada_scanout_present_slot(int,unsigned,unsigned,unsigned){
 ++flips;if(mutate)item.drawn+=2;return success;
}
bool attempt(MiniIOSurface*s,bool *defer,uint32_t prepared){
'''+body+r'''
 return true;
}
int main(){
 unsigned n=0;
 for(bool live:{false,true})for(bool change:{false,true})for(bool ok:{false,true})
 for(bool between:{false,true})for(uint32_t t:{0u,1u,20u,0xfffffffeu,0xffffffffu}){
  refs=uses=flips=fScanChangedDuringKick=fScanChangedBeforeKick=0;
  item.drawn=change?t+2:t;fScanLiveSurface=live?&item:nullptr;
  success=ok;mutate=between;bool defer=false;
  bool result=attempt(&item,&defer,t);
  assert(defer==change && flips==!change && result==(!change&&ok));
  assert(refs==uses&&refs==(result&&!live));
  assert(fScanChangedBeforeKick==change && fScanChangedDuringKick==(result&&between));n++;
 }
 printf("present: %u cases including wrap, ownership, during-kick observation, failed kick and superseding draw OK\n",n);
}
''')
assert 'if (defer) { IOLockUnlock(fLock); return; }' in fb
