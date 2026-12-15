#include <cassert>
#include <cstdint>
#include <cstddef>
#define redwood_tl(...) ((void)0)
struct MiniIOSurface{uint32_t drawn; int splashSlot;};
static unsigned unlocked, flips, checks, fScanRetried, fScanPreempted;
static bool completed;
static bool MiniIOSurfaceDrawn(MiniIOSurface*,unsigned ms){assert(!ms);++checks;return completed;}
static void IOLockUnlock(int){++unlocked;}
static void show(MiniIOSurface *held, MiniIOSurface* in,uint32_t seen) {
 struct {MiniIOSurface* surface;} fRetained[1]={{held}};
 MiniIOSurface *surfaces[1]={in};uint32_t observed[1]={seen};
 int singleIdx=0,fLock=1;
			MiniIOSurface *candidate = fRetained[singleIdx].surface;
			if (candidate != NULL) {
				const uint32_t latest = __atomic_load_n(&candidate->drawn, __ATOMIC_ACQUIRE);
				if (latest != observed[singleIdx] || candidate != surfaces[singleIdx]) {
					++fScanRetried;
					if (!MiniIOSurfaceDrawn(candidate, 0)) {
						++fScanPreempted;
						if (fScanPreempted <= 4 || (fScanPreempted & 63u) == 0)
							redwood_tl("v75 hold swap=%u sid=%u slot=%d before=%u after=%u checks=%u held=%u\n",
							    swapWord(swap, SWAP_ID), candidate->sid, (int)candidate->splashSlot,
							    observed[singleIdx], latest, fScanRetried, fScanPreempted);
						IOLockUnlock(fLock);
						return;
					}
				}
			}

 ++flips;
}
int main(){
 MiniIOSurface s{4,2};show(&s,&s,4);assert(flips==1&&!checks);
 s.drawn=6;show(&s,&s,4);assert(flips==1&&checks==1&&unlocked==1);
 completed=true;show(&s,&s,4);assert(flips==2&&checks==2&&unlocked==1);
 show(&s,nullptr,0);assert(flips==3&&checks==3);
 s.splashSlot=-1;show(&s,&s,0);assert(flips==4&&checks==4);
 assert(fScanPreempted==1&&fScanRetried==4);
}
