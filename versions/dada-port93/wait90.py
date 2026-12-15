from pathlib import Path as P
s=P('MiniIOMobileFramebuffer.cpp').read_text()
i=s.index('void\nIOMobileFramebuffer::markSwapLatched(')
j=s.index('void\nIOMobileFramebuffer::clearCommittedLayers',i)
part=s[i:j]
text=r'''
#include <stdint.h>
#include <cassert>
#include <cstdio>
#include "swapwait.inc"
#define FB_SWAPWAIT_NONBLOCK 0x80000000u
#define FB_SWAPWAIT_SYNC_MAX_MS 12u
using AbsoluteTime=uint64_t;
using IOReturn=int;
enum {kIOReturnSuccess=0,kIOReturnBusy=1,THREAD_UNINT=2,THREAD_TIMED_OUT=3,kMillisecondScale=4};
static int gFBSwapWaitEnabled=1;
static unsigned slots=3, depth=0;
static bool panel=false, timeout=false;
bool hakios_dada_panel_is_off(){return panel;}
unsigned hakios_dada_scanout_zc_slot_count(){return slots;}
void IOLockLock(int *){assert(depth==0);depth++;}
void IOLockUnlock(int *){assert(depth==1);depth--;}
void IOLockWakeup(int *,uint32_t *,bool){assert(depth==1);}
void clock_interval_to_deadline(int ms,int scale,AbsoluteTime *d){assert(ms==12&&scale==kMillisecondScale);*d=ms;}
int IOLockSleepDeadline(int *,uint32_t *p,AbsoluteTime d,int type){
 assert(depth==1&&d==12&&type==THREAD_UNINT);
 if(timeout)return THREAD_TIMED_OUT;
 *p+=1;
 return 0;
}
struct IOMobileFramebuffer{
 int lock=0; int *fRetireLock=&lock;
 uint32_t fSwapID=21,fLastLatchedSwapID=19,fLastPresentedSwapID=20;
 uint32_t fStatSwapWaitBusy=0,fStatSwapWaitSync=0,fStatSwapWaitSyncTimeout=0;
 bool fScan=true,fRetireStarted=true;
 void markSwapLatched(uint32_t);
 void advanceSwapLatchedToCurrent();
 IOReturn swapWait(uint32_t,uint32_t);
};
''' +part+r'''
int main(){
 IOMobileFramebuffer f;
 assert(f.swapWait(20,FB_SWAPWAIT_NONBLOCK)==kIOReturnBusy);
 assert(f.swapWait(21,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 assert(f.swapWait(19,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 assert(f.fStatSwapWaitBusy==1);
 timeout=true;
 assert(f.swapWait(20,0)==kIOReturnSuccess);
 assert(f.fStatSwapWaitSyncTimeout==1&&f.fLastLatchedSwapID==19);
 timeout=false;
 assert(f.swapWait(20,0)==kIOReturnSuccess&&f.fLastLatchedSwapID==20);
 assert(f.fStatSwapWaitSync==2);
 f.markSwapLatched(18);assert(f.fLastLatchedSwapID==20);
 f.advanceSwapLatchedToCurrent();assert(f.fLastLatchedSwapID==21);
 f.fLastPresentedSwapID=23;panel=true;
 assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 panel=false;slots=2;
 assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 gScanZcPipe=1;
 assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnBusy);
 f.fRetireStarted=false;
 assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 f.fRetireStarted=true;
 slots=1;assert(f.swapWait(23,FB_SWAPWAIT_NONBLOCK)==kIOReturnSuccess);
 slots=3;
 f.fRetireLock=nullptr;
 assert(f.swapWait(23,0)==kIOReturnSuccess);
 f.markSwapLatched(23);assert(f.fLastLatchedSwapID==23);
 assert(depth==0);puts("PASS actual swapWait + mark + advance with mocked locks and panel");
}
'''
P('wait90.cpp').write_text(text)

