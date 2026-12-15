
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <thread>
#include <atomic>
#define BUFFERS 3
#define BUFFERS_COPY 2
#define say(...) ((void)0)
static struct {
 bool ready,on_panel,pending,sample_latch;
 int shown,copy_next;
 uint32_t display_owned,after_latch,zc_claimed,zc_slots,buffer_bytes,buffer_pa[3];
 uint8_t *buffer[3];
 unsigned waits_long;
} sc;
static int scan_zc_cfg=1;
static bool confirmed;
static bool flush_taken(unsigned){return confirmed;}
static void pipes_to_panel(){sc.on_panel=true;}
static inline int
dada_dpu_zc_select_slot(uint32_t claimed_mask, uint32_t zc_slots, bool on_panel)
{
	uint32_t limit = zc_slots > BUFFERS ? (uint32_t)BUFFERS : zc_slots;

	/*
	 * Guardrail #1: fixed slot order [0:0xfd500000, 1:0xfe200000, 2:0xfc800000].
	 * Never claim slot 2 (reclaimed boot_fb) while DPU is still scanning out boot_fb (on_panel == true).
	 */
	if (on_panel && limit > BUFFERS_COPY) {
		limit = BUFFERS_COPY;
	}
	for (uint32_t i = 0u; i < limit; i++) {
		if ((claimed_mask & (1u << i)) == 0u) {
			return (int)i;
		}
	}
	return -1;
}

/* A single ownership word serializes IOSurface claims with display reservations.
 * A bit is removed only by its owner, never on a timeout. */
