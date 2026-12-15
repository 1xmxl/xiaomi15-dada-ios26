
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
void
IOMobileFramebuffer::markSwapLatched(uint32_t swapID)
{
	if (swapID == 0u) {
		return;
	}
	if (fRetireLock != NULL) {
		IOLockLock(fRetireLock);
		fb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
		IOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
		IOLockUnlock(fRetireLock);
	} else {
		fb_swap_id_advance_atomic(&fLastLatchedSwapID, swapID);
	}
}

void
IOMobileFramebuffer::advanceSwapLatchedToCurrent(void)
{
	uint32_t cur = __atomic_load_n(&fSwapID, __ATOMIC_ACQUIRE);
	uint32_t pres = __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE);
	uint32_t target = fb_swap_id_gt(pres, cur) ? pres : cur;

	if (target != 0u) {
		markSwapLatched(target);
	} else if (fRetireLock != NULL) {
		IOLockLock(fRetireLock);
		IOLockWakeup(fRetireLock, &fLastLatchedSwapID, false);
		IOLockUnlock(fRetireLock);
	}
}

IOReturn
IOMobileFramebuffer::swapWait(uint32_t swapID, uint32_t flags)
{
	uint32_t zcSlots = fScan ? hakios_dada_scanout_zc_slot_count() : 0u;
	int32_t en = __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED);
	if (zcSlots == 2u && (!fRetireStarted || fRetireLock == NULL)) en = 0;
	bool panelOff = hakios_dada_panel_is_off();
	bool shuttingDown = false;
	uint32_t latched = __atomic_load_n(&fLastLatchedSwapID, __ATOMIC_ACQUIRE);
	uint32_t presented = __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE);

	if (!fb_swap_wait_is_pending(swapID, latched, presented, zcSlots, en, panelOff, shuttingDown)) {
		return kIOReturnSuccess;
	}
	if ((flags & FB_SWAPWAIT_NONBLOCK) != 0u) {
		__atomic_fetch_add(&fStatSwapWaitBusy, 1u, __ATOMIC_RELAXED);
		return kIOReturnBusy;
	}
	if (fRetireLock == NULL || !fRetireStarted) {
		return kIOReturnSuccess;
	}
	__atomic_fetch_add(&fStatSwapWaitSync, 1u, __ATOMIC_RELAXED);
	AbsoluteTime deadline;
	clock_interval_to_deadline(FB_SWAPWAIT_SYNC_MAX_MS, kMillisecondScale, &deadline);
	IOLockLock(fRetireLock);
	while (fb_swap_wait_is_pending(swapID,
	    __atomic_load_n(&fLastLatchedSwapID, __ATOMIC_ACQUIRE),
	    __atomic_load_n(&fLastPresentedSwapID, __ATOMIC_ACQUIRE),
	    zcSlots, __atomic_load_n(&gFBSwapWaitEnabled, __ATOMIC_RELAXED),
	    hakios_dada_panel_is_off(), false)) {
		if (IOLockSleepDeadline(fRetireLock, &fLastLatchedSwapID, deadline, THREAD_UNINT) == THREAD_TIMED_OUT) {
			__atomic_fetch_add(&fStatSwapWaitSyncTimeout, 1u, __ATOMIC_RELAXED);
			break;
		}
	}
	IOLockUnlock(fRetireLock);
	return kIOReturnSuccess;
}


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
