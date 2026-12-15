#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <thread>
#include <atomic>
#include <cstring>
#define GPU_BUFFERS 8192
struct MiniIOSurface { alignas(32) uint32_t sid; };
struct gpu_buffer {void *memory; MiniIOSurface *surface; uint16_t nextSurface;};
struct {uint64_t lookups, probes, hits;}gGPUStat;
struct Client {gpu_buffer fBuffers[GPU_BUFFERS];
	static_assert(GPU_BUFFERS <= 65535, "surface handle width");
	uint16_t fSurfaceHeads[256];
	uint32_t fSurfaceCount; /* under gGPULock after initialization */
	static unsigned surfaceKey(MiniIOSurface * s) {
		uintptr_t x = (uintptr_t)s >> 5;
		return (unsigned)((x ^ (x >> 8)) & 255u);
	}
	struct gpu_buffer * findSurface(MiniIOSurface * s, uint32_t * handle) {
		gGPUStat.lookups++;
		for (uint16_t h = fSurfaceHeads[surfaceKey(s)]; h; h = fBuffers[h - 1].nextSurface) {
			struct gpu_buffer * b = &fBuffers[h - 1];
			gGPUStat.probes++;
			if (b->surface == s && b->memory != NULL) {
				gGPUStat.hits++;
				*handle = h;
				return b;
			}
		}
		return NULL;
	}
	void indexSurface(struct gpu_buffer * b, MiniIOSurface * s) {
		uint16_t * head = &fSurfaceHeads[surfaceKey(s)];
		b->surface = s;
		b->nextSurface = *head;
		++fSurfaceCount;
		*head = (uint16_t)(b - fBuffers + 1);
	}
	void unindexSurface(struct gpu_buffer * b) {
		uint16_t * link = &fSurfaceHeads[surfaceKey(b->surface)];
		while (*link) {
			struct gpu_buffer * at = &fBuffers[*link - 1];
			if (at == b) {
				*link = b->nextSurface;
				--fSurfaceCount;
				b->nextSurface = 0;
				return;
			}
			link = &at->nextSurface;
		}
	}

};
static Client client,other;
static MiniIOSurface pool[2*GPU_BUFFERS];
static uint64_t linear;
void check(MiniIOSurface *s){
 uint32_t h=99999,expected=99999;
 gpu_buffer *match=nullptr;
 for(unsigned i=0;i<GPU_BUFFERS;i++){
  linear++;
  if(client.fBuffers[i].memory && client.fBuffers[i].surface==s){expected=i+1;match=client.fBuffers+i;break;}
 }
 assert(client.findSurface(s,&h)==match && h==expected);
}
void insert(unsigned n,MiniIOSurface *s){
 auto b=client.fBuffers+n; assert(!b->memory);
 b->memory=s;client.indexSurface(b,s);
}
void erase(unsigned n){
 auto b=client.fBuffers+n;assert(b->memory);
 client.unindexSurface(b);*b={};
}
void indexTest(){
 std::mt19937 rng(74);
 for(unsigned i=0;i<GPU_BUFFERS;i++)insert(i,pool+i);
 for(unsigned i=0;i<GPU_BUFFERS;i++)check(pool+i);
 uint32_t handle=0;
 assert(!other.findSurface(pool,&handle) && !handle);
 for(unsigned round=0;round<150000;round++){
  unsigned i=rng()%GPU_BUFFERS;
  if(client.fBuffers[i].memory)erase(i);
  else insert(i,pool+i+(rng()&1)*GPU_BUFFERS);
  check(pool+i);check(pool+i+GPU_BUFFERS);
 }
 for(unsigned i=0;i<GPU_BUFFERS;i++)if(client.fBuffers[i].memory)erase(i);
 assert(!client.fSurfaceCount);for(auto n:client.fSurfaceHeads)assert(n==0);
 printf("index: %llu reference lookups, %llu probes vs %llu linear checks; two clients isolated\n",
  (unsigned long long)gGPUStat.lookups-1,(unsigned long long)gGPUStat.probes,(unsigned long long)linear);
}
#define BUFFERS 3
#define BUFFERS_COPY 2
#define INTF(n) (n)
#define INTF_FRAME_COUNT 0
#define INTF_LINE_COUNT 1
#define say(...) ((void)0)
static unsigned scan_ack_probe_ms=0,scan_zc_cfg=1,frame,sleeps,edge;
static bool ack;
static bool flush_taken(uint32_t){return ack;}
static void IOSleep(int){if(++sleeps==edge) ++frame;}
static unsigned dpu(unsigned){return frame;}
static uint64_t mach_absolute_time(){return 0;}
static void absolutetime_to_nanoseconds(uint64_t n, uint64_t *out){*out=n;}
static struct {
 bool pending,ready,track_frame,on_panel,sample_latch;
 uint32_t zc_slots,zc_claimed,driver_slots,buffer_bytes,frame_before,intf,buffer_pa[3];
 uint64_t programmed_at,guards,guard_expired,waits_long,busy_panel;
 int shown;
 uint8_t *buffer[3];
}sc;
static void pipes_to_panel(){sc.on_panel=true;}
static bool
reserve_driver_slot(unsigned slot)
{
	uint32_t bit = 1u << slot;
	if (sc.driver_slots & bit) return true;
	if (__atomic_fetch_or(&sc.zc_claimed, bit, __ATOMIC_ACQ_REL) & bit) return false;
	sc.driver_slots |= bit;
	return true;
}
static bool
await_scanout_flush(uint32_t limit_us)
{
	if (!sc.pending) {
		return true;
	}
	if (!flush_taken(limit_us)) {
		sc.waits_long++;
		if (sc.waits_long <= 4 || sc.waits_long % 64 == 0) {
			say("waiting for a scanout flip timed out (%llu); buffers still held\n", sc.waits_long);
		}
		return false;
	}
	if (sc.track_frame && dpu(INTF(sc.intf) + INTF_FRAME_COUNT) == sc.frame_before) {
		/* Frame count is not a reliable release event in command mode.
		 * Keep this observation separate from actual CTL failure above. */
		sc.guards++;
		/* For matched comparisons, 3 restores the v74 delay. */
		for (uint32_t n = 0; n < scan_ack_probe_ms && n < 3; n++) {
			IOSleep(1);
			if (dpu(INTF(sc.intf) + INTF_FRAME_COUNT) != sc.frame_before) break;
		}
	}
	sc.track_frame = false;
	sc.pending = false;
	if (sc.driver_slots) {
		const uint32_t keep = 1u << (sc.on_panel ? 2u : (uint32_t)sc.shown);
		const uint32_t retire = sc.driver_slots & ~keep;
		sc.driver_slots &= keep;
		if (retire) __atomic_fetch_and(&sc.zc_claimed, ~retire, __ATOMIC_RELEASE);
	}
	if (sc.sample_latch) {
		uint64_t now, elapsed;
		absolutetime_to_nanoseconds(mach_absolute_time(), &now);
		absolutetime_to_nanoseconds(mach_absolute_time() - sc.programmed_at, &elapsed);
		say("latch: flip=%llu observed_us=%llu age_us=%llu frame=%u line=%u\n", sc.shows,
		    now / 1000, elapsed / 1000, dpu(INTF(sc.intf) + INTF_FRAME_COUNT), dpu(INTF(sc.intf) + INTF_LINE_COUNT));
		sc.sample_latch = false;
	}
	return true;
}
int
hakios_dada_scanout_claim_slot(uint32_t mapped_bytes, uint64_t *pa_out, uint8_t **kva_out, uint32_t *cap_out)
{
	if (scan_zc_cfg == 0u || !sc.ready || mapped_bytes == 0u || mapped_bytes > sc.buffer_bytes) return -1;
	uint32_t cur = __atomic_load_n(&sc.zc_claimed, __ATOMIC_RELAXED);
	for (;;) {
		uint32_t limit = sc.zc_slots > BUFFERS ? (uint32_t)BUFFERS : sc.zc_slots;
		if (__atomic_load_n(&sc.on_panel, __ATOMIC_ACQUIRE) && limit > BUFFERS_COPY) limit = BUFFERS_COPY;
		int slot = -1;
		for (uint32_t i = 0u; i < limit; i++) if ((cur & (1u << i)) == 0u) { slot = (int)i; break; }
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
void hakios_dada_scanout_release_slot(int slot)
{
	if (slot < 0 || (uint32_t)slot >= sc.zc_slots) return;
	__atomic_fetch_and(&sc.zc_claimed, ~(1u << (uint32_t)slot), __ATOMIC_RELEASE);
}
static bool
return_to_panel(bool ending)
{
	if (!sc.ready) {
		return true;
	}
	if (!await_scanout_flush(20000)) {
		return false;
	}
	/* Slot 2 aliases the boot framebuffer. Normal fallback may never write
	 * through a live IOSurface. The loader handoff runs after rendering stops. */
	if (!ending && sc.zc_slots == 3 && !reserve_driver_slot(2)) {
		if (++sc.busy_panel <= 4 || sc.busy_panel % 64 == 0)
			say("v74 panel busy=%llu slot=%d\n", sc.busy_panel, sc.shown);
		return false;
	}
	if (!sc.on_panel) {
		pipes_to_panel();
		sc.shown = -1;
		sc.pending = true;
	}
	return await_scanout_flush(40000);
}
int claim(){return hakios_dada_scanout_claim_slot(1024,nullptr,nullptr,nullptr);}
void scanTest(){
 sc.ready=true;sc.zc_slots=3;sc.buffer_bytes=2048;sc.on_panel=true;sc.shown=-1;
 assert(reserve_driver_slot(2));assert(claim()==0);assert(claim()==1);assert(claim()==-1);
 sc.on_panel=false;sc.pending=true;sc.shown=0;ack=false;
 assert(!await_scanout_flush(1)&&sc.pending&&sc.zc_claimed==7&&claim()==-1);
 ack=true;sc.track_frame=true;sc.frame_before=frame=0xffffffff;edge=2;
 assert(await_scanout_flush(1)&&!sc.pending&&sc.driver_slots==0&&sc.zc_claimed==3&&sleeps==0&&frame==0xffffffff&&sc.guards==1);
 assert(claim()==2);assert(!return_to_panel(false)&&!sc.on_panel&&sc.busy_panel==1);
 hakios_dada_scanout_release_slot(2);
 ack=false;assert(!return_to_panel(false)&&sc.pending&&sc.driver_slots==4&&sc.zc_claimed==7);
 ack=true;sc.track_frame=true;sc.frame_before=0xffffffff;frame=0;assert(return_to_panel(false)&&!sc.pending&&sc.on_panel&&sc.driver_slots==4);
 hakios_dada_scanout_release_slot(0);hakios_dada_scanout_release_slot(1);
 assert(sc.guards==1);assert(reserve_driver_slot(0));sc.pending=true;sc.on_panel=false;sc.shown=0;
 edge=99;sleeps=0;sc.track_frame=true;sc.frame_before=frame;
 assert(await_scanout_flush(1)&&sc.driver_slots==1&&sleeps==0&&sc.guards==2);
 scan_ack_probe_ms=3;sc.pending=true;sc.track_frame=true;sc.frame_before=frame=0xffffffff;edge=2;assert(await_scanout_flush(1)&&frame==0&&sleeps==2);scan_ack_probe_ms=0;assert(claim()==1);assert(claim()==2);assert(claim()==-1);
 assert(!reserve_driver_slot(1));assert(!reserve_driver_slot(2));
 // For each mask of active surfaces, the first available slot must be disjoint from any driver's reservation.
 for(unsigned mask=0;mask<8;mask++)for(unsigned i=0;i<3;i++){
  sc.zc_claimed=mask;sc.driver_slots=0;
  assert(reserve_driver_slot(i)==!(mask&(1u<<i)));
  int s=claim();
  assert(s==-1 || (i!=(unsigned)s && !(mask&(1u<<s))));
 }
 for(unsigned n=0;n<2000;n++){
  sc.zc_claimed=3;sc.driver_slots=0;int sid=-1;
  std::thread competitor([&]{sid=claim();});
  bool ok=reserve_driver_slot(2);
  competitor.join();
  assert((ok&&sid==-1)||(!ok&&sid==2));
 }
 puts("scan: timeout, retry, wrap, stopped counter, slot masks and 2000 concurrent claims passed");
}
static int uses,drops;
#define THREAD_UNINT 0
#define redwood_tl(...) ((void)0)
static void IOLockLock(void*){}
static void IOLockUnlock(void*){}
static void IOLockSleep(void*,void*,int){assert(false);}
static void MiniIOSurfaceSetKernelUse(MiniIOSurface*,int v){uses+=v;}
static void MiniIOSurfaceDrop(MiniIOSurface*){drops++;}
static bool hakios_dada_scanout_wait_latch(uint32_t limit){return await_scanout_flush(limit);}
struct IOMobileFramebuffer{
 bool fRetireStarted;void *fRetireLock;uint64_t fRetireDoneGen,fRetireGen,fScanZcPipeWait;
 MiniIOSurface *fScanDeferred;unsigned fScanDeferredCount;
 bool drainScanRetire();
};
bool
IOMobileFramebuffer::drainScanRetire(void)
{
	/* The presenter owns fLock. Retire at most one outstanding generation. */
	if (fRetireStarted && fRetireLock != NULL) {
		IOLockLock(fRetireLock);
		if (fRetireDoneGen != fRetireGen) {
			uint64_t waitBegan = mach_absolute_time();
			while (fRetireDoneGen != fRetireGen) {
				IOLockSleep(fRetireLock, &fRetireDoneGen, THREAD_UNINT);
			}
			fScanZcPipeWait += mach_absolute_time() - waitBegan;
		}
		IOLockUnlock(fRetireLock);
	}
	if (fScanDeferred != NULL) {
		const bool done = hakios_dada_scanout_wait_latch(20000);
		if (++fScanDeferredCount <= 4 || fScanDeferredCount % 64 == 0)
			redwood_tl("v74 retire retries=%u done=%u sid=%u\n", fScanDeferredCount, (unsigned)done, fScanDeferred->sid);
		if (!done) return false;
		MiniIOSurfaceSetKernelUse(fScanDeferred, -1);
		MiniIOSurfaceDrop(fScanDeferred);
		fScanDeferred = NULL;
	}
	return true;
}
int main(){
 indexTest();scanTest();
 for(bool async:{true,false}){
  IOMobileFramebuffer fb{};fb.fRetireStarted=async;fb.fRetireLock=&fb;
  fb.fScanDeferred=pool;sc.pending=true;ack=false;uses=1;drops=0;
  assert(!fb.drainScanRetire());assert(!fb.drainScanRetire());
  assert(fb.fScanDeferred==pool&&uses==1&&!drops);
  ack=true;assert(fb.drainScanRetire());assert(fb.drainScanRetire());
  assert(!fb.fScanDeferred&&!uses&&drops==1);
 }
 puts("retire: sync and async retry hold, single drop on recovery passed");
}
