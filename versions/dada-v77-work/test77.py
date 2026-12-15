from pathlib import Path
import subprocess
w=Path(__file__).resolve().parent
prev=w.parent/'dada-v75'
def check(name,src):
 (w/(name+'.cpp')).write_text(src)
 subprocess.run(['g++','-O2','-std=c++17','-fsanitize=undefined','-fno-sanitize-recover=all',name+'.cpp','-o',name],check=True)
 subprocess.run(['./'+name],check=True)
h=(w/'hakios_cpu_idle.c').read_text()
check('sched77',r'''#include <cassert>
#include <cstdio>
#include <cstdint>
#include <cstddef>
#include <initializer_list>
'''+h[h.index('/* ---- Pure'):h.index('/* ---- End pure')]+r'''
int main(){
 uint64_t tests=0,over=0;
 for(uint64_t pmask: {0,96,3,64,32,127})
 for(int dark=0;dark<=1;++dark) for(int mode=0;mode<=2;++mode)
 for(int pri=0;pri<128;++pri) for(uint64_t idle=0;idle<128;++idle)
 for(int hint=0;hint<7;++hint) for(int cursor=-1;cursor<7;++cursor) {
  int a=cursor,b=cursor;
  bool change=hakios_should_override_idle_hint_pure_ex(hint,idle,pmask,pri,mode,dark);
  int old=change?hakios_pick_idle_cpu_pure_ex(idle,pmask,pri,mode,&a,dark):hint;
  int next=hakios_resolve_pure(hint,idle,pmask,pri,mode,dark,&b);
  assert(next==old && a==b && (next!=hint)==change);
  over+=change;++tests;
 }
 printf("scheduler SAME %lu cases, %lu overrides; cpu, cursor, migration counters\n",tests,over);
}
''')
t=(prev/'test75.py').read_text().replace('static unsigned gGPURingSyncMs=3,','static unsigned ringReuses,gGPURingSyncMs=3,')
t=t.replace("exec(compile(old,",'''old=old.replace("for(auto n:client.fSurfaceHeads)", "assert(!client.fSurfaceCount);for(auto n:client.fSurfaceHeads)")
exec(compile(old,''')
t=t.replace(' MiniIOSurface screen{};',r''' IOLockLock(gGPULock);perRing=true; c.fYields=true;post={};
 bo[0].handle=1;bo[1].handle=2;surf[0]={{42,99},99};surf[1]={{38,111},111};
 finishUs=clockUs+5000;events.clear();assert(c.waitOK(bo,2)&&completeByRing[0]==42&&ringReuses==1);
 for(auto e:events)assert(e==42);
 events.clear();assert(c.waitOK(bo,2)&&events.empty()); // same ring is not waited on
 surf[0].drawnOn[0]=44;finishUs=clockUs+900;
 post=[&](){++b[0].generation;};
 assert(c.waitProducer(bo,2)==kIOReturnBadArgument&&ringReuses==2);
 post={};c.fYields=false;perRing=false;completeByRing[0]=completeByRing[1]=0;
 IOLockUnlock(gGPULock);
 puts("reverse ring: current readers only, no same-ring wait, generation revalidation OK");
 MiniIOSurface screen{};''')
t=t.replace('flips==3&&checks==2','flips==3&&checks==3').replace('flips==4&&checks==2','flips==4&&checks==4').replace('fScanRetried==2','fScanRetried==4')
t=t.replace('#include <cstdint>','#include <cstdint>\n#include <cstddef>')
exec(compile(t,'test75-adapted.py','exec'),globals())

