
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string>
static std::string events;
static unsigned e;
static int live, *fScanLiveSurface, fLock;
static unsigned fLayerDrawnOkMask, fScanCopied, gFBTrace, fRowBytes, fPanelWidth;
static bool fScan=true;
struct {int h,y0;} fPanelIsland;
static uint8_t *fBase;
#define SWAP_LAYERS 4
#define IOLog(...) ((void)0)
static bool fb_log_cpu_copy_w29(unsigned,unsigned){return false;}
static void fb_island_row_zc(...){assert(false);}
static void IOLockUnlock(int){events+="U";}
static void MiniIOSurfaceSetKernelUse(int*,int n){assert(n==-1);events+="K";}
static void MiniIOSurfaceDrop(int*){events+="D";}
static bool drainScanRetire(){events+="R";return e&1;}
static bool hakios_dada_scanout_wait_latch(int t){assert(t==12000);events+="W";return e&2;}
static bool showLayers(...){events+="C";return e&4;}
static void barrier(){events+="B";}
static bool hakios_dada_scanout_panel(){events+="P";return e&8;}
static void run(){
 bool has[4]={true,true,false,false};
 int swap=0,surfaces=0,set=1,cleared=0,report=0,layers=0,recorded=0;
		if (fScan && (!drainScanRetire() || !hakios_dada_scanout_wait_latch(12000))) {
			IOLockUnlock(fLock);
			return;
		}
		if (fScan && fb_log_cpu_copy_w29(fScanCopied++, gFBTrace)) {
			IOLog("MiniIOMobileFramebuffer: swap %u is copied by the CPU (surfaces %u %u %u %u)\n",
			    swapWord(swap, SWAP_ID), ids[0], ids[1], ids[2], ids[3]);
		}
		/* Each referenced surface passed MiniIOSurfaceDrawn above. */
		fLayerDrawnOkMask = 0u;
		for (unsigned l = 0; l < SWAP_LAYERS; ++l) if (has[l]) fLayerDrawnOkMask |= 1u << l;
		if (!showLayers(swap, surfaces, set | (cleared & 1u), report, &layers, &recorded)) {
			IOLockUnlock(fLock);
			return;
		}
		if (fPanelIsland.h > 0 && fRowBytes >= fPanelWidth * 4u) {
			for (int32_t y = fPanelIsland.y0; y < fPanelIsland.y0 + fPanelIsland.h; ++y) {
				fb_island_row_zc(&fPanelIsland, y, (uint32_t *)(void *)(fBase + (size_t)y * fRowBytes), false);
			}
		}
		if (fScan) {
			barrier();
			if (!hakios_dada_scanout_panel()) {
				IOLockUnlock(fLock);
				return;
			}
			if (fScanLiveSurface != NULL) {
				MiniIOSurfaceSetKernelUse(fScanLiveSurface, -1);
				MiniIOSurfaceDrop(fScanLiveSurface);
				fScanLiveSurface = NULL;
			}
		}
}
int main(){
 for(e=0;e<16;e++){
  fScanLiveSurface=&live;
  events.clear();run();
  std::string expected= !(e&1)?"RU":!(e&2)?"RWU":!(e&4)?"RWCU":!(e&8)?"RWCBPU":"RWCBPKD";
  assert(events==expected);assert((fScanLiveSurface==nullptr)==(e==15));
 }
 puts("PASS actual fallback branch with mocked DPU, all 16 combinations including panel timeout");
}