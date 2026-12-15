#include <cstdint>
#include <cstddef>
#include <cassert>
#include <cstdio>
#include <vector>
#include <algorithm>
#include <random>
#include <functional>
#define NSEC_PER_USEC 1000ULL
#define GPU_ASK_AGAIN_US 150u
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
#define redwood_tl(...) ((void)0)
struct MiniIOSurface{uint32_t drawnOn[2],drawn;};
struct gpu_buffer{MiniIOSurface *surface;uint64_t generation;bool closed;};
using IOReturn=int;enum {kIOReturnSuccess=0,kIOReturnBadArgument=1,kIOReturnTimeout=2};
struct msm_gem_submit_bo{uint32_t flags,handle;uint64_t presumed;};
static uint64_t gGPURingSyncWaits,gGPURingSyncWaited,ringPeak,asyncWaiting,clockUs,finishUs;
static unsigned ringReuses,gGPURingSyncMs=3,ringRescans,ringSlow,ringTimeout,ringInvalid,retryParks,gGPURetryPark=1;
static unsigned asyncWaits,gGPUWaitSpinUs=250,spins,parks,reads,finished;
static bool gGPUReported,irq=true,rings=true,ready=true;
static bool redwood_gpu_ready(){return ready;}
static bool dada_gpu_rings(){return rings;}
static bool hakios_dada_gpu_fence_irq_active(){return irq;}
static void redwood_gpu_report(const char*){assert(false);}
static bool redwood_gpu_recover(){assert(false);return false;}
static int gGPULock=1;
#define GPU_PATIENCE_MS 5000
static unsigned displayRechecks,displayRejected;
static void IOLockUnlock(int){assert(gGPULock==1);--gGPULock;}
static void IOLockLock(int){assert(!gGPULock);++gGPULock;}
static bool tryBusy=false;
static bool IOLockTryLock(int v){if(tryBusy)return false;IOLockLock(v);return true;}
static void absolutetime_to_nanoseconds(uint64_t n,uint64_t *v){*v=n;}
static void nanoseconds_to_absolutetime(uint64_t n,uint64_t *v){*v=n;}
static uint64_t mach_absolute_time(){return 1000*clockUs++;}
static void delay_for_interval(unsigned n,uint64_t){assert(!gGPULock);clockUs+=n;}
static std::function<void()> post;
static std::vector<unsigned> events;
static bool perRing=false; static unsigned completeByRing[2];
static bool redwood_gpu_done(uint32_t n){
 if(perRing){auto a=completeByRing[n&1];return !n||(a&&int32_t(a-n)>=0);}
 ++reads;return !n || (finished && int32_t(finished-n)>=0);
}
static bool hakios_dada_gpu_wait_fence_irq(uint32_t n,uint64_t us){
 assert(!gGPULock);++parks;events.push_back(n);
 clockUs+=std::min<uint64_t>(std::min<uint64_t>(2000,us), finishUs>clockUs?finishUs-clockUs:0);
 if(clockUs>=finishUs){
  finished=n;if(perRing)completeByRing[n&1]=n;
  if(post)post();
 }
 return redwood_gpu_done(n);
}
struct RedwoodGPUUserClient{
 gpu_buffer *fBuffers; bool fYields=false;
 gpu_buffer *buffer(unsigned h){return h && h<=128 && !fBuffers[h-1].closed?&fBuffers[h-1]:nullptr;}
 IOReturn waitProducer(msm_gem_submit_bo*,uint32_t);
 bool waitOK(msm_gem_submit_bo *bo,uint32_t n){return waitProducer(bo,n)==kIOReturnSuccess;}
 void before(msm_gem_submit_bo*,uint32_t);
};
static inline uint32_t
redwood_gpu_wait_sleep_us(uint32_t attempt)
{
	if (attempt < 4u) {
		return 25u;
	}
	if (attempt < 10u) {
		return 60u;
	}
	return GPU_ASK_AGAIN_US;
}
static bool
gpuWaitLockFree(uint32_t fence, uint64_t timeout_us, bool retry = false)
{
	if (fence == 0 || redwood_gpu_done(fence)) {
		return true;
	}
	if (timeout_us == 0 || __atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) || !redwood_gpu_ready()) {
		return false;
	}
	uint64_t began = mach_absolute_time(), patience, spin_limit = 0;
	bool done = false;

	nanoseconds_to_absolutetime(timeout_us * NSEC_PER_USEC, &patience);
	const bool irq_wait = hakios_dada_gpu_fence_irq_active();
	uint32_t spin_us = MIN(gGPUWaitSpinUs, irq_wait ? 60u : 500u);
	if (retry && irq_wait && spin_us != 0 && gGPURetryPark) {
		spin_us = 0;
		__atomic_fetch_add(&retryParks, 1u, __ATOMIC_RELAXED);
	}
	if (spin_us != 0) {
		nanoseconds_to_absolutetime((uint64_t) spin_us * NSEC_PER_USEC, &spin_limit);
		if (spin_limit > patience) {
			spin_limit = patience;
		}
	}
	if (spin_limit != 0) {
		while (!__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) && redwood_gpu_ready()) {
			if (redwood_gpu_done(fence)) {
				done = true;
				break;
			}
			if (mach_absolute_time() - began >= spin_limit) {
				break;
			}
			++spins;
		}
	}
	for (uint32_t attempt = 0; !done && !__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) && redwood_gpu_ready(); attempt++) {
		uint64_t elapsed = mach_absolute_time() - began;
		if (elapsed >= patience) {
			break;
		}
		uint64_t rem_ns = 0;
		absolutetime_to_nanoseconds(patience - elapsed, &rem_ns);
		uint64_t rem_us = (rem_ns + NSEC_PER_USEC - 1u) / NSEC_PER_USEC;
		if (rem_us == 0u) {
			break;
		}
		if (hakios_dada_gpu_fence_irq_active()) {
			if (hakios_dada_gpu_wait_fence_irq(fence, rem_us)) {
				done = true;
				break;
			}
			continue;
		}
		uint32_t sleep_us = redwood_gpu_wait_sleep_us(attempt);
		if ((uint64_t) sleep_us > rem_us) {
			sleep_us = (uint32_t) rem_us;
		}
		delay_for_interval(sleep_us, NSEC_PER_USEC);
		if (redwood_gpu_done(fence)) {
			done = true;
			break;
		}
	}
	if (done || redwood_gpu_done(fence)) {
		__atomic_fetch_add(&asyncWaits, 1u, __ATOMIC_RELAXED);
		__atomic_fetch_add(&asyncWaiting, mach_absolute_time() - began, __ATOMIC_RELAXED);
		return true;
	}
	if (timeout_us >= 1000000ULL && !__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE)) {
		IOLockLock(gGPULock);
		if (!redwood_gpu_done(fence) && !__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE)) {
			redwood_gpu_report("no answer");
			bool still_dead = !redwood_gpu_recover();
			__atomic_store_n(&gGPUReported, still_dead, __ATOMIC_RELEASE);
		}
		IOLockUnlock(gGPULock);
		if (redwood_gpu_done(fence)) {
			return true;
		}
	}
	return false;
}
static inline uint32_t
redwood_dedup_fences(const uint32_t * in_fences, uint32_t in_count, uint32_t * out_fences)
{
	uint32_t out_n = 0;

	if (in_fences == NULL || out_fences == NULL) {
		return 0;
	}
	for (uint32_t i = 0; i < in_count; i++) {
		uint32_t f = in_fences[i];
		if (f == 0) {
			continue;
		}
		bool dup = false;
		for (uint32_t j = 0; j < out_n; j++) {
			if (out_fences[j] == f) {
				dup = true;
				break;
			}
		}
		if (!dup) {
			out_fences[out_n++] = f;
		}
	}
	return out_n;
}
static bool
gpuWaitListLockFree(const uint32_t * fences, unsigned count, uint64_t timeout_us)
{
	if (count == 1) return gpuWaitLockFree(fences[0], timeout_us);
	uint64_t began = mach_absolute_time();

	for (unsigned i = 0; i < count; i++) {
		if (fences[i] == 0 || redwood_gpu_done(fences[i])) {
			continue;
		}
		uint64_t ns = 0;
		absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
		uint64_t used_us = ns / NSEC_PER_USEC;
		uint64_t rem_us = used_us < timeout_us ? (timeout_us - used_us) : 0;
		if (!gpuWaitLockFree(fences[i], rem_us)) {
			return false;
		}
	}
	return true;
}
bool
oldPresent(MiniIOSurface * surface, uint64_t milliseconds)
{
	uint32_t fence = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);

	if (fence == 0 || false || !redwood_gpu_ready()) {
		return true;
	}
	uint32_t raw[2] = { fence, 0 };
	uint32_t dedup[2] = { 0, 0 };
	uint32_t n = 1;
	if (dada_gpu_rings()) {
		IOLockLock(gGPULock);
		raw[0] = surface->drawnOn[0];
		raw[1] = surface->drawnOn[1];
		IOLockUnlock(gGPULock);
		n = redwood_dedup_fences(raw, 2, dedup);
	} else {
		dedup[0] = fence;
	}
	return n == 0 || gpuWaitListLockFree(dedup, n, milliseconds * 1000ULL);
}
bool
MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds)
{
	if (__atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE) == 0) return true;
	if (false || !redwood_gpu_ready()) return false;
	const uint64_t start = mach_absolute_time();
	const uint64_t budget = MIN(milliseconds, (uint64_t)GPU_PATIENCE_MS) * 1000ULL;
	uint64_t used = 0;
	for (;;) {
		uint32_t raw[2], dedup[2];
		/* A zero deadline may be a last-moment check under the presenter's
		 * lock. Never take a blocking GPU lock in that case. */
		if (budget == 0) {
			if (!IOLockTryLock(gGPULock)) break;
		} else {
			IOLockLock(gGPULock);
		}
		const uint32_t stamp = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
		if (dada_gpu_rings()) {
			raw[0] = surface->drawnOn[0];
			raw[1] = surface->drawnOn[1];
		} else {
			raw[0] = stamp;
			raw[1] = 0;
		}
		IOLockUnlock(gGPULock);
		const uint32_t n = redwood_dedup_fences(raw, 2, dedup);
		if (!n || !gpuWaitListLockFree(dedup, n, budget - used)) break;
		if (stamp == __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE)) return true;
		__atomic_fetch_add(&displayRechecks, 1u, __ATOMIC_RELAXED);
		uint64_t ns;
		absolutetime_to_nanoseconds(mach_absolute_time() - start, &ns);
		used = ns / NSEC_PER_USEC;
		if (used >= budget) break;
	}
	__atomic_fetch_add(&displayRejected, 1u, __ATOMIC_RELAXED);
	return false;
}
IOReturn
RedwoodGPUUserClient::waitProducer(struct msm_gem_submit_bo *bos, uint32_t count)
{
	uint64_t start = 0, elapsed = 0, spent = 0;
	const uint64_t soft = (uint64_t)MIN(gGPURingSyncMs, 250u) * 1000ULL;
	const uint64_t budget = 250000ULL;
	bool waited = false, ok = false, invalid = false;
	for (;;) {
		if (fBuffers == NULL || !redwood_gpu_ready() || gGPUReported || !dada_gpu_rings()) break;
		uint32_t newest = 0;
		for (uint32_t i = 0; i < count; ++i) {
			struct gpu_buffer *b = buffer(bos[i].handle);
			/* The caller owns this copyin array. Its presumed addresses are unused.
			 * No pointer crosses a lock drop, even if a handle is recycled in place. */
			if (!b || (waited && bos[i].presumed != b->generation)) {
				invalid = true;
				break;
			}
			if (!waited) bos[i].presumed = b->generation;
			if (!b->surface) continue;
			/* A compositor read must finish before the application overwrites
			 * the same storage.  Only consider previously submitted work on the
			 * other ring.  No same-ring wait is ever introduced. */
			uint32_t ticket = b->surface->drawnOn[fYields ? 0u : 1u];
			if (ticket && (!newest || (int32_t)(ticket - newest) > 0)) newest = ticket;
		}
		if (invalid) break;
		if (!newest || redwood_gpu_done(newest)) { ok = true; break; }
		if (!waited) {
			start = mach_absolute_time();
			waited = true;
		} else {
			absolutetime_to_nanoseconds(mach_absolute_time() - start, &elapsed);
			if (elapsed / NSEC_PER_USEC >= budget) break;
		}
		const uint64_t remaining = budget - elapsed / NSEC_PER_USEC;
		IOLockUnlock(gGPULock);
		const bool done = gpuWaitLockFree(newest, remaining);
		IOLockLock(gGPULock);
		ringRescans++;
		if (!done && !redwood_gpu_done(newest)) break;
	}
	if (waited) {
		spent = mach_absolute_time() - start;
		gGPURingSyncWaits++;
		if (fYields) ringReuses++;
		gGPURingSyncWaited += spent;
		absolutetime_to_nanoseconds(spent, &elapsed);
		if (elapsed / NSEC_PER_USEC >= soft) ringSlow++;
		ringPeak = MAX(ringPeak, elapsed / NSEC_PER_USEC);
	}
	if (invalid) {
		ringInvalid++;
	} else if (!ok) {
		if (++ringTimeout <= 4 || ringTimeout % 64 == 0)
			redwood_tl("v75 producer blocked count=%u waited_us=%llu\n", ringTimeout, elapsed / NSEC_PER_USEC);
	}
	return ok ? kIOReturnSuccess : (invalid ? kIOReturnBadArgument : kIOReturnTimeout);
}
void RedwoodGPUUserClient::before(msm_gem_submit_bo *bos,uint32_t count){
	if (gGPURingSyncMs != 0 && !fYields && dada_gpu_rings()) {
		/*
		 * v38 (nx789j wave22): collapse all in-flight Ring-1 surface fences into the single newest
		 * Ring-1 FIFO ticket (no 16-fence cap) and wait completely lock-free outside gGPULock.
		 */
		uint32_t newest_r1 = 0;
		for (uint32_t i = 0; i < count; i++) {
			struct gpu_buffer * b = buffer(bos[i].handle);
			if (b != NULL && b->surface != NULL) {
				uint32_t f1 = b->surface->drawnOn[1];
				if (f1 != 0 && f1 != newest_r1 && !redwood_gpu_done(f1)) {
					if (newest_r1 == 0 || (int32_t)(f1 - newest_r1) > 0) {
						newest_r1 = f1;
					}
				}
			}
		}
		if (newest_r1 != 0) {
			uint64_t waited = mach_absolute_time();
			uint64_t limit_us = (uint64_t)MIN(gGPURingSyncMs, 250u) * 1000ULL;
			IOLockUnlock(gGPULock);
			(void)gpuWaitLockFree(newest_r1, limit_us);
			IOLockLock(gGPULock);
			gGPURingSyncWaits++;
			gGPURingSyncWaited += mach_absolute_time() - waited;
		}
	}

}
int main(){
 MiniIOSurface surf[128]{};
 gpu_buffer b[128]{};msm_gem_submit_bo bo[128]{};
 RedwoodGPUUserClient c{b};
 for(unsigned i=0;i<128;++i){b[i].surface=surf+i;bo[i].handle=i+1;}
 assert(c.waitOK(bo,128)&&!parks);
 surf[0].drawnOn[1]=1;finishUs=6000;
 c.before(bo,1);
 assert(!redwood_gpu_done(1)&&clockUs<finishUs&&gGPULock);
 clockUs=0;assert(c.waitOK(bo,1)&&redwood_gpu_done(1)&&clockUs>=6000&&ringSlow==1);
 puts("6 ms producer: reproduced early return in v74, v75 waits for completion");
 finished=0;surf[0].drawnOn[1]=3;finishUs=clockUs+200;
 post=[&](){if(finished==3){surf[1].drawnOn[1]=5;finishUs=clockUs+200;}};
 assert(c.waitOK(bo,2)&&finished==5&&gGPULock);post={};
 finished=0;surf[0].drawnOn[1]=7;finishUs=clockUs+400;
 post=[&](){++b[1].generation;};
 assert(c.waitProducer(bo,2)==kIOReturnBadArgument&&ringInvalid==1&&gGPULock);
 post={};assert(c.waitOK(bo,2));
 finished=0;finishUs=clockUs+400;post=[&](){b[0].closed=true;};
 assert(c.waitProducer(bo,2)==kIOReturnBadArgument&&ringInvalid==2&&gGPULock);
 post={};b[0].closed=false;assert(c.waitOK(bo,2));
 puts("handle recycled and released during unlocked wait: rejected, new request valid");
 finished=0;surf[0].drawnOn[1]=0xffffffff;surf[1].drawnOn[1]=1;finishUs=clockUs+200;
 assert(c.waitOK(bo,2)&&finished==1);
 std::mt19937 rng(75);
 for(unsigned i=0;i<128;i++)surf[i].drawnOn[1]=2*i+3;
 for(unsigned n=0;n<2000;n++){
  std::shuffle(bo,bo+128,rng);finished=0;finishUs=clockUs+500;
  events.clear();assert(c.waitOK(bo,128)&&finished==257&&gGPULock);
  assert(events.size()==1&&events[0]==257);
 }
 puts("FIFO, wrap, revalidation, 2000 input permutations passed");
 finishUs=clockUs+500000;finished=0;uint64_t t=clockUs;
 assert(c.waitProducer(bo,128)==kIOReturnTimeout&&gGPULock&&clockUs-t<=250010&&ringTimeout==1);
 finishUs=clockUs+4000;post=[&](){surf[127].drawnOn[1]+=2;finishUs=clockUs+4000;};
 t=clockUs;assert(!c.waitOK(bo,128)&&gGPULock&&clockUs-t<=250010);post={};
 ready=false;assert(!c.waitOK(bo,128)&&gGPULock);ready=true;
 gGPUReported=true;assert(!c.waitOK(bo,128)&&gGPULock);gGPUReported=false;
 rings=false;assert(!c.waitOK(bo,128)&&gGPULock);rings=true;
 puts("stalled producer, continuous replacement, GPU unavailable, failed ring: no unsafe submit");
 IOLockUnlock(gGPULock);
 IOLockLock(gGPULock);perRing=true; c.fYields=true;post={};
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
 MiniIOSurface screen{};
 assert(MiniIOSurfaceDrawn(&screen,0));
 for (bool dual:{false,true}){
  rings=dual;
  for(bool current:{false,true}){
   screen={{2,0},2};finished=0;finishUs=clockUs+500;
   post=[&](){if (finished==2){screen.drawnOn[1]=3;screen.drawn=3;finishUs=clockUs+1000;}};
   assert(current?MiniIOSurfaceDrawn(&screen,5):oldPresent(&screen,5));
   assert(finished==(current?3u:2u)&&!gGPULock);post={};
  }
 }
 assert(displayRechecks==2);
 perRing=true;screen={{42,7},42};events.clear();
 completeByRing[0]=42;completeByRing[1]=5;finishUs=clockUs+400;
 assert(!MiniIOSurfaceDrawn(&screen,0)&&events.empty());
 assert(MiniIOSurfaceDrawn(&screen,2)&&events.size()==1&&events.back()==7);
 screen={{44,7},44};finishUs=clockUs+500;
 assert(!MiniIOSurfaceDrawn(&screen,0));assert(MiniIOSurfaceDrawn(&screen,3)&&events.back()==44);
 perRing=false;assert(displayRejected==2);displayRejected=0;
 puts("display: independent rings and pending recheck at zero deadline passed");
 screen={{12,0},12};finished=0;finishUs=clockUs+1500;
 post=[&](){screen.drawn+=2;screen.drawnOn[0]=screen.drawn;finishUs=clockUs+1500;};
 t=clockUs;assert(!MiniIOSurfaceDrawn(&screen,5)&&!gGPULock&&clockUs-t<5020&&displayRejected==1);
 post={};assert(!MiniIOSurfaceDrawn(&screen,0));
 finished=screen.drawn;assert(MiniIOSurfaceDrawn(&screen,0));
 tryBusy=true;assert(!MiniIOSurfaceDrawn(&screen,0)&&!gGPULock);tryBusy=false;
 puts("display: contended zero-deadline check never takes a blocking GPU lock");
 ready=false;assert(!MiniIOSurfaceDrawn(&screen,500));ready=true;
 puts("display: v74 accepts superseded fence, v75 waits latest on 1 and 2 rings, bounded churn, zero timeout and GPU unavailable passed");
 finished=0;finishUs=clockUs+10000;spins=parks=reads=retryParks=0;
 assert(!gpuWaitLockFree(555,500,false));unsigned first=spins,before=reads;
 assert(first>0&&parks);spins=parks=reads=0;
 assert(!gpuWaitLockFree(555,500,true));assert(!spins&&parks&&retryParks==1);
 printf("simulated 500 us IRQ timeout: poll checks %u -> %u on retry; yield cycles %u -> %u\n",before,reads,first,spins);
 finishUs=clockUs+350;assert(gpuWaitLockFree(555,500,true));
 unsigned keep=parks;assert(gpuWaitLockFree(555,0,true)&&parks==keep);
 assert(!gpuWaitLockFree(557,0,true)&&parks==keep);
 irq=false;spins=0;assert(!gpuWaitLockFree(557,500,true)&&spins>0&&parks==keep);
 irq=true;gGPURetryPark=0;finishUs=clockUs+450;spins=0;
 assert(gpuWaitLockFree(557,500,true)&&spins>0);
 puts("retry success, zero deadline, IRQ-off and opt-out regression checks passed");
}
