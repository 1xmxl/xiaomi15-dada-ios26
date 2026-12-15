#include <cstdint>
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
bool hakios_dada_scanout_present_slot(int slot, uint32_t stride, uint32_t w, uint32_t h)
{
	int32_t cx = ((int32_t)w - (int32_t)sc.panel_w) / 2;
	uint32_t sy = h > sc.panel_h ? (h - sc.panel_h) / 2 : 0, rows = MIN(h, sc.panel_h);
	uint32_t dy = h < sc.panel_h ? (sc.panel_h - h) / 2 : 0;
	if (!sc.ready || slot < 0 || (uint32_t)slot >= sc.zc_slots || sc.buffer[slot] == NULL || cx < 0) return false;
	if (!await_scanout_flush(20000)) return false;
	if (slot == sc.shown && !sc.on_panel) sc.repeat++;
	/* Both scanout paths program identical geometry. Restoring panel
	 * registers invalidates the cache through on_panel. Refresh all fields
	 * periodically as well as on a mode change. Never skip a flush or DSB. */
	const bool address_only = !sc.on_panel && sc.shown >= 0 && sc.w == w &&
	    sc.h == h && sc.stride == stride && (sc.zc_shows & 63u) != 0;
	__builtin_arm_dsb(0xf);
	for (unsigned p = 0; p < PIPES; p++) {
		vm_offset_t b = sc.mdss + MDP + sspp[p].base;
		if (!(sc.pipes & (1u << p))) continue;
		uint32_t sx = (sc.saved[p][1] & 0xffff) + (uint32_t)cx;
		uint32_t sw = sc.saved[p][0] & 0xffff;
		uint32_t ox = sc.saved[p][3] & 0xffff;
		uint32_t oy = (sc.saved[p][3] >> 16) + dy;
		wr(b + SSPP_SRC0_ADDR, sc.buffer_pa[slot]);
		if (address_only) continue;
		wr(b + SSPP_YSTRIDE0, stride & 0xffff);
		wr(b + SSPP_SRC_SIZE, rows << 16 | sw);
		wr(b + SSPP_SRC_XY, sy << 16 | sx);
		wr(b + SSPP_OUT_SIZE, rows << 16 | sw);
		wr(b + SSPP_OUT_XY, oy << 16 | ox);
	}
	sc.track_frame = sc.intf != 0 && sc.moving[sc.intf];
	if (sc.track_frame) sc.frame_before = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	kick();
	sc.stride = stride; sc.w = w; sc.h = h;
	__atomic_store_n(&sc.on_panel, false, __ATOMIC_RELEASE);
	__atomic_store_n(&sc.shown, slot, __ATOMIC_RELEASE);
	sc.shows++; sc.zc_shows++; sc.pending = true;
	if (sc.zc_shows % 600 == 1) {
		uint64_t now;
		absolutetime_to_nanoseconds(mach_absolute_time(), &now);
		say("v75 scan us=%llu flips=%llu repeat=%llu same_at_ack=%llu timeout=%llu panel_busy=%llu tracking=%u\n",
		    now / 1000, sc.zc_shows, sc.repeat, sc.guards, sc.waits_long, sc.busy_panel, (unsigned)sc.track_frame);
	}
	if (sc.shows % 1024 == 1) say("%llu frames flipped (%llu zero-copy, %llu not taken within 40 ms)\n", sc.shows, sc.zc_shows, sc.waits_long);
	return true;
}
bool reference(int slot, uint32_t stride, uint32_t w, uint32_t h)
{
	int32_t cx = ((int32_t)w - (int32_t)sc.panel_w) / 2;
	uint32_t sy = h > sc.panel_h ? (h - sc.panel_h) / 2 : 0, rows = MIN(h, sc.panel_h);
	uint32_t dy = h < sc.panel_h ? (sc.panel_h - h) / 2 : 0;
	if (!sc.ready || slot < 0 || (uint32_t)slot >= sc.zc_slots || sc.buffer[slot] == NULL || cx < 0) return false;
	if (!await_scanout_flush(20000)) return false;
	if (slot == sc.shown && !sc.on_panel) sc.repeat++;
	__builtin_arm_dsb(0xf);
	for (unsigned p = 0; p < PIPES; p++) {
		vm_offset_t b = sc.mdss + MDP + sspp[p].base;
		if (!(sc.pipes & (1u << p))) continue;
		uint32_t sx = (sc.saved[p][1] & 0xffff) + (uint32_t)cx;
		uint32_t sw = sc.saved[p][0] & 0xffff;
		uint32_t ox = sc.saved[p][3] & 0xffff;
		uint32_t oy = (sc.saved[p][3] >> 16) + dy;
		wr(b + SSPP_SRC0_ADDR, sc.buffer_pa[slot]);
		wr(b + SSPP_YSTRIDE0, stride & 0xffff);
		wr(b + SSPP_SRC_SIZE, rows << 16 | sw);
		wr(b + SSPP_SRC_XY, sy << 16 | sx);
		wr(b + SSPP_OUT_SIZE, rows << 16 | sw);
		wr(b + SSPP_OUT_XY, oy << 16 | ox);
	}
	sc.track_frame = sc.intf != 0 && sc.moving[sc.intf];
	if (sc.track_frame) sc.frame_before = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	kick();
	sc.stride = stride; sc.w = w; sc.h = h;
	__atomic_store_n(&sc.on_panel, false, __ATOMIC_RELEASE);
	__atomic_store_n(&sc.shown, slot, __ATOMIC_RELEASE);
	sc.shows++; sc.zc_shows++; sc.pending = true;
	if (sc.zc_shows % 600 == 1) {
		uint64_t now;
		absolutetime_to_nanoseconds(mach_absolute_time(), &now);
		say("v75 scan us=%llu flips=%llu repeat=%llu same_at_ack=%llu timeout=%llu panel_busy=%llu tracking=%u\n",
		    now / 1000, sc.zc_shows, sc.repeat, sc.guards, sc.waits_long, sc.busy_panel, (unsigned)sc.track_frame);
	}
	if (sc.shows % 1024 == 1) say("%llu frames flipped (%llu zero-copy, %llu not taken within 40 ms)\n", sc.shows, sc.zc_shows, sc.waits_long);
	return true;
}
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