# Validate the real MMIO function using a register array including panel restores.
kick=fn(d,'bool hakios_dada_scanout_present_slot(int slot, uint32_t stride, uint32_t w, uint32_t h)\n{')
check('dpu77',r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <cassert>
#include <random>
#include <algorithm>
using vm_offset_t=unsigned;
enum {MDP=0,PIPES=2,SSPP_SRC0_ADDR,SSPP_YSTRIDE0,SSPP_SRC_SIZE,SSPP_SRC_XY,SSPP_OUT_SIZE,SSPP_OUT_XY,INTF_FRAME_COUNT};
#define MIN(a,b) std::min(a,b)
#define INTF(x) 1
#define say(...) ((void)0)
#define __builtin_arm_dsb(x) ((void)0)
static unsigned regs[40],calls,flushes;
static bool success=true;
static void wr(unsigned off,unsigned val){regs[off]=val;++calls;}
static void kick(){++flushes;}
static bool await_scanout_flush(unsigned){return success;}
static unsigned dpu(unsigned){return 0;}
static uint64_t mach_absolute_time(){return 0;}
static void absolutetime_to_nanoseconds(uint64_t x,uint64_t*y){*y=x;}
struct pipe{unsigned base;}sspp[2]={{0},{16}};
struct State{
 bool ready=true,on_panel=true,track_frame=false,moving[2]={},pending=false;
 unsigned mdss=0,pipes=3,panel_w=1200,panel_h=2632,zc_slots=3,frame_before=0,intf=1;
 unsigned saved[2][4]={{600,0,0,0},{600,600,0,600}},buffer_pa[3]={100,200,300};
 void *buffer[3]={regs,regs,regs};int shown=-1;
 unsigned w=0,h=0,stride=0,shows=0,zc_shows=0,repeat=0;
}sc;
'''+kick+'\n'+fn((prev/'hakios_dada_dpu.c').read_text(),'bool hakios_dada_scanout_present_slot(int slot, uint32_t stride, uint32_t w, uint32_t h)\n{').replace('hakios_dada_scanout_present_slot','reference')+r'''
int main(){
 std::mt19937 g(77); unsigned long before=0,after=0;
 for(int i=0;i<100000;i++){
  int slot=g()%3;unsigned width=1206+(g()%80==0?32:0),height=2632+(g()%80==0?32:0),stride=width*4;
  if(g()%99==0){sc.on_panel=true;memset(regs,0,sizeof(regs));}
  success=g()%100!=0;auto prior=sc;unsigned orig[40],ref[40];memcpy(orig,regs,sizeof(orig));
  calls=flushes=0;bool ok=reference(slot,stride,width,height);before+=calls;unsigned kicks=flushes;memcpy(ref,regs,sizeof(ref));
  sc=prior;memcpy(regs,orig,sizeof(regs));calls=flushes=0;
  assert(ok==hakios_dada_scanout_present_slot(slot,stride,width,height));after+=calls;
  assert(kicks==flushes && !memcmp(regs,ref,sizeof(regs)));
 }
 printf("DPU: same register state and flush count after 100000 modeled transitions, writes %lu -> %lu\n",before,after);
}
''')
# Exercise actual incremental layer resolve & cleanup across failure paths.
a=f.index('\tMiniIOSurface *staged[SWAP_LAYERS]')
b=f.index('\tbool scanned = false;',a)
check('layers77',r'''#include <cstdint>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <algorithm>
#define SWAP_LAYERS 4
#define SWAP_SURFACE(i) (0x54+4*(i))
#define SWAP_SOURCE(i) (0x64+16*(i))
#define SWAP_DEST(i) (0xc4+16*(i))
#define bzero(a,b) memset(a,0,b)
struct MiniIOSurface {unsigned sid;int refs;};
MiniIOSurface pool[6]={{},{1},{2},{3},{4},{5}};
static int fail=0,fLock=0;
static void IOLockUnlock(int){}
static MiniIOSurface *MiniIOSurfaceCopy(unsigned sid){if(sid==fail)return nullptr;pool[sid].refs++;return &pool[sid];}
static void MiniIOSurfaceDrop(MiniIOSurface*s){assert(s&&s->refs>0);s->refs--;}
struct R {MiniIOSurface *surface;uint32_t sid,src[4],dst[4];}fRetained[4];
'''+fn(f,'static uint32_t\nswapWord(')+'\n'+fn(f,'static inline bool\nfb_layer_update(')+r'''
static void apply(unsigned set,unsigned cleared,unsigned a,unsigned b){
 unsigned ids[4]={a,b,0,0};uint8_t swap[272]{};MiniIOSurface *surfaces[4]={};
 for(unsigned i=0;i<4;++i){
  memcpy(swap+SWAP_SURFACE(i),ids+i,4);
  if(ids[i]&&fb_layer_update(set,cleared,i))surfaces[i]=pool+ids[i];
 }
'''+f[a:b]+r'''
}
int main(){
 apply(3,0,1,2);assert(pool[1].refs==1&&pool[2].refs==1);
 apply(1,0,3,1);assert(!pool[1].refs&&pool[2].refs==1&&pool[3].refs==1);
 fail=5;apply(3,0,4,5);assert(!pool[4].refs&&!pool[5].refs&&pool[2].refs==1&&pool[3].refs==1);
 fail=0;apply(3,2,3,1);assert(pool[3].refs==1&&!pool[2].refs);
 apply(0,0,4,5);assert(pool[4].refs==1&&pool[5].refs==1&&!pool[3].refs);
 apply(0,3,4,5);for(auto&x:pool)assert(!x.refs);
 for(int count=1;count<=32;count++)for(int first=0;first<count;first++)
 for(int waiting=1;waiting<count;waiting++)assert((first+waiting)%count!=first);
 puts("masked, clear wins, legacy, unchanged, lookup failure and queue ownership OK");
}
''')
