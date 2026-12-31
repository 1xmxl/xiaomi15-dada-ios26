#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#define ANNIBALE_CAMERA_NO_FOCUS UINT32_MAX
#define NSEC_PER_USEC 1000
#define say(...) ((void)0)
static bool cci_ready = true, cam_vaf_powered = true, corrupt, nack, stuck;
static unsigned wide_bus_mode = 1, cam_profile, cam_native_focus = 275;
static unsigned cam_native_applied_focus, cam_native_focus_steps;
static unsigned ctl = 0x20, word, writes, waits, resets;
static bool cam_native_is_ovx8000_m24(unsigned p) { return p == 1; }
static void delay_for_interval(unsigned us, unsigned scale) { assert(scale==1000); waits+=us; }
static bool cci0_m1_init(void) { resets++; return cci_ready=true; }
static bool wide_bus_write(uint8_t a,uint8_t reg,uint8_t hi,uint8_t lo,unsigned n)
{
	assert(a==12 && cci_ready && cam_profile==1 && cam_vaf_powered);
	writes++;
	if (nack) { nack=false; cci_ready=false; return false; }
	if (reg==2) { assert(n==2 && (hi==0 || hi==64)); ctl=hi; }
	else { assert(reg==0 && n==3 && ctl==0); word=hi*256u+lo; assert(!(word&15)); }
	return true;
}
static bool cci0_m1_read_bytes(uint8_t a,uint16_t reg,unsigned len,uint8_t *p,unsigned n)
{
	assert(a==12 && len==1 && cci_ready);
	if (reg==2) { assert(n==1); p[0]=stuck ? 32 : ctl; }
	else { assert(!reg && n==2); p[0]=word>>8; p[1]=word ^ corrupt; }
	return true;
}
#include "dada_ak7316.inc"
#include "dada_motion.h"
int main(void)
{
	uint32_t count=0;
	for(unsigned i=0;i<20;i++) assert(!dada_active_present(250000000,UINT64_MAX,&count));
	for(unsigned i=0;i<4;i++) assert(dada_active_present(16666667,UINT64_MAX,&count)==(i==3));
	assert(!dada_active_present(1000000000,2000000000,&count));
	assert(dada_active_present(UINT64_MAX,10,&count));
	cam_native_lens_up(); assert(!writes);
	cam_profile=1; cam_vaf_powered=false; cam_native_lens_up(); assert(!writes);
	cam_vaf_powered=true; ctl=255; cam_native_lens_up(); assert(!writes);
	ctl=32; cam_native_lens_up(); assert(word==0x7e00 && cam_native_lens_ready);
	cam_native_focus=0;
	for(int i=0;i<6;i++) cam_native_apply_focus(false);
	assert(cam_native_applied_focus==16 && word==(980u<<4));
	cam_native_focus=999;
	for(int i=0;i<12;i++) cam_native_apply_focus(false);
	assert(cam_native_applied_focus==700 && word==(3716u<<4));
	nack=true; cam_native_apply_focus(true);
	assert(!cam_native_lens_ready && cci_ready && resets==1 && ctl==64);
	unsigned save=writes; cam_native_apply_focus(false); assert(writes==save);
	corrupt=true; cam_native_lens_up(); assert(!cam_native_lens_ready && ctl==64);
	corrupt=false; stuck=true; waits=0; cam_native_lens_up();
	assert(waits==7100 && !cam_native_lens_ready);
	stuck=false; cam_native_lens_up(); cam_native_lens_down();
	assert(ctl==64 && cam_native_applied_focus==UINT32_MAX);
	puts("DADA_MOTION_AK7316_MOCK_OK");
}
