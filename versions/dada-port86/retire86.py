from pathlib import Path
import subprocess
s=Path('../dada-port85/MiniIOMobileFramebuffer.cpp').read_text()
proc=s[s.index('bool\nIOMobileFramebuffer::drainScanRetire(void)'):].split('\n}')[0]+'\n}\n'
assert 'if (!latched && old != NULL)' in s and 'fScanDeferred = old;' in s
assert 'keeping previous frame' in s
src='''
#include <cassert>
#include <cstdio>
#include <cstdint>
struct Surface {unsigned sid=7; int refs=1,uses=1;};
static unsigned long long ticks;
static bool done;
unsigned long long mach_absolute_time(){return ++ticks;}
void IOLockLock(int*){}
void IOLockUnlock(int*){}
enum { THREAD_UNINT=0 };
void IOLockSleep(int*,unsigned *gen,int){(*gen)++;}
bool hakios_dada_scanout_wait_latch(int us){assert(us==20000);return done;}
void redwood_tl(const char*,...){}
void MiniIOSurfaceSetKernelUse(Surface* p,int inc){assert(p->refs==1 && inc==-1);p->uses+=inc;}
void MiniIOSurfaceDrop(Surface* p){assert(p->uses==0 && p->refs==1);p->refs--;}
struct IOMobileFramebuffer{
 bool fRetireStarted=false;
 int lock=0,*fRetireLock=&lock;
 unsigned fRetireDoneGen=0,fRetireGen=0,fScanDeferredCount=0;
 unsigned long long fScanZcPipeWait=0;
 Surface* fScanDeferred=nullptr;
 bool drainScanRetire();
};
'''+proc+'''
int main(){
 for (int pipeline=0;pipeline<2;pipeline++) {
  IOMobileFramebuffer f;
  f.fRetireStarted=pipeline;
  for(int retries=0;retries<256;retries++){
   Surface s;
   f.fScanDeferred=&s;
   if(pipeline)f.fRetireGen++;
   done=false;
   for(int j=0;j<retries;j++) {
    assert(!f.drainScanRetire());
    assert(f.fScanDeferred==&s && s.refs==1 && s.uses==1);
   }
   done=true;
   assert(f.drainScanRetire());
   assert(f.fRetireGen==f.fRetireDoneGen && !f.fScanDeferred && !s.refs && !s.uses);
   assert(f.drainScanRetire());
  }
 }
 puts("PASS 512 deferred retirement sequences, 0..255 repeated timeouts, synchronous and mocked pipeline");
}
'''
Path('retire86.cpp').write_text(src)
subprocess.run(['clang++','-std=c++17','-fsanitize=address,undefined','-O1','retire86.cpp','-o','retire86'],check=True)
subprocess.run(['./retire86'],check=True)

