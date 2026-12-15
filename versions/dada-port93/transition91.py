from pathlib import Path as P
import subprocess as sp
s=P('MiniIOMobileFramebuffer.cpp').read_text()
a=s.index('\t\tif (fScan && (!drainScanRetire()')
b=s.index('\n\t}\n\tdrawn = mach_absolute_time();',a)
path=s[a:b].replace('__asm__ volatile ("dsb sy" ::: "memory");','barrier();')
t=r'''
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
''' +path+r'''
}
int main(){
 for(e=0;e<16;e++){
  fScanLiveSurface=&live;
  events.clear();run();
  std::string expected= !(e&1)?"RU":!(e&2)?"RWU":!(e&4)?"RWCU":!(e&8)?"RWCBPU":"RWCBPKD";
  assert(events==expected);assert((fScanLiveSurface==nullptr)==(e==15));
 }
 puts("PASS actual fallback branch with mocked DPU, all 16 combinations including panel timeout");
}'''
P('transition91.cpp').write_text(t)
for cc in ['clang++','g++']:
 sp.run([cc,'-no-pie','-fsanitize=address,undefined','transition91.cpp','-o','transition91'],check=True)
 sp.run(['./transition91'],check=True)