#define DADA_BOOT_BIT (1u << 2)
static bool
dada_hold_display(uint32_t bit)
{
	if ((sc.display_owned & bit) != 0u) return true;
	uint32_t cur = __atomic_load_n(&sc.zc_claimed, __ATOMIC_ACQUIRE);
	while ((cur & bit) == 0u) {
		if (__atomic_compare_exchange_n(&sc.zc_claimed, &cur, cur | bit, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
			sc.display_owned |= bit;
			return true;
		}
	}
	return false;
}
static void
dada_drop_display_except(uint32_t keep)
{
	uint32_t drop = sc.display_owned & ~keep;
	sc.display_owned &= keep;
	if (drop) __atomic_fetch_and(&sc.zc_claimed, ~drop, __ATOMIC_RELEASE);
}
bool hakios_dada_scanout_hold_panel(void);
bool
hakios_dada_scanout_hold_panel(void)
{
	return sc.zc_slots < 3u || dada_hold_display(DADA_BOOT_BIT);
}
void hakios_dada_scanout_cancel_panel(void);
void hakios_dada_scanout_cancel_panel(void)
{
	dada_drop_display_except(sc.after_latch);
}

/* A timeout never releases the previous scanout buffer for reuse. */
static bool
await_scanout_flush(uint32_t limit_us)
{
	if (!__atomic_load_n(&sc.pending, __ATOMIC_ACQUIRE)) {
		return true;
	}
	if (!flush_taken(limit_us)) {
		sc.waits_long++;
		if (sc.waits_long <= 4 || sc.waits_long % 64 == 0) {
			say("waiting for a scanout flip timed out (%llu); buffers still held\n", sc.waits_long);
		}
		return false;
	}
	dada_drop_display_except(sc.after_latch);
	__atomic_store_n(&sc.pending, false, __ATOMIC_RELEASE);
return true;
}
uint8_t *hakios_dada_scanout_buffer(uint32_t bytes);
uint8_t *
hakios_dada_scanout_buffer(uint32_t bytes)
{
	if (!sc.ready || !bytes || bytes > sc.buffer_bytes || !await_scanout_flush(40000)) return NULL;
	int next = sc.shown == 0 ? 1 : 0;
	if (!dada_hold_display(1u << next)) {
		next ^= 1;
		if (next == sc.shown || !dada_hold_display(1u << next)) return NULL;
	}
	sc.copy_next = next;
	return sc.buffer[next];
}

int hakios_dada_scanout_claim_slot(uint32_t mapped_bytes, uint64_t *pa_out, uint8_t **kva_out, uint32_t *cap_out);
int
hakios_dada_scanout_claim_slot(uint32_t mapped_bytes, uint64_t *pa_out, uint8_t **kva_out, uint32_t *cap_out)
{
	if (scan_zc_cfg == 0u || !sc.ready || mapped_bytes == 0u || mapped_bytes > sc.buffer_bytes) return -1;
	uint32_t cur = __atomic_load_n(&sc.zc_claimed, __ATOMIC_RELAXED);
	for (;;) {
		int slot = dada_dpu_zc_select_slot(cur, sc.zc_slots, __atomic_load_n(&sc.on_panel, __ATOMIC_ACQUIRE));
		if (slot < 0) return -1;
		uint32_t want = cur | (1u << (uint32_t)slot);
		if (__atomic_compare_exchange_n(&sc.zc_claimed, &cur, want, false, __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) {
			if (pa_out != NULL) *pa_out = (uint64_t)sc.buffer_pa[slot];
			if (kva_out != NULL) *kva_out = sc.buffer[slot];
			if (cap_out != NULL) *cap_out = sc.buffer_bytes;
			return slot;
		}
	}
}

void hakios_dada_scanout_release_slot(int slot);
void hakios_dada_scanout_release_slot(int slot)
{
	if (slot < 0 || (uint32_t)slot >= sc.zc_slots) return;
	__atomic_fetch_and(&sc.zc_claimed, ~(1u << (uint32_t)slot), __ATOMIC_RELEASE);
}

bool hakios_dada_scanout_panel(void);
bool
hakios_dada_scanout_panel(void)
{
	if (!sc.ready) {
		return true;
	}
	if (!await_scanout_flush(20000)) {
		return false;
	}
	if (!sc.on_panel) {
		if (!hakios_dada_scanout_hold_panel()) return false;
		pipes_to_panel();
		sc.shown = -1;
		sc.after_latch = DADA_BOOT_BIT;
		__atomic_store_n(&sc.pending, true, __ATOMIC_RELEASE);
	}
	return await_scanout_flush(40000);
}


static int claim(){return hakios_dada_scanout_claim_slot(128,nullptr,nullptr,nullptr);}
static std::atomic<unsigned> owners[3];
static void contender(){
 for(int i=0;i<30000;i++){
   int k=claim();if(k<0)continue;
   assert(owners[k].fetch_add(1)==0);
   assert(owners[k].fetch_sub(1)==1);
   hakios_dada_scanout_release_slot(k);
 }
}
int main(){
 uint8_t mem[3]={};
 for(int k=0;k<3;k++)sc.buffer[k]=mem+k;
 for(unsigned n=2;n<=3;n++)for(unsigned mask=0;mask<8;mask++)for(int p=0;p<2;p++){
  int slot=dada_dpu_zc_select_slot(mask,n,p);
  int expect=-1;for(int i=0;i<int(n);i++)if(!(mask&(1u<<i))&&(!p||i!=2)){expect=i;break;}
  assert(slot==expect);
 }
 sc.zc_slots=3;sc.ready=true;sc.on_panel=true;sc.shown=-1;sc.buffer_bytes=128;
 assert(hakios_dada_scanout_hold_panel());sc.after_latch=4;
 assert(claim()==0&&claim()==1&&claim()==-1);
 sc.pending=true;sc.on_panel=false;sc.shown=0;sc.after_latch=0;
 assert(!await_scanout_flush(12000) && claim()==-1);
 confirmed=true;assert(await_scanout_flush(12000));assert(claim()==2);
 assert(!hakios_dada_scanout_hold_panel()&&!hakios_dada_scanout_panel());
 assert(!hakios_dada_scanout_buffer(128));
 hakios_dada_scanout_release_slot(2);
 assert(hakios_dada_scanout_hold_panel());hakios_dada_scanout_cancel_panel();assert(claim()==2);
 hakios_dada_scanout_release_slot(2);
 confirmed=false;assert(!hakios_dada_scanout_panel()&&sc.pending&&claim()==-1);
 confirmed=true;assert(hakios_dada_scanout_panel()&&!sc.pending&&claim()==-1);
 hakios_dada_scanout_release_slot(1);
 assert(hakios_dada_scanout_buffer(128)==mem+1 && claim()==-1);
 sc.pending=true;sc.on_panel=false;sc.shown=1;sc.after_latch=2;
 confirmed=false;assert(!await_scanout_flush(1)&&claim()==-1);
 confirmed=true;assert(await_scanout_flush(1)&&claim()==2);
 hakios_dada_scanout_release_slot(2);
 hakios_dada_scanout_release_slot(0);
 dada_drop_display_except(0);sc.after_latch=0;
 assert(sc.zc_claimed==0);
 std::thread a(contender),b(contender),c(contender);
 for(unsigned i=0;i<90000;i++){
  unsigned slot=i%3;
  if(dada_hold_display(1u<<slot)){
   assert(owners[slot].fetch_add(1)==0);
   assert(owners[slot].fetch_sub(1)==1);
   dada_drop_display_except(0);
  }
 }
 a.join();b.join();c.join();assert(sc.zc_claimed==0);
 puts("PASS 32 slot tables, panel/copy/timeout, four threads 180000 attempts");
}
