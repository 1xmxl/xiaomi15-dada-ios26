/*
 * RedwoodGPU: the phone's Adreno for programs to draw with.
 *
 * bsd/dev/redwood_adreno.c wakes the GPU and, with boot-arg adreno_keep=1, keeps it on and
 * starts this service. A program that opens it speaks the interface of Linux's msm DRM driver,
 * the one Mesa's freedreno knows: every request of that interface is a call of the user client
 * with the request's number as the selector and the request's structure passed in and back
 * (userland: tools/mesa/redwood-drm, which stands in for libdrm inside Mesa). What Linux does
 * with mmap() on the device is the client memory of the type that is the buffer's handle.
 *
 * What there is of the interface is what freedreno uses to draw: parameters, buffers (made,
 * told their address in the GPU's address space, mapped, given back), submission of command
 * buffers, and waiting for one to be done. A buffer is wired kernel memory entered into the 3D
 * core's SMMU context; it is zero when made, and write-combined: what the program writes goes to
 * memory, where the GPU reads it, and not into this processor's cache (as Linux maps them for
 * freedreno; boot-arg gpu_cached=1 makes them ordinary memory, pushed out of the cache whenever
 * the GPU is given something to do: see submit()).
 *
 * One request is not Linux's: a buffer that is the memory of an IOSurface (surfaceBuffer()), for
 * drawing into what the display shows and for reading pictures where other programs have drawn
 * them. Linux hands such memory around as file descriptors; here it has a name already. That
 * memory is ordinary, cached memory, which everybody else reads and writes as such.
 *
 * Not here yet: interrupts (waiting is asking again five times a millisecond), more than one
 * program's worth of care (every client's buffers are in the one address space; a client that
 * goes takes its own away), fences and buffers as file descriptors. A GPU that has stopped
 * answering is reported (redwood_gpu_report()) and, with boot-arg gpu_recover=1, reset and
 * started again, so that the submission that hung is all that is lost: what that does and
 * which source says so is at redwood_gpu_recover() in bsd/dev/redwood_adreno.c. Without the
 * boot-arg it stays stopped and nothing is waited for again.
 */

#include <IOKit/IOLib.h>
#include <IOKit/IOLocks.h>
#include <IOKit/IOKitKeys.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOSubMemoryDescriptor.h>
#include <kern/clock.h>
#include <kern/thread.h>
#include <mach/mach_time.h>
#include <mach/vm_param.h>
#include <sys/systm.h>

#include "MiniIOSurface.h"
#include <vm/vm_kern_xnu.h>             /* dada: kmem_alloc for the allocation diagnostic (gemNew) */
extern "C" unsigned int vm_page_free_count, vm_page_wire_count;

extern "C" void redwood_tl(const char * format, ...) __printflike(1, 2);

extern "C" {
/* bsd/dev/redwood_adreno.c ("the GPU kept on"; declared in bsd/sys/redwood_input.h, which is not seen from here) */
bool redwood_gpu_ready(void);
bool redwood_gpu_parameter(uint32_t which, uint64_t * value);
uint64_t redwood_gpu_address(uint64_t size);
void redwood_gpu_address_free(uint64_t address, uint64_t size);
void redwood_gpu_space(uint64_t * used, uint32_t * live, uint64_t * largest, unsigned * holes, unsigned * most,
    uint64_t * lost, uint32_t * refused);
extern uint32_t gpu_va;                 /* boot-arg gpu_va: 0 as before, 1 describe the addresses, 2 also guard them */
bool redwood_gpu_map(uint64_t address, uint64_t phys, bool read_only);
bool dada_gpu_map_coherent(uint64_t address, uint64_t phys, uint64_t size, bool read_only);
bool hakios_dada_gpu_coherent_ready(void);
bool hakios_dada_gpu_fence_irq_active(void);
bool hakios_dada_gpu_wait_fence_irq(uint32_t ticket, uint64_t timeout_us);
void redwood_gpu_mapped(void);
void redwood_gpu_unmap(uint64_t address, uint64_t size);
void redwood_gpu_to_memory(void * start, uint64_t size);
void dada_gpu_flush_cache_range(void *start, uint64_t size);
uint64_t dada_gpu_contiguous_groups(void);
uint32_t redwood_gpu_submit(const uint64_t * addresses, const uint32_t * words, uint32_t count);
extern uint32_t gpu_log;
bool redwood_gpu_done(uint32_t fence);
uint32_t redwood_gpu_last(void);
void redwood_gpu_worked(uint64_t * microseconds, uint32_t * submissions, uint32_t by[7]);
void redwood_gpu_report(const char * why);
bool redwood_gpu_recover(void);
void redwood_gpu_stop(void);

/*
 * bsd/dev/hakios_dada_gpu.c, boot-arg dadagpu_preempt: two rings, backboardd's (0) preempting everybody else's (1).
 * A fence is then a ticket whose lowest bit is its ring; redwood_gpu_done() still answers for any one of them, but a
 * later ticket being done says nothing about an earlier one of the other ring, nor redwood_gpu_last() about the other
 * ring's last. Without the boot-arg (or on the redwood) dada_gpu_rings() is false and none of this changes anything.
 */
bool dada_gpu_rings(void);
uint32_t dada_gpu_last_on(uint32_t ring);
void dada_gpu_next_ring(uint32_t ring);
bool hakios_dada_gpu_ready(void);
bool dada_gpu_map_range(uint64_t address, uint64_t phys, uint64_t size, bool read_only);
void dada_gpu_unmap_deferred(uint64_t address, uint64_t size);
void dada_gpu_tlb_flush(void);

void RedwoodGPUStart(void);
void RedwoodGPUStop(void);
void MiniIOMobileFramebufferShow(const uint8_t * pixels, uint32_t width, uint32_t height, uint32_t rowBytes);
}

/* Linux's include/uapi/drm/msm_drm.h and drm.h: the requests' numbers and structures. */
enum {
	kDrmGemClose            = 0x09,
	kMsmGetParam            = 0x40,
	kMsmSetParam            = 0x41,
	kMsmGemNew              = 0x42,
	kMsmGemInfo             = 0x43,
	kMsmGemCpuPrep          = 0x44,
	kMsmGemCpuFini          = 0x45,
	kMsmGemSubmit           = 0x46,
	kMsmWaitFence           = 0x47,
	kMsmGemMadvise          = 0x48,
	kMsmSubmitQueueNew      = 0x4a,
	kMsmSubmitQueueClose    = 0x4b,
	kMsmSubmitQueueQuery    = 0x4c,
	kRedwoodHost            = 0x7c,         /* ours: pages of the caller's own memory as a buffer (Metal's no-copy buffers) */
	kRedwoodGPUWorked       = 0x7d,         /* ours: how long the 3D core itself has worked, and on how many */
	kRedwoodSurface         = 0x7e,         /* ours: an IOSurface's memory as a buffer */
	kRedwoodShow            = 0x7f,         /* ours: pixels of the caller's onto the panel, to see a test's result */
};

struct msm_timespec {
	int64_t seconds, nanoseconds;           /* of the clock that goes on while the machine sleeps */
};
struct msm_param {
	uint32_t pipe, param;
	uint64_t value;
	uint32_t len, pad;
};
struct msm_gem_new {
	uint64_t size;
	uint32_t flags, handle;
};
struct msm_gem_info {
	uint32_t handle, info;
	uint64_t value;
	uint32_t len, pad;
};
struct msm_gem_cpu_prep {
	uint32_t handle, op;
	struct msm_timespec timeout;
};
struct msm_gem_submit_cmd {
	uint32_t type, submit_idx, submit_offset, size, pad, nr_relocs;
	uint64_t relocs;
};
struct msm_gem_submit_bo {
	uint32_t flags, handle;
	uint64_t presumed;
};
struct msm_gem_submit {
	uint32_t flags, fence, nr_bos, nr_cmds;
	uint64_t bos, cmds;
	int32_t fence_fd;
	uint32_t queueid;
	uint64_t in_syncobjs, out_syncobjs;
	uint32_t nr_in_syncobjs, nr_out_syncobjs, syncobj_stride, pad;
};
struct msm_wait_fence {
	uint32_t fence, flags;
	struct msm_timespec timeout;
	uint32_t queueid;
};
struct msm_gem_madvise {
	uint32_t handle, madv, retained;
};
struct msm_submitqueue {
	uint32_t flags, prio, id;
};
struct msm_submitqueue_query {
	uint64_t data;
	uint32_t id, param, len, pad;
};
struct drm_gem_close {
	uint32_t handle, pad;
};
/*
 * kRedwoodHost: `bytes` of the caller's memory from `address` (both 4 KB aligned) as a buffer: the pages are wired and entered
 * into the GPU's address space for as long as the buffer is there, and pushed out of the cache before every submission that
 * names the buffer (the memory is the program's ordinary, cached memory). Back: the buffer.
 */
struct redwood_host {
	uint64_t address;
	uint64_t bytes;
	uint32_t handle;
	uint32_t flags;                         /* MSM_BO_GPU_READONLY, or 0 */
};
#define GPU_BUFFER_COHERENT     0x20000000u     /* driver-allocated, cacheable on the CPU and the SMMU */
#define GPU_BUFFER_HOST         0x40000000u     /* in gpu_buffer.flags: a kRedwoodHost buffer (never kept for another) */

struct redwood_surface {
	uint32_t surface;                       /* the IOSurface's ID */
	uint32_t handle;                        /* kRedwoodDescribe: no buffer is wanted; else, back: the buffer, */
	uint64_t size;                          /* how big it is, */
	uint32_t offset, rowBytes;              /* where the pixels start in it and how long a row of them is, */
	uint32_t width, height, pixelFormat, planes;    /* and what they are */
};
struct redwood_show {
	uint64_t pixels;
	uint32_t width, height, rowBytes, pad;
};
/*
 * kRedwoodGPUWorked: the GPU's own side of a measurement a program makes with its own clock.
 *
 * A program timing this driver (userland/src/metal_drv_test.m --time) can measure only wall
 * time: the whole of a draw, which is its own work, this ioctl, the submission, the core's
 * execution and the wait. Nothing it can reach says how much of that was the core -- and the
 * kernel has known all along, because bsd/dev/redwood_adreno.c times every submission off
 * CP_ALWAYS_ON_COUNTER (19.2 ticks a microsecond) and until now only ever printed it. This
 * request hands the same three numbers to the program, so the subtraction happens where the
 * two halves are both in hand instead of in whoever reads the log afterwards.
 *
 * It RESETS what it reports, which is redwood_gpu_worked()'s own contract ("since this was
 * last asked") and is what makes it useful: a caller reads once to zero the counters, does the
 * work it wants to price, and reads again. Two consequences, and they are the whole of the
 * sharp edge: two programs asking at once each get a part of the truth, and the kernel's own
 * five-second report in submit() below shares the same counters -- so a boot that reads this
 * will see gaps in those lines, and that is expected rather than a fault.
 */
struct redwood_worked {
	uint64_t microseconds;                  /* the core's own time on the submissions counted here */
	uint32_t submissions;                   /* how many of them it timed; 0 means nothing finished since */
	uint32_t by[7];                         /* ... of which under 0.1, 0.25, 0.5, 1, 2, 4 ms, and longer */
};

#define kRedwoodDescribe        0xffffffffu

#define MSM_INFO_GET_OFFSET     0
#define MSM_INFO_GET_IOVA       1
#define MSM_INFO_SET_NAME       2
#define MSM_INFO_SET_IOVA       4
#define MSM_INFO_GET_FLAGS      5
#define MSM_BO_GPU_READONLY     0x00000002
#define MSM_PREP_NOSYNC         0x04
#define MSM_SUBMIT_CMD_BUF      1
#define MSM_SUBMIT_FENCE_FD_OUT 0x20000000

#define GPU_BUFFERS             8192            /* a client's, at most */
#define GPU_BUFFER_MAX          (512u << 20)
#define GPU_SUBMIT_CMDS         128
#define GPU_SUBMIT_BOS          8192
#define GPU_SUBMIT_BO_TRACK     0x8000u         /* a submission's buffer flag (Turnip's darwin transport): named for the surface's
                                                 * "drawn" mark only, not to be pushed out of the cache here (the plugin does) */
#define GPU_PATIENCE_MS         5000            /* for a buffer or a submission that somebody waits for without a limit */
#define GPU_ASK_AGAIN_US        150             /* while waiting for the core: how long between two looks at how far it is */
#define GPU_PUSH_AGAIN_MS       16              /* a surface is pushed out of the cache again for a submission this long after the last (4 ms was 8 MB a submission, 2.4 GB/s on the home screen; 100 ms left a writer that does not say so stale for a tenth of a second, black or old blocks that flicker: one frame) */

static IOLock * gGPULock;                       /* around everything that is the GPU's (redwood_gpu_...) */
static bool gGPUReported;
static TUNABLE(uint32_t, gGPUFencePollFast, "gpu_fence_poll_fast", 1);
static TUNABLE(uint32_t, gGPUWaitSpinUs, "gpu_wait_spin_us", 250);
static TUNABLE(uint32_t, gGPUSurfaceCoherent, "gpu_surface_coherent", 0);
static TUNABLE(uint32_t, gGPUHostCoherent, "gpu_host_coherent", 0);
/* Turnip rw_call_inner builds selector 0x47 from CLOCK_UPTIME_RAW. */
static TUNABLE(uint32_t, gGPUFenceUptime, "gpu_fence_uptime", 1);
static TUNABLE(uint32_t, gGPUFenceClockTrace, "gpu_fence_clock_trace", 0);
static TUNABLE(uint32_t, gGPUFenceCounters, "gpu_fence_counters", 0);
static TUNABLE(uint32_t, gGPUHostReadOnlyCache, "gpu_host_ro_cache", 1);
static bool gGPUCoherent;
static bool gGPUCached;                         /* boot-arg gpu_cached=1 */
/*
 * boot-arg gpu_fair_ms=N: the GPU has one ring and no preemption, so a program that hands it frame after frame (the wallpaper's
 * 40-55 ms ones, widgets) has the window server's frames wait behind all of them. Every program but the window server
 * (backboardd) then submits only once its last submission is done, or N milliseconds have gone by: at most one of its
 * submissions is ahead of the window server's next. (0: off.)
 */
static uint32_t gGPUFairMs;
static TUNABLE(uint32_t, gGPURingSyncMs, "gpu_ring_sync_ms", 3);
extern "C" void hakios_cputop_start(void);
static uint64_t gGPUFairWaits, gGPUFairWaited;
static uint64_t gGPURingSyncWaits, gGPURingSyncWaited;  /* submissions that waited so, and for how long together (absolute time) */
static TUNABLE(uint32_t, gGPUClientSnapshot, "gpu_client_snapshot", 1);
static bool gGPUSaidSetIova;                    /* MSM_INFO_SET_IOVA has been refused out loud once */

/* What the last seconds' submissions were and cost here, for the log. */
static struct {
	uint64_t since, flushing, waiting, taking;      /* times of the processor's clock */
	uint64_t hostTrackedBytes;
	uint64_t hostReadOnlyBytes;
	uint64_t hostFlushedBytes;
	uint64_t flushed;                       /* bytes sent out of the cache */
	uint32_t submissions, commands, buffers, surfaces, waits, over, maxBO, maxCmd;
	uint32_t made, given_again;             /* buffers of their own made for programs, and of those kept ones given again */
	uint64_t making;                        /* ... and the time it took to make the others */
	uint32_t lookups, probes, hits;
} gGPUStat;
/* The lock-free fence waiter runs concurrently with the periodic stats reset. */
static uint32_t asyncOver;
/* One relaxed increment per expired timed wait. Disjoint buckets make
 * the total, <=500us, and retry counters consistent at the snapshot. */
static uint32_t deadlineMisses[4];
static inline void
countDeadlineMiss(uint64_t us, bool retry)
{
	const unsigned bin = (retry ? 2u : 0u) | (us <= 500u ? 1u : 0u);
	__atomic_fetch_add(&deadlineMisses[bin], 1u, __ATOMIC_RELAXED);
}

struct DeadlineSnapshot {
	uint32_t total, shortCount, retries, shortRetries;
};
static inline DeadlineSnapshot
takeDeadlineSnapshot(void)
{
	uint32_t bins[4];
	for (unsigned i = 0; i < 4; ++i)
		bins[i] = __atomic_exchange_n(&deadlineMisses[i], 0u, __ATOMIC_RELAXED);
	return {bins[0] + bins[1] + bins[2] + bins[3], bins[1] + bins[3],
	    bins[2] + bins[3], bins[3]};
}

/* A poller can be preempted between reading the ticket and the
 * clock. Use a per-ring sequence. Do not spin behind another observer.
 * Protocol data is atomic. Only the rare diagnostic uses gGPULock. */
struct __attribute__((aligned(64))) StallWatch {
	uint64_t sequence, since, reportedSequence;
	uint32_t ticket;
};
static StallWatch stallWatch[2];
static void
observeStall(uint32_t ticket, unsigned ring)
{
	StallWatch &watch = stallWatch[ring];
	uint64_t seq = __atomic_load_n(&watch.sequence, __ATOMIC_ACQUIRE);
	if (seq & 1u) return;
	if (__atomic_load_n(&watch.ticket, __ATOMIC_RELAXED) != ticket) {
		if (!__atomic_compare_exchange_n(&watch.sequence, &seq, seq + 1u, false,
		    __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) return;
		__atomic_store_n(&watch.since, mach_absolute_time(), __ATOMIC_RELAXED);
		__atomic_store_n(&watch.ticket, ticket, __ATOMIC_RELEASE);
		__atomic_store_n(&watch.sequence, seq + 2u, __ATOMIC_RELEASE);
		return;
	}
	const uint64_t since = __atomic_load_n(&watch.since, __ATOMIC_RELAXED);
	const uint64_t now = mach_absolute_time();
	if (now < since) return;
	uint64_t ns;
	absolutetime_to_nanoseconds(now - since, &ns);
	if (ns < 3000ULL * NSEC_PER_MSEC) return;
	__atomic_thread_fence(__ATOMIC_ACQUIRE);
	if (seq != __atomic_load_n(&watch.sequence, __ATOMIC_RELAXED)) return;
	if (!__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) &&
	    __atomic_load_n(&watch.reportedSequence, __ATOMIC_RELAXED) != seq) {
		IOLockLock(gGPULock);
		if (seq == __atomic_load_n(&watch.sequence, __ATOMIC_ACQUIRE) &&
		    __atomic_load_n(&watch.reportedSequence, __ATOMIC_RELAXED) != seq &&
		    !redwood_gpu_done(ticket)) {
			__atomic_store_n(&watch.reportedSequence, seq, __ATOMIC_RELAXED);
			redwood_gpu_report("fence stalled >=3s");
		}
		IOLockUnlock(gGPULock);
	}
	delay_for_interval(200, NSEC_PER_USEC);
}

static uint32_t asyncWaits, fenceZero, fenceZeroExpired, fenceTimed, fenceTimedExpired, cpuPrepExpired;
static uint64_t asyncWaiting;
static uint32_t v73PrepBusy;
/* A retry of a wait which already exhausted its budget should park on the
 * hardware interrupt immediately. This hint may race: no hint completes a fence. */
static uint32_t retryFence[2], retryParks;
static uint32_t ringReuses;
static uint32_t ringRescans, ringSlow, ringTimeout, ringInvalid;
static uint64_t ringPeak;
static TUNABLE(uint32_t, gGPURetryPark, "gpu_retry_park", 1);

/* Wait for the 3D core to be done with submission `fence`; with the lock held, which is let go of while waiting. */
static bool
gpuWait(uint32_t fence, uint64_t milliseconds)
{
	/* A zero timeout checks the fence once while retaining the lock. */
	if (gGPUFencePollFast && milliseconds == 0) {
		return redwood_gpu_done(fence);
	}
	uint64_t began = mach_absolute_time(), patience;

	nanoseconds_to_absolutetime(milliseconds * NSEC_PER_MSEC, &patience);
	for (bool waited = false;; waited = true) {
		if (redwood_gpu_done(fence)) {
			if (waited) {
				gGPUStat.waits++;
				gGPUStat.waiting += mach_absolute_time() - began;
			}
			return true;
		}
		if (mach_absolute_time() - began >= patience || gGPUReported) {
			break;                  /* (a GPU that has stopped answering is not waited for again) */
		}
		IOLockUnlock(gGPULock);
		delay_for_interval(GPU_ASK_AGAIN_US, NSEC_PER_USEC);
		IOLockLock(gGPULock);
	}
	/*
	 * A wait of a second or more that came to nothing: the core has stopped answering. What it
	 * and its SMMU context say is put down, and then, with boot-arg gpu_recover=1, the core is
	 * reset and started again, which gives up the submission that hung and leaves later ones
	 * the core's own. Without that -- or if it does not work -- nothing is waited for again in
	 * this run: a GPU that may yet write memory of ours is given nothing more. Either way this
	 * wait has failed, and says so: the submission did not finish.
	 */
	if (milliseconds >= 1000 && !gGPUReported) {
		redwood_gpu_report("no answer");
		gGPUReported = !redwood_gpu_recover();
	}
	return false;
}

/*
 * With two rings: every one of `fences` (0s left out) done, in `milliseconds` together -- as gpuWait, of which this is
 * one call a fence, each with what is left of the time.
 */
static bool
gpuWaitList(const uint32_t * fences, unsigned count, uint64_t milliseconds)
{
	uint64_t began = mach_absolute_time(), ns, used;

	for (unsigned i = 0; i < count; i++) {
		if (fences[i] == 0) {
			continue;
		}
		absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
		used = ns / NSEC_PER_MSEC;
		if (!gpuWait(fences[i], used < milliseconds ? milliseconds - used : 0)) {
			return false;
		}
	}
	return true;
}

/* All the GPU has been given: its last submission, or with two rings each ring's last. With the lock held. */
static bool
gpuWaitAll(uint64_t milliseconds)
{
	if (dada_gpu_rings()) {
		uint32_t lasts[2] = { dada_gpu_last_on(0), dada_gpu_last_on(1) };

		return gpuWaitList(lasts, 2, milliseconds);
	}
	return gpuWait(redwood_gpu_last(), milliseconds);
}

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

/* Lock-free microsecond fence wait (from nx789j wave21): never holds gGPULock while polling or sleeping. */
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
			__asm__ volatile ("yield" ::: "memory");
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

/* GPU submit holds gGPULock, then each named splash gate in ascending
 * order from before the doorbell through fence publication. A presenter
 * takes just one gate, never blocks, and only runs bounded mask + MMIO.
 * Allocation failure uses the already-held GPU mutex on both paths. */
static IOLock *gSplashGate[3];
static inline unsigned splashIndex(const MiniIOSurface *surface)
{
	return (unsigned)surface->splashSlot % 3u;
}
static inline void splashGates(uint32_t mask, bool enter)
{
	for (unsigned n = 0; n < 3; ++n) {
		unsigned i = enter ? n : 2u - n;
		if ((mask & (1u << i)) && gSplashGate[i]) {
			if (enter) IOLockLock(gSplashGate[i]);
			else IOLockUnlock(gSplashGate[i]);
		}
	}
}

IOLock *MiniIOSurfaceBeginPresent(MiniIOSurface *s, uint32_t prepared, bool *changed);
IOLock *
MiniIOSurfaceBeginPresent(MiniIOSurface *s, uint32_t prepared, bool *changed)
{
	IOLock *gate = gSplashGate[splashIndex(s)];
	if (gate == NULL) gate = gGPULock;
	*changed = false;
	if (!gate || !IOLockTryLock(gate)) return NULL;
	if (__atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE) != prepared) {
		*changed = true;
		IOLockUnlock(gate);
		return NULL;
	}
	return gate;
}

static uint32_t displayRechecks, displayRejected;
bool
MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds)
{
	if (__atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE) == 0) return true;
	if (gGPULock == NULL || !redwood_gpu_ready()) return false;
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

/*
 * Boot-arg touch_lat=1: a line for every wait of a program's for the GPU that took a millisecond or
 * more ("tl: f KIND US at US"), for telling apart what holds a frame up (tools/frames.py).
 */
static TUNABLE(uint32_t, gWaitLines, "touch_lat", 0);

static void
slowWait(const char * kind, uint64_t began)
{
	uint64_t now = mach_absolute_time(), ns, at;

	if (!gWaitLines) {
		return;
	}
	absolutetime_to_nanoseconds(now - began, &ns);
	if (ns >= NSEC_PER_MSEC) {
		absolutetime_to_nanoseconds(now, &at);
		redwood_tl("tl: f %s %llu at %llu\n", kind, ns / 1000, at / 1000);
	}
}

/* How long from now a time of msm's is, in milliseconds; 0: now or past. */
static uint64_t __unused
millisecondsUntil(const struct msm_timespec * when, bool uptime = false, bool trace = false)
{
	uint64_t now;
	const int64_t deadline = when->seconds * (int64_t)NSEC_PER_SEC + when->nanoseconds;

	absolutetime_to_nanoseconds(uptime ? mach_absolute_time() : mach_continuous_time(), &now);
	const int64_t left = deadline - (int64_t)now;
	if (trace) {
		static uint32_t count; /* serialized by gGPULock */

		if (count < MIN(gGPUFenceClockTrace, 32u)) {
			uint64_t other;

			absolutetime_to_nanoseconds(uptime ? mach_continuous_time() : mach_absolute_time(), &other);
			const int64_t left_other = deadline - (int64_t)other;
			/* Skip true polls and capture calls with a positive timeout on either clock. */
			if (MAX(left, left_other) >= (int64_t)NSEC_PER_MSEC) {
				count++;
				redwood_tl("RedwoodGPU: fence clock uptime_left_us=%lld continuous_left_us=%lld using_uptime=%u\n",
				    (uptime ? left : left_other) / 1000, (uptime ? left_other : left) / 1000, (unsigned)uptime);
			}
		}
	}
	if (left <= 0) {
		return 0;
	}
	return (uint64_t) left / NSEC_PER_MSEC > GPU_PATIENCE_MS ? GPU_PATIENCE_MS : (uint64_t) left / NSEC_PER_MSEC;
}

/* Microsecond precision counterpart for lock-free fence waits (clamped to GPU_PATIENCE_MS). */
static uint64_t
microsecondsUntil(const struct msm_timespec * when, bool uptime = false)
{
	if (!(when->seconds | when->nanoseconds)) return 0;
	const __int128 deadline = (__int128)when->seconds * NSEC_PER_SEC + when->nanoseconds;
	uint64_t now;
	absolutetime_to_nanoseconds(uptime ? mach_absolute_time() : mach_continuous_time(), &now);
	const __int128 left = deadline - now;
	if (left <= 0) return 0;
	const uint64_t max_us = (uint64_t)GPU_PATIENCE_MS * 1000ULL;
	if (left >= max_us * NSEC_PER_USEC) return max_us;
	return ((uint64_t)left + NSEC_PER_USEC - 1u) / NSEC_PER_USEC;
}

/*
 * A wait that was to end at a time that had passed when it was asked for, and the GPU was not
 * done: whoever asked goes on as if it were (a picture is shown half drawn). That is what comes
 * of a caller whose clock is not this one, so the first few are told.
 */
static void
waitOver(const struct msm_timespec * when, uint32_t fence, bool uptime = false)
{
	static uint32_t told;
	uint64_t now;

	__atomic_fetch_add(&asyncOver, 1u, __ATOMIC_RELAXED);
	if (__atomic_load_n(&told, __ATOMIC_RELAXED) < 4 &&
	    __atomic_fetch_add(&told, 1u, __ATOMIC_RELAXED) < 4) {
		absolutetime_to_nanoseconds(uptime ? mach_absolute_time() : mach_continuous_time(), &now);
		IOLog("RedwoodGPU: a wait for submission %u, which is not done, until %lld.%09lld s, asked for at %llu.%09llu s: "
		    "over before it began\n", fence, when->seconds, when->nanoseconds, now / NSEC_PER_SEC, now % NSEC_PER_SEC);
	}
}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

class RedwoodGPU : public IOService
{
	OSDeclareDefaultStructors(RedwoodGPU);

public:
	virtual bool start(IOService * provider) APPLE_KEXT_OVERRIDE;
};

OSDefineMetaClassAndStructors(RedwoodGPU, IOService);

bool
RedwoodGPU::start(IOService * provider)
{
	if (!IOService::start(provider)) {
		return false;
	}
	setProperty(kIOUserClientClassKey, "RedwoodGPUUserClient");
	setName("RedwoodGPU");
	registerService();
	return true;
}

/*
 * dada: the pipeline-cache export (NativeMetal's CacheExport.h, UniXNU's int-147): the render server's plugin sends its shader-cache
 * directory, as one stream in pieces, through the user-client "tunnel" -- a structure starting {0x4e544e4c, method}, any selector --
 * with method 0x7100 and {generation, total, offset, length} before each piece. The pieces go into one piece of physical memory
 * (boot-arg gpu_export_mb=N, none without it), which once whole is handed to the loader as the screen recording is (loader_recording;
 * not when rec_secs records the screen): the host fetches it after the run ("oem recording", tools/dada-run.sh) and bakes it into the
 * next image (~/hakios-gpu2/tools/m2vpack.py), whose plugin imports it before the device opens -- every boot otherwise compiled the
 * whole UI's pipelines again on the render thread (g2k25: 138 in backboardd, 5.5 s).
 */
extern "C" uint64_t loader_recording[3];        /* { physical address, bytes, kernel address }: osfmk/arm64/loader_return.c */
extern "C" void dada_gpu_worked_by(char *out, size_t size);     /* bsd/dev/hakios_dada_gpu.c: the GPU's time by process */
static struct {
	IOBufferMemoryDescriptor *      memory;
	uint8_t *                       base;
	uint64_t                        size, physical, received;
	uint32_t                        generation, total;
	bool                            whole;
} gExport;

#define kTunnelMagic            0x4e544e4cu
#define kTunnelProbe            0xffffffffu
#define kTunnelExport           0x7100u

static IOReturn
tunnel(const uint32_t * words, size_t size)
{
	uint32_t generation, total, offset, length;

	if (words[1] == kTunnelProbe) {
		static bool said;

		if (!said) {
			said = true;
			IOLog("RedwoodGPU: the tunnel probed by pid %d (the pipeline-cache export: %llu MB of memory)\n", proc_selfpid(),
			    gExport.size >> 20);
		}
		return kIOReturnSuccess;
	}
	if (words[1] != kTunnelExport || size < 24) {
		return kIOReturnUnsupported;
	}
	generation = words[2];
	total = words[3];
	offset = words[4];
	length = words[5];
	if (gExport.base == NULL || 24 + (size_t) length > size || (uint64_t) total > gExport.size ||
	    (uint64_t) offset + length > total) {
		static uint32_t said;

		if (said++ < 4) {
			IOLog("RedwoodGPU: a pipeline-cache export piece refused (%s; %u bytes at %u of %u)\n",
			    gExport.base == NULL ? "no export memory: boot-arg gpu_export_mb" : "out of bounds", length, offset, total);
		}
		return kIOReturnNoSpace;
	}
	IOLockLock(gGPULock);
	if (generation != gExport.generation || total != gExport.total) {
		IOLog("RedwoodGPU: pipeline-cache export %u begins: %u bytes\n", generation, total);
		gExport.generation = generation;
		gExport.total = total;
		gExport.received = 0;
	}
	memcpy(gExport.base + offset, words + 6, length);
	gExport.received += length;
	if (offset + length == total && gExport.received >= total) {
		uint32_t recording = 0;

		gExport.whole = true;
		if (!PE_parse_boot_argn("rec_secs", &recording, sizeof(recording)) || recording == 0) {
			loader_recording[0] = gExport.physical;
			loader_recording[1] = total;
			loader_recording[2] = (uint64_t) (uintptr_t) gExport.base;
		}
		IOLog("RedwoodGPU: pipeline-cache export %u whole: %u bytes, for the loader\n", generation, total);
	}
	IOLockUnlock(gGPULock);
	return kIOReturnSuccess;
}

/* Only these descriptors passed the boot-time CPU/GPU coherency probe. */
class RedwoodGPUCoherentBuffer : public IOBufferMemoryDescriptor
{
	OSDeclareDefaultStructors(RedwoodGPUCoherentBuffer);

protected:
	IOReturn doMap(vm_map_t addressMap, IOVirtualAddress *atAddress, IOOptionBits options,
	    IOByteCount offset, IOByteCount length) APPLE_KEXT_OVERRIDE;
};

OSDefineMetaClassAndStructors(RedwoodGPUCoherentBuffer, IOBufferMemoryDescriptor);

IOReturn
RedwoodGPUCoherentBuffer::doMap(vm_map_t addressMap, IOVirtualAddress *atAddress, IOOptionBits options,
    IOByteCount offset, IOByteCount length)
{
	/* Turnip explicitly requests write combine, overriding the allocation's defaults. */
	options = (options & ~kIOMapCacheMask) | kIOMapCopybackCache;
	return IOBufferMemoryDescriptor::doMap(addressMap, atAddress, options, offset, length);
}

static IOBufferMemoryDescriptor *
gpuAllocateBuffer(vm_size_t size)
{
	const IOOptionBits options = kIODirectionInOut | kIOMemoryPageable;
	if (!gGPUCoherent) {
		return IOBufferMemoryDescriptor::inTaskWithOptions(NULL,
		    options | (gGPUCached ? 0 : kIOMapWriteCombineCache), size, PAGE_SIZE);
	}
	RedwoodGPUCoherentBuffer *memory = new RedwoodGPUCoherentBuffer;
	if (memory != NULL &&
	    !memory->initWithPhysicalMask(NULL, options | kIOMapCopybackCache, size, PAGE_SIZE, 0)) {
		memory->release();
		return NULL;
	}
	return memory;
}

/*
 * Publish zeroed pages before reuse. Coherent GEMs use copy-back mappings on
 * both sides, so these pages only need the ordering barrier. The uncached
 * fallback still cleans the entire range before the GPU can see it.
 */
static TUNABLE(uint32_t, gGPUCoherentZero, "gpu_coherent_zero", 1);

static bool
gpuZeroBuffer(IOBufferMemoryDescriptor *memory, uint64_t size)
{
	/* The temporary kernel mapping has limited contiguous address space. */
	const uint64_t chunkSize = 16ull << 20;
	const bool coherent = gGPUCoherent && gGPUCoherentZero != 0;
	for (uint64_t offset = 0; offset < size; ) {
		const uint64_t length = MIN(chunkSize, size - offset);
		IOMemoryMap *passing = memory->createMappingInTask(kernel_task, 0,
		    kIOMapAnywhere | kIOMapDefaultCache, offset, length);
		if (passing == NULL) {
			redwood_tl("GPU BO clear map failed: %llu KiB at %llu KiB of %llu KiB\n",
			    length >> 10, offset >> 10, size >> 10);
			return false;
		}
		void *address = (void *)passing->getVirtualAddress();
		bzero(address, (size_t)length);
		if (!coherent) {
			redwood_gpu_to_memory(address, length);
		}
		passing->release();
		offset += length;
	}
	if (coherent) {
		redwood_gpu_to_memory(NULL, 0);
	}
	return true;
}

#include "redwood_gpu_zpool.inc"

void
RedwoodGPUStart(void)
{
	IOService * provider = IOService::getPlatform();
	RedwoodGPU * gpu;
	uint32_t cached = 0;

	gGPUCoherent = hakios_dada_gpu_coherent_ready();
	gGPUCached = !gGPUCoherent && PE_parse_boot_argn("gpu_cached", &cached, sizeof(cached)) && cached != 0;
	if (gGPUCoherent) {
		IOLog("RedwoodGPU: using coherent copy-back mappings for driver-allocated GEM buffers\n");
	}
	(void)PE_parse_boot_argn("gpu_fair_ms", &gGPUFairMs, sizeof(gGPUFairMs));
	hakios_cputop_start();                         /* (boot-arg cputop=S: who the CPUs work for; bsd/dev/hakios_cputop.c) */
	gGPUFairMs = MIN(gGPUFairMs, 500u);             /* (a wait of a second is taken for a GPU that has stopped: gpuWait) */
	gGPULock = IOLockAlloc();
	for (unsigned i = 0; i < 3; ++i) gSplashGate[i] = IOLockAlloc();
	{
		uint32_t megabytes = 0;

		if (PE_parse_boot_argn("gpu_export_mb", &megabytes, sizeof(megabytes)) && megabytes != 0 && megabytes <= 512) {
			gExport.memory = IOBufferMemoryDescriptor::inTaskWithPhysicalMask(kernel_task,
			    kIODirectionInOut | kIOMemoryPhysicallyContiguous, (mach_vm_size_t) megabytes << 20, ~0ULL);
			if (gExport.memory != NULL) {
				gExport.base = (uint8_t *) gExport.memory->getBytesNoCopy();
				gExport.size = (uint64_t) megabytes << 20;
				gExport.physical = gExport.memory->getPhysicalSegment(0, NULL);
			}
			IOLog("RedwoodGPU: pipeline-cache export memory: %u MB at %#llx%s\n", megabytes, gExport.physical,
			    gExport.memory != NULL ? "" : " (refused)");
		}
	}
	gpu = OSTypeAlloc(RedwoodGPU);
	if (gpu == NULL || provider == NULL || !gpu->init() || !gpu->attach(provider)) {
		OSSafeReleaseNULL(gpu);
		IOLog("RedwoodGPU: cannot create the service\n");
		return;
	}
	if (!gpu->start(provider)) {
		gpu->detach(provider);
		IOLog("RedwoodGPU: the service did not start\n");
	} else {
		gpuZeroPoolStart();
	}
	gpu->release();
}

/* The run is ending (redwood_adreno.c): nobody is in the middle of anything when the GPU goes. */
void
RedwoodGPUStop(void)
{
	gpuZeroPoolStop();
	IOLockLock(gGPULock);
	redwood_gpu_stop();
	IOLockUnlock(gGPULock);
}

/* * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * */

struct gpu_buffer {
	uint64_t                        generation;
	IOMemoryDescriptor *            memory;         /* NULL: this handle is free */
	uint8_t *                       kernel;         /* where it is in the kernel */
	MiniIOSurface *                 surface;        /* whose memory it is, when not its own */
	uint64_t                        address;        /* the GPU's for it */
	uint64_t                        size;
	uint32_t                        flags;
	uint32_t                        seed;           /* the surface's when it was last pushed out of the cache, */
	uint64_t                        pushed;         /* ... and when that was */
	bool                            seen;           /* by the program: mapped, and from then on written by it */
	uint16_t                        nextSurface;    /* per-client hash chain, 1-based handles */
	uint32_t                        fence;          /* the last submission that names it (0: none has) */
	uint64_t                        flushSize;      /* what of it is pushed out of the cache, when not all (0: all) */
	IOMemoryMap *                   map;            /* a kRedwoodHost buffer's pages in the kernel (for the cache pushes) */
};

/*
 * A buffer given back while the GPU is still at it: its memory and its place in the GPU's
 * address space are kept until the submission is done, and nobody waits for that. (A window
 * server that makes a surface for every frame gives the last frame's back while the GPU draws
 * this one: waiting there, for all the GPU had been given, cost it some five milliseconds a
 * frame.)
 */
struct gpu_left {
	IOMemoryDescriptor *            memory;
	IOMemoryMap *                   map;            /* gpu_buffer's */
	MiniIOSurface *                 surface;
	uint64_t                        address, size;
	uint32_t                        fence, flags;
};
#define GPU_LEFT                64

/*
 * A buffer of the program's own given back, and done with: kept, memory and place in the GPU's
 * address space, for the next one of the same size and kind. CoreAnimation makes a new texture to
 * draw a blur into for every frame of an animation with one (Search: 1082 x 1226, 6 MB with Mesa's
 * rounding), and gives them back only later, a score at a time; Mesa keeps what is given back for
 * a second and then lets it go. Each made afresh here took 2 to 3.5 ms of the window server's frame
 * (memory got, cleared, made write-combined, and entered page by page into the GPU's address
 * space). A buffer kept is given again as it is, not cleared: it was the same program's (Mesa's own
 * cache gives buffers back the same way). At most GPU_KEPT_BYTES are kept (the one kept longest
 * makes way), none for longer than GPU_KEPT_SECONDS. rc.jobs.fps, Search: 8 such textures made
 * slowly instead of 77, the window server's frames drawn in 6.8 ms instead of 9.3-10 (median).
 */
struct gpu_kept {
	IOMemoryDescriptor *            memory;         /* NULL: this place is free */
	uint8_t *                       kernel;
	uint64_t                        address, size, since;
	uint32_t                        flags;
};
#define GPU_KEPT                96
#define GPU_KEPT_BYTES          (256ull << 20)
#define GPU_KEPT_SECONDS        60              /* a buffer not asked for again in so long is let go */
#define GPU_KEEP_FROM           (16u << 10)    /* bytes: smaller ones are not worth it */
static TUNABLE(uint32_t, gGPUKeep, "gpu_keep", 1);      /* boot-arg gpu_keep=0 (a test): none kept; gpu_keep=2: kept ones cleared when given again */

class RedwoodGPUUserClient : public IOUserClient
{
	OSDeclareDefaultStructors(RedwoodGPUUserClient);

	task_t                  fTask;
	struct gpu_buffer *     fBuffers;               /* handle n is fBuffers[n - 1] */
	uint32_t                fNextQueue;
	uint32_t                fNextBuffer;            /* where the search for a free handle starts: one given back is not the next given */
	uint32_t                fBufferCount;
	uint64_t                fBufferSerial;
	uint64_t                fBufferBytes;
	uint32_t                fSubmits;
	uint32_t                fStrangers;             /* requests that named a buffer the client does not have */
	uint32_t                fLastFence;             /* this client's last submission */
	bool                    fYields;                /* ... which the next waits for (gpu_fair_ms): not the window server */
	struct gpu_left         fLeft[GPU_LEFT];
	uint32_t                fLeftCount;
	struct gpu_kept         fKept[GPU_KEPT];
	uint64_t                fKeptBytes;

	/* gGPULock protects these chains. A live buffer holds its surface until unlink. */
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
	struct gpu_buffer * buffer(uint32_t handle);
	IOReturn waitProducer(struct msm_gem_submit_bo *bos, uint32_t count);
	struct gpu_buffer * newBuffer(IOMemoryDescriptor * memory, uint64_t from, uint64_t size, uint32_t flags, uint32_t * handle,
	    uint64_t shift = 0, uint64_t length = 0);
	void freeBuffer(struct gpu_buffer * b, struct gpu_zpool_batch * zbatch = NULL, bool deferTlb = false);
	bool keep(IOMemoryDescriptor * memory, uint8_t * kernel, uint64_t address, uint64_t size, uint32_t flags,
	    struct gpu_zpool_batch * zbatch = NULL);
	IOReturn hostBuffer(struct redwood_host * request);
	void dropKept(struct gpu_kept * k, struct gpu_zpool_batch * zbatch = NULL);
	void dropKeptDeferred(struct gpu_kept * k, struct gpu_zpool_batch * zbatch = NULL);
	void reap(struct gpu_zpool_batch * zbatch = NULL);
	void registerClient(void);
	void unregisterClient(void);
	uint64_t reclaimSpace(uint64_t size);
	uint64_t reclaimMemory(uint64_t needed);
	IOReturn gemNew(struct msm_gem_new * request);
	IOReturn surfaceBuffer(struct redwood_surface * request);
	IOReturn clientSurfaceBuffer(MiniIOSurface * s, struct redwood_surface * request, uint64_t began);
	IOReturn gemInfo(struct msm_gem_info * request);
	IOReturn submit(struct msm_gem_submit * request);
	IOReturn show(const struct redwood_show * request);

public:
	virtual bool initWithTask(task_t owningTask, void * securityID, UInt32 type, OSDictionary * properties) APPLE_KEXT_OVERRIDE;
	virtual bool start(IOService * provider) APPLE_KEXT_OVERRIDE;
	virtual IOReturn clientClose(void) APPLE_KEXT_OVERRIDE;
	virtual void free(void) APPLE_KEXT_OVERRIDE;
	virtual IOReturn clientMemoryForType(UInt32 type, IOOptionBits * options, IOMemoryDescriptor ** memory) APPLE_KEXT_OVERRIDE;
	virtual IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments * args,
	    IOExternalMethodDispatch * dispatch, OSObject * target, void * reference) APPLE_KEXT_OVERRIDE;
};

OSDefineMetaClassAndStructors(RedwoodGPUUserClient, IOUserClient);

#define GPU_CLIENTS 64
static RedwoodGPUUserClient * gGPUClients[GPU_CLIENTS];
static uint32_t gGPUClientCount;

void
RedwoodGPUUserClient::registerClient(void)
{
	IOLockLock(gGPULock);
	for (uint32_t i = 0; i < gGPUClientCount; i++) {
		if (gGPUClients[i] == this) {
			IOLockUnlock(gGPULock);
			return;
		}
	}
	if (gGPUClientCount < GPU_CLIENTS) {
		gGPUClients[gGPUClientCount++] = this;
	}
	IOLockUnlock(gGPULock);
}

void
RedwoodGPUUserClient::unregisterClient(void)
{
	for (uint32_t i = 0; i < gGPUClientCount; i++) {
		if (gGPUClients[i] == this) {
			gGPUClients[i] = gGPUClients[--gGPUClientCount];
			break;
		}
	}
}

uint64_t
RedwoodGPUUserClient::reclaimSpace(uint64_t size)
{
	uint64_t dropped = 0, addr = 0;
	for (uint32_t c = 0; c < gGPUClientCount; c++) {
		RedwoodGPUUserClient * cl = gGPUClients[c];
		if (cl != NULL) {
			cl->reap();
		}
	}
	addr = redwood_gpu_address(size);
	if (addr != 0) {
		return addr;
	}
	/* Evict oldest kept buffers across clients in batches of 8 with a single SMMU TLB sync per batch. */
	bool needTlbFlush = false;
	uint64_t batchBytes = 0;
	uint32_t batchCount = 0;
	for (;;) {
		struct gpu_kept * victim = NULL;
		RedwoodGPUUserClient * victimClient = NULL;
		for (uint32_t c = 0; c < gGPUClientCount; c++) {
			RedwoodGPUUserClient * cl = gGPUClients[c];
			if (cl == NULL) continue;
			for (uint32_t i = 0; i < GPU_KEPT; i++) {
				if (cl->fKept[i].memory != NULL && (victim == NULL || cl->fKept[i].since < victim->since)) {
					victim = &cl->fKept[i];
					victimClient = cl;
				}
			}
		}
		if (victim == NULL) {
			break;
		}
		dropped += victim->size;
		batchBytes += victim->size;
		batchCount++;
		victimClient->dropKeptDeferred(victim);
		needTlbFlush = true;
		if (batchBytes >= size || batchCount >= 8u) {
			if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
				dada_gpu_tlb_flush();
				needTlbFlush = false;
			}
			addr = redwood_gpu_address(size);
			if (addr != 0) {
				break;
			}
			batchBytes = 0;
			batchCount = 0;
		}
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
	if (addr == 0) {
		addr = redwood_gpu_address(size);
	}
	if (dropped != 0) {
		IOLog("RedwoodGPU: cross-client VA reclaim for %llu KB dropped %llu MB kept -> %s\n",
		    size >> 10, dropped >> 20, addr != 0 ? "ok" : "still full");
	}
	return addr;
}

uint64_t
RedwoodGPUUserClient::reclaimMemory(uint64_t needed)
{
	uint64_t freed = gpuZeroPoolDrain(false);
	bool needTlbFlush = false;
	IOLockLock(gGPULock);
	for (uint32_t c = 0; c < gGPUClientCount; c++) {
		RedwoodGPUUserClient * cl = gGPUClients[c];
		if (cl == NULL) continue;
		uint32_t before = cl->fLeftCount;
		cl->reap();
		if (cl->fLeftCount < before) {
			freed += (uint64_t)(before - cl->fLeftCount) * PAGE_SIZE;
		}
		for (uint32_t i = 0; i < GPU_KEPT; i++) {
			if (cl->fKept[i].memory != NULL) {
				freed += cl->fKept[i].size;
				cl->dropKeptDeferred(&cl->fKept[i]);
				needTlbFlush = true;
			}
		}
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
	IOLockUnlock(gGPULock);
	if (freed != 0) {
		IOLog("RedwoodGPU: cross-client mem reclaim for %llu KB freed %llu MB (free %u, wired %u)\n",
		    needed >> 10, freed >> 20, vm_page_free_count, vm_page_wire_count);
	}
	return freed;
}

bool
RedwoodGPUUserClient::initWithTask(task_t owningTask, void * securityID, UInt32 type, OSDictionary * properties)
{
	if (!IOUserClient::initWithTask(owningTask, securityID, type, properties)) {
		return false;
	}
	fTask = owningTask;
	return true;
}

bool
RedwoodGPUUserClient::start(IOService * provider)
{
	if (!redwood_gpu_ready() || !IOUserClient::start(provider)) {
		return false;
	}
	bzero(fSurfaceHeads, sizeof(fSurfaceHeads));
	fSurfaceCount = 0;
	fBufferSerial = 0;
	fBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);
	{
		char name[32] = "";

		proc_name(proc_selfpid(), name, sizeof(name));
		fYields = strcmp(name, "backboardd") != 0;
	}
	if (fBuffers != NULL) {
		registerClient();
	}
	return fBuffers != NULL;
}

/*
 * With the lock held, and the GPU done with everything it has been given (`idle`). If it is
 * not -- it has stopped answering -- the buffer's memory stays the GPU's for good: it may yet be
 * written, and must not be somebody else's by then.
 */
void
RedwoodGPUUserClient::freeBuffer(struct gpu_buffer * b, struct gpu_zpool_batch * zbatch, bool deferTlb)
{
	bool busy = redwood_gpu_ready() && b->fence != 0 && !redwood_gpu_done(b->fence);

	/* Reclaim completed entries before considering a blocking wait. */
	if (busy && fLeftCount == GPU_LEFT) reap(zbatch);
	if (b->surface != NULL) unindexSurface(b);
	struct gpu_buffer detached;
	if (busy && fLeftCount == GPU_LEFT) {
		/* gpuWait can drop gGPULock. Hand the old resources to this stack
		 * owner first. The handle may be reused while the lock is out. */
		detached = *b;
		b->memory = NULL;
		b->surface = NULL;
		b->map = NULL;
		fBufferCount--;
		fBufferBytes -= detached.size;
		b = &detached;
		busy = !gpuWait(b->fence, 1000);
	}
	if (busy && fLeftCount < GPU_LEFT) {
		struct gpu_left * left = &fLeft[fLeftCount++];

		left->memory = b->memory;
		left->map = b->map;
		left->surface = b->surface;
		left->address = b->address;
		left->size = b->size;
		left->fence = b->fence;
		left->flags = b->flags;
	} else {
		if (busy) {
			static uint32_t said;

			/* The GPU may still write. A splash surface's memory owns only
			 * its metadata page. Preserve the actual mapping, backing and
			 * surface reference on this terminal timeout, as for fLeft
			 * entries at client close. Never recycle its display slot. */
			if (said++ < 8) {
				IOLog("RedwoodGPU: the GPU is not done with what it was given: a buffer of %llu bytes stays its own\n", b->size);
			}
		} else if (!deferTlb && b->surface == NULL && redwood_gpu_ready() &&
		    keep(b->memory, b->kernel, b->address, b->size, b->flags, zbatch)) {
			b->memory = NULL;               /* (now the kept one's) */
		} else if (redwood_gpu_ready()) {
			if (deferTlb && hakios_dada_gpu_ready()) {
				dada_gpu_unmap_deferred(b->address, b->size);
			} else {
				redwood_gpu_unmap(b->address, b->size);
			}
			redwood_gpu_address_free(b->address, b->size);
		}
		if (!busy && b->map != NULL) {
			b->map->release();
			b->map = NULL;
		}
		if (!busy && b->memory != NULL) {
			if (b->surface == NULL && gpuZeroPoolStage(zbatch, b->memory, b->size, b->flags)) {
				b->memory = NULL;
			} else {
				b->memory->release();
			}
		}
		if (!busy && b->surface != NULL) {
			MiniIOSurfaceDrop(b->surface);
		}
	}
	if (b == &detached) return;
	b->memory = NULL;
	b->surface = NULL;
	fBufferCount--;
	fBufferBytes -= b->size;
}

/* The buffers that were given back early and that the GPU is done with now: freed. With the lock held. */
void
RedwoodGPUUserClient::reap(struct gpu_zpool_batch * zbatch)
{
	bool needTlbFlush = false;
	uint32_t pending = 0;
	for (uint32_t i = 0; i < fLeftCount;) {
		struct gpu_left * left = &fLeft[i];

		/* Defer all buffers sharing a pending ticket to the next pass.
		 * Forget the sample on return. Never infer success from it. */
		if ((pending != 0 && pending == left->fence) ||
		    (redwood_gpu_ready() && !redwood_gpu_done(left->fence))) {
			pending = left->fence;
			i++;
			continue;
		}
		if (left->surface == NULL && redwood_gpu_ready() &&
		    keep(left->memory, NULL, left->address, left->size, left->flags, zbatch)) {
			left->memory = NULL;
		} else if (redwood_gpu_ready()) {
			if (hakios_dada_gpu_ready()) {
				dada_gpu_unmap_deferred(left->address, left->size);
				needTlbFlush = true;
			} else {
				redwood_gpu_unmap(left->address, left->size);
			}
			redwood_gpu_address_free(left->address, left->size);
		}
		if (left->map != NULL) {
			left->map->release();
			left->map = NULL;
		}
		if (left->memory != NULL) {
			if (left->surface == NULL && gpuZeroPoolStage(zbatch, left->memory, left->size, left->flags)) {
				left->memory = NULL;
			} else {
				left->memory->release();
			}
		}
		if (left->surface != NULL) {
			MiniIOSurfaceDrop(left->surface);
		}
		*left = fLeft[--fLeftCount];
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
}

IOReturn
RedwoodGPUUserClient::clientClose(void)
{
	if (fBuffers != NULL) {
		struct gpu_zpool_batch zbatch = {};
		IOLockLock(gGPULock);
		/* what the client had the GPU do last may still be going on, in these buffers */
		if (redwood_gpu_ready()) {
			gpuWaitAll(1000);
		}
		bool needTlbFlush = false;
		for (uint32_t i = 0; i < GPU_BUFFERS; i++) {
			if (fBuffers[i].memory != NULL) {
				freeBuffer(&fBuffers[i], &zbatch, true);
				needTlbFlush = true;
			}
		}
		reap(&zbatch);
		for (uint32_t i = 0; i < GPU_KEPT; i++) {
			if (fKept[i].memory != NULL) {
				dropKeptDeferred(&fKept[i], &zbatch);
				needTlbFlush = true;
			}
		}
		if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
			dada_gpu_tlb_flush();
		}
		unregisterClient();
		if (fLeftCount != 0) {
			IOLog("RedwoodGPU: the GPU is not done with %u buffers of a program that is gone: they stay its own\n", fLeftCount);
		}
		IOLockUnlock(gGPULock);
		gpuZeroPoolSubmitBatch(&zbatch);
	}
	if (!isInactive()) {
		terminate();
	}
	return kIOReturnSuccess;
}

void
RedwoodGPUUserClient::free(void)
{
	if (gGPULock != NULL) {
		IOLockLock(gGPULock);
		unregisterClient();
		IOLockUnlock(gGPULock);
	}
	if (fBuffers != NULL) {
		IODelete(fBuffers, struct gpu_buffer, GPU_BUFFERS);
		fBuffers = NULL;
	}
	IOUserClient::free();
}

struct gpu_buffer *
RedwoodGPUUserClient::buffer(uint32_t handle)
{
	if (handle == 0 || handle > GPU_BUFFERS || fBuffers[handle - 1].memory == NULL) {
		/* (a program that names a buffer it has given back draws into somebody else's next: worth knowing) */
		if (handle != 0 && fStrangers++ < 16) {
			IOLog("RedwoodGPU: buffer %u is asked for and is not there\n", handle);
		}
		return NULL;
	}
	return &fBuffers[handle - 1];
}

/*
 * A handle and addresses of the GPU's for `size` bytes of a memory descriptor, from byte `from`
 * of it on (wired memory; both in whole pages). With the lock held; NULL: there is no room.
 */
struct gpu_buffer *
RedwoodGPUUserClient::newBuffer(IOMemoryDescriptor * memory, uint64_t from, uint64_t size, uint32_t flags, uint32_t * handle,
    uint64_t shift, uint64_t length)
{
	struct gpu_buffer * b = NULL;
	bool mapped = true;

	for (uint32_t n = 0; n < GPU_BUFFERS; n++) {
		uint32_t i = (fNextBuffer + n) % GPU_BUFFERS;

		if (fBuffers[i].memory == NULL) {
			b = &fBuffers[i];
			*handle = i + 1;
			fNextBuffer = i + 1;
			break;
		}
	}
	if (b != NULL && (b->address = redwood_gpu_address(size)) == 0) {
		b->address = reclaimSpace(size);
	}
	if (b == NULL || b->address == 0) {
		IOLog("RedwoodGPU: no %s left for a buffer of %llu bytes\n", b ? "addresses" : "handles", size);
		return NULL;
	}
	{
		const bool fastRange = hakios_dada_gpu_ready();
		const bool ro = (flags & MSM_BO_GPU_READONLY) != 0;
		const bool coherent = (flags & GPU_BUFFER_COHERENT) != 0;
		const uint64_t fastLimit = (shift == 0) ? ((length != 0 && length < size) ? (length & ~4095ull) : size) : 0;

		for (uint64_t offset = 0; offset < size && mapped; ) {
			IOByteCount got = 0;
			addr64_t phys;

			if (fastRange && offset < fastLimit) {
				phys = memory->getPhysicalSegment(from + offset, &got, kIOMemoryMapperNone);
				if (phys != 0 && (phys & 4095ull) == 0 && got >= 4096) {
					uint64_t span = (uint64_t)(got & ~(IOByteCount) 4095);
					if (offset + span > fastLimit) {
						span = fastLimit - offset;
					}
					mapped = coherent ? dada_gpu_map_coherent(b->address + offset, phys, span, ro) :
					    dada_gpu_map_range(b->address + offset, phys, span, ro);
					offset += span;
					continue;
				}
			}

			/*
			 * `shift`: memory that does not start on a page of the GPU's (a program's own, which a
			 * surface was made around): GPU page n holds the physical page that byte n * 4096 - shift
			 * of the memory is in, so the memory's first byte is at the buffer's `shift`. No byte past
			 * `length` is asked for: the last page is the one the last byte is in.
			 */
			if (shift != 0 || length != 0) {
				uint64_t at = offset > shift ? offset - shift : 0;

				if (length != 0 && at >= length) {
					at = length - 1;
				}
				phys = memory->getPhysicalSegment(from + at, &got, kIOMemoryMapperNone) & ~(addr64_t) 4095;
			} else {
				phys = memory->getPhysicalSegment(from + offset, &got, kIOMemoryMapperNone);
			}

			mapped = phys != 0 && (coherent ? dada_gpu_map_coherent(b->address + offset, phys, 4096, ro) :
			    redwood_gpu_map(b->address + offset, phys, ro));
			offset += 4096;
		}
	}
	redwood_gpu_mapped();
	if (!mapped) {
		redwood_gpu_unmap(b->address, size);
		redwood_gpu_address_free(b->address, size);
		IOLog("RedwoodGPU: a buffer of %llu bytes cannot be entered into the GPU's address space\n", size);
		return NULL;
	}
	b->size = size;
	b->flags = flags;
	b->seed = 0;
	b->pushed = 0;
	b->seen = false;
	b->fence = 0;
	b->flushSize = 0;
	b->surface = NULL;
	b->map = NULL;
	b->generation = ++fBufferSerial;
	fBufferCount++;
	fBufferBytes += size;
	return b;
}

/* With the lock held. */
void
RedwoodGPUUserClient::dropKept(struct gpu_kept * k, struct gpu_zpool_batch * zbatch)
{
	if (k->memory == NULL) {
		return;
	}
	if (redwood_gpu_ready()) {
		redwood_gpu_unmap(k->address, k->size);
		redwood_gpu_address_free(k->address, k->size);
	}
	if (!gpuZeroPoolStage(zbatch, k->memory, k->size, k->flags)) {
		k->memory->release();
	}
	k->memory = NULL;
	fKeptBytes -= k->size;
}

/* With the lock held: unmap PTEs without per-BO SMMU TLB sync; caller invokes dada_gpu_tlb_flush() once. */
void
RedwoodGPUUserClient::dropKeptDeferred(struct gpu_kept * k, struct gpu_zpool_batch * zbatch)
{
	if (k->memory == NULL) {
		return;
	}
	if (redwood_gpu_ready()) {
		if (hakios_dada_gpu_ready()) {
			dada_gpu_unmap_deferred(k->address, k->size);
		} else {
			redwood_gpu_unmap(k->address, k->size);
		}
		redwood_gpu_address_free(k->address, k->size);
	}
	if (!gpuZeroPoolStage(zbatch, k->memory, k->size, k->flags)) {
		k->memory->release();
	}
	k->memory = NULL;
	fKeptBytes -= k->size;
}

/* With the lock held, the GPU done with the buffer: kept if it is worth it (those kept longest make way). */
bool
RedwoodGPUUserClient::keep(IOMemoryDescriptor * memory, uint8_t * kernel, uint64_t address, uint64_t size, uint32_t flags,
    struct gpu_zpool_batch * zbatch)
{
	if (flags & GPU_BUFFER_HOST) {
		return false;                   /* the program's own pages: never another's */
	}
	struct gpu_kept * place = NULL;
	bool needTlbFlush = false;

	if (gGPUKeep == 0 || size < GPU_KEEP_FROM || size > GPU_KEPT_BYTES / 2 || memory == NULL ||
	    (kernel == NULL && OSDynamicCast(IOBufferMemoryDescriptor, memory) == NULL)) {
		return false;
	}
	for (;;) {
		struct gpu_kept * oldest = NULL;

		place = NULL;
		for (uint32_t i = 0; i < GPU_KEPT; i++) {
			if (fKept[i].memory == NULL) {
				if (!place) place = &fKept[i];
				/* Keep first-free ordering. No oldest candidate needed
				 * unless there is pressure on the byte or slot budget. */
				if (fKeptBytes + size <= GPU_KEPT_BYTES) break;
			} else if (oldest == NULL || fKept[i].since < oldest->since) {
				oldest = &fKept[i];
			}
		}
		if (place != NULL && fKeptBytes + size <= GPU_KEPT_BYTES) {
			break;
		}
		dropKeptDeferred(oldest, zbatch);
		needTlbFlush = true;
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
	place->memory = memory;
	place->kernel = kernel != NULL ? kernel : (uint8_t *) OSDynamicCast(IOBufferMemoryDescriptor, memory)->getBytesNoCopy();
	place->address = address;
	place->size = size;
	place->flags = flags;
	place->since = mach_absolute_time();
	fKeptBytes += size;
	return true;
}

IOReturn
RedwoodGPUUserClient::gemNew(struct msm_gem_new * request)
{
	uint64_t size = round_page_64(request->size), began = mach_absolute_time();
	struct gpu_buffer * b;
	IOBufferMemoryDescriptor * memory;

	if (size == 0 || size > GPU_BUFFER_MAX) {
		static uint32_t badSizeLogged;
		if (badSizeLogged++ < 16) {
			redwood_tl("RedwoodGPU: pid %d gemNew rejected size %llu (max %u)\n",
			    proc_selfpid(), (unsigned long long)size, GPU_BUFFER_MAX);
		}
		return kIOReturnBadArgument;
	}
	const uint32_t flags = (request->flags & ~GPU_BUFFER_COHERENT) |
	    (gGPUCoherent ? GPU_BUFFER_COHERENT : 0);
	/* one kept of this size and kind, if there is one (the one kept last: likeliest still in the caches' way) */
	struct gpu_zpool_batch zbatch = {};
	bool needTlbFlush = false;
	IOLockLock(gGPULock);
	struct gpu_kept * found = NULL;
	uint64_t old;

	/* began predates the lock. Another thread may have returned a BO
	 * later. Unsigned subtraction must not evict that fresh entry. */
	nanoseconds_to_absolutetime(GPU_KEPT_SECONDS * NSEC_PER_SEC, &old);
	for (uint32_t i = 0; fKeptBytes != 0 && i < GPU_KEPT; i++) {
		struct gpu_kept * k = &fKept[i];

		if (k->memory != NULL && began > k->since && began - k->since > old) {
			dropKeptDeferred(k, &zbatch);
			needTlbFlush = true;
		}

		if (k->memory != NULL && k->size == size && k->flags == flags && (found == NULL || k->since > found->since)) {
			found = k;
		}
	}
	if (needTlbFlush && redwood_gpu_ready() && hakios_dada_gpu_ready()) {
		dada_gpu_tlb_flush();
	}
	for (uint32_t n = 0; found != NULL && n < GPU_BUFFERS; n++) {
		uint32_t h = (fNextBuffer + n) % GPU_BUFFERS;

		if (fBuffers[h].memory == NULL) {
			b = &fBuffers[h];
			bzero(b, sizeof(*b));
			b->memory = found->memory;
			b->kernel = found->kernel;
			b->address = found->address;
			b->size = found->size;
			b->flags = found->flags;
			fNextBuffer = h + 1;
			b->generation = ++fBufferSerial;
			fBufferCount++;
			fBufferBytes += size;
			request->handle = h + 1;
			found->memory = NULL;
			fKeptBytes -= size;
			gGPUStat.given_again++;
			IOLockUnlock(gGPULock);
			gpuZeroPoolSubmitBatch(&zbatch);
			if (gGPUKeep == 2 && b->kernel != NULL) {
				bzero(b->kernel, (size_t) b->size);
			}
			return kIOReturnSuccess;
		}
	}
	IOLockUnlock(gGPULock);
	gpuZeroPoolSubmitBatch(&zbatch);
	/*
	 * dada: the memory is no task's (pageable, wired here by prepare(), mapped only into the client that asks for it), not
	 * the kernel's: kernel buffers come from the kernel's shared data range, which the Metal clients' buffers filled until
	 * every allocation of the system's, IOSurfaces' too, failed with KERN_NO_SPACE (g2k4, g2k5: about 1.2 GB of buffers, with
	 * gigabytes of memory free).
	 */
	memory = gpuZeroPoolTake(size);
	const bool fromPool = memory != NULL;
	uint64_t prepared = mach_absolute_time();
	if (!fromPool) {
		for (int attempt = 0; attempt < 2; attempt++) {
			memory = gpuAllocateBuffer((vm_size_t) size);
			if (memory != NULL && memory->prepare() != kIOReturnSuccess) {
				memory->release();
				memory = NULL;
			}
			if (memory != NULL || attempt != 0 || reclaimMemory(size) == 0) {
				break;
			}
		}
		prepared = mach_absolute_time();
		if (memory != NULL) {
			/* A new anonymous named entry has no backing data. prepare() wires and
			 * zero-fills its pages through XNU's UPL path. Coherent GEMs only need
			 * publication ordering. Recycled descriptors still clear in the pool. */
			if (gGPUCoherent && gGPUCoherentZero != 0) {
				redwood_gpu_to_memory(NULL, 0);
			} else if (!gpuZeroBuffer(memory, size)) {
				memory->release();
				return kIOReturnNoMemory;
			}
		}
	}
	if (memory == NULL) {
		/* dada: why: the same size from the kernel's shared data range directly, for its error (all clients were refused at once
		 * with gigabytes free, g2k4) */
		static uint32_t asked;
		if (asked++ < 6) {
			vm_offset_t probe = 0;
			kern_return_t kr = kmem_alloc(kernel_map, &probe, (vm_size_t) size, (kma_flags_t)(KMA_DATA_SHARED | KMA_ZERO), VM_KERN_MEMORY_IOKIT);
			IOLog("RedwoodGPU: kmem_alloc of the same %llu bytes: %d; free pages %u, wired %u\n", size, kr, vm_page_free_count,
			    vm_page_wire_count);
			if (kr == KERN_SUCCESS) {
				kmem_free(kernel_map, probe, (vm_size_t) size);
			}
		}
		IOLog("RedwoodGPU: no memory for a buffer of %llu bytes (%u buffers, %llu MB with this client)\n", size, fBufferCount,
		    fBufferBytes >> 20);
		return kIOReturnNoMemory;
	}
	const uint64_t zeroed = mach_absolute_time();
	IOLockLock(gGPULock);
	b = newBuffer(memory, 0, size, flags, &request->handle);
	if (b != NULL) {
		b->memory = memory;
		b->kernel = NULL;               /* (no kernel mapping is kept: gpu_cached=1 and gpu_keep=2 have nothing to clear) */
		gGPUStat.made++;
		gGPUStat.making += mach_absolute_time() - began;
	}
	IOLockUnlock(gGPULock);
	const uint64_t finished = mach_absolute_time();
	uint64_t totalNs;
	absolutetime_to_nanoseconds(finished - began, &totalNs);
	if (totalNs >= 2000ull * NSEC_PER_USEC || size >= (128ull << 20)) {
		static uint32_t logged, largeLogged;
		uint32_t *counter = size >= (128ull << 20) ? &largeLogged : &logged;
		if (__atomic_fetch_add(counter, 1u, __ATOMIC_RELAXED) < 32u) {
			uint64_t prepareNs, zeroNs, mapNs;
			absolutetime_to_nanoseconds(prepared - began, &prepareNs);
			absolutetime_to_nanoseconds(zeroed - prepared, &zeroNs);
			absolutetime_to_nanoseconds(finished - zeroed, &mapNs);
			redwood_tl("GPU BO %llu KiB pool=%u prepare=%llu clear=%llu map=%llu us\n",
			    size >> 10, (unsigned)fromPool, prepareNs / 1000, zeroNs / 1000, mapNs / 1000);
		}
	}
	if (b == NULL) {
		memory->release();
		return kIOReturnNoMemory;
	}
	return kIOReturnSuccess;
}

IOReturn
RedwoodGPUUserClient::hostBuffer(struct redwood_host * request)
{
	const uint64_t start = trunc_page_64(request->address), end = round_page_64(request->address + request->bytes);
	const uint64_t from = request->address - start, size = (request->bytes + 4095) & ~4095ull;
	struct gpu_buffer * b;
	IOMemoryDescriptor * memory;
	IOReturn ret;

	if (request->bytes == 0 || (request->address & 4095) != 0 || size > GPU_BUFFER_MAX || end <= start) {
		return kIOReturnBadArgument;
	}
	bool readOnly = (request->flags & MSM_BO_GPU_READONLY) != 0;
	memory = IOMemoryDescriptor::withAddressRange(start, end - start,
	    readOnly ? kIODirectionOut : kIODirectionInOut, fTask);
	if (memory == NULL) {
		return kIOReturnNoMemory;
	}
	if ((ret = memory->prepare()) != kIOReturnSuccess) {
		memory->release();
		if (readOnly) {
			return ret;
		}
		/* Fallback for read-only host mappings when caller omitted MSM_BO_GPU_READONLY. */
		readOnly = true;
		memory = IOMemoryDescriptor::withAddressRange(start, end - start, kIODirectionOut, fTask);
		if (memory == NULL) {
			return kIOReturnNoMemory;
		}
		if ((ret = memory->prepare()) != kIOReturnSuccess) {
			memory->release();
			return ret;
		}
	}
	IOMemoryMap * map = memory->map(kIOMapAnywhere | (readOnly ? kIOMapReadOnly : 0));
	if (map == NULL) {
		memory->complete();
		memory->release();
		return kIOReturnVMError;
	}
	const bool hostCoherent = gGPUCoherent && gGPUHostCoherent != 0;
	if (!hostCoherent) {
		/* Clean all host imports once before exposure so selective GPU_SUBMIT_BO_TRACK is coherent on first use. */
		redwood_gpu_to_memory((uint8_t *) map->getVirtualAddress() + from, request->bytes);
		redwood_gpu_to_memory(NULL, 0);
	}
	IOLockLock(gGPULock);
	b = newBuffer(memory, from, size,
	    GPU_BUFFER_HOST | (readOnly ? MSM_BO_GPU_READONLY : 0) | (hostCoherent ? GPU_BUFFER_COHERENT : 0),
	    &request->handle);
	if (b != NULL && size >= (12u << 20)) {
		static uint32_t said;

		/* (dada, flicker hunt: a full-screen buffer of a program's own pages is not tied to a surface -- nothing waits for it) */
		if (said++ < 24) {
			IOLog("RedwoodGPU: pid %d: %llu bytes of its own memory at %#llx as buffer %u (no surface)\n", proc_selfpid(),
			    (unsigned long long) size, (unsigned long long) request->address, request->handle);
		}
	}
	if (b != NULL) {
		b->memory = memory;
		b->map = map;
		b->kernel = (uint8_t *) map->getVirtualAddress() + from;
		b->flushSize = request->bytes;
		b->seen = true;                 /* the program writes it whenever it likes: pushed out for every submission */
	}
	IOLockUnlock(gGPULock);
	if (b == NULL) {
		map->release();
		memory->complete();
		memory->release();
		return kIOReturnNoMemory;
	}
	return kIOReturnSuccess;
}

/*
 * The memory of an IOSurface as a buffer: its pixels, from the page after the surface's shared
 * state on (MiniIOSurface.h). The surface is held for as long as the buffer is there. A surface
 * that is a buffer of this client's already is that buffer again, as with Linux's handles: so
 * the client must not be giving that buffer back at the same moment (freedreno asks under the
 * lock it gives buffers back under). Asked only to describe (kRedwoodDescribe), no buffer is made.
 */
IOReturn
RedwoodGPUUserClient::surfaceBuffer(struct redwood_surface * request)
{
	MiniIOSurface * s = MiniIOSurfaceCopy(request->surface);
	struct gpu_buffer * b = NULL;
	IOMemoryDescriptor * memory;
	uint64_t size, began = mach_absolute_time();

	if (s == NULL) {
		return kIOReturnNotFound;
	}
	if (s->client != NULL) {
		return clientSurfaceBuffer(s, request, began);
	}
	size = round_page_64(s->info.allocSize);
	uint64_t mapped = round_page_64(size + 4 * (uint64_t)s->info.bytesPerRow) + PAGE_SIZE;
	if (size == 0 || size > GPU_BUFFER_MAX ||
	    (s->splashMem != NULL && (mapped > s->splashBytes || mapped > GPU_BUFFER_MAX)) ||
	    (s->splashMem == NULL && (s->memory == NULL || s->memory->getLength() < PAGE_SIZE + size))) {
		MiniIOSurfaceDrop(s);
		return kIOReturnNoMemory;
	}
	request->size = mapped;
	request->offset = s->info.offset;
	request->rowBytes = s->info.bytesPerRow;
	request->width = s->info.width;
	request->height = s->info.height;
	request->pixelFormat = s->info.pixelFormat;
	request->planes = s->info.planeCount;
	if (request->handle == kRedwoodDescribe) {
		request->handle = 0;
		MiniIOSurfaceDrop(s);
		return kIOReturnSuccess;
	}

	if (s->splashMem != NULL) {
		memory = IOMemoryDescriptor::withPhysicalAddress((IOPhysicalAddress) s->splashPa, mapped, kIODirectionInOut);
	} else {
		memory = IOSubMemoryDescriptor::withSubRange(s->memory, PAGE_SIZE, size, kIODirectionInOut);
	}
	if (memory == NULL) { OSSafeReleaseNULL(memory); MiniIOSurfaceDrop(s); return kIOReturnNoMemory; }

	IOLockLock(gGPULock);
	b = findSurface(s, &request->handle);
	if (b != NULL) {
		memory->release();
		MiniIOSurfaceDrop(s);
	} else if (s->splashMem != NULL) {
		if ((b = newBuffer(memory, 0, mapped, 0, &request->handle, 0, mapped)) != NULL) {
			b->memory = memory; b->kernel = NULL; b->flushSize = 0; indexSurface(b, s); gGPUStat.surfaces++;
		}
	} else if ((b = newBuffer(s->memory, PAGE_SIZE, mapped,
	    (gGPUCoherent && gGPUSurfaceCoherent != 0) ? GPU_BUFFER_COHERENT : 0, &request->handle, 0, size)) != NULL) {
		b->memory = memory;
		b->kernel = s->kbase + PAGE_SIZE;
		b->flushSize = size;
		indexSurface(b, s);
		gGPUStat.surfaces++;
	}
	gGPUStat.taking += mach_absolute_time() - began;
	IOLockUnlock(gGPULock);
	if (b == NULL) {
		memory->release();
		MiniIOSurfaceDrop(s);
		return kIOReturnNoMemory;
	}
	return kIOReturnSuccess;
}

/*
 * A surface made around memory of a program's own (IOSurfaceAddress): its pages are held in place
 * already (MiniIOSurface's prepare()), so they are entered into the GPU's address space as they
 * are. The memory need not start on a page of the GPU's: the buffer starts on the page its first
 * byte is in, and the pixels at that byte's place in it, which goes back to the program as more of
 * the offset. The rows are the program's and the GPU may not take them; that is for the program's
 * side to see in the description (rowBytes). iconservicesagent and SpringBoard hand the window
 * server every icon this way; refused, the home screen's draws had no textures and it stayed black.
 */
IOReturn
RedwoodGPUUserClient::clientSurfaceBuffer(MiniIOSurface * s, struct redwood_surface * request, uint64_t began)
{
	struct gpu_buffer * b = NULL;
	uint64_t length = s->info.allocSize, shift = s->clientAddress & 4095, size;

	/* (a page more than the memory: freedreno lays an image out with its height aligned to four
	 * rows, and a 41-row icon was refused for wanting 44; the page past the end repeats the last
	 * one of the memory, so whatever reads there reads the program's own bytes) */
	size = round_page_64(shift + length) + PAGE_SIZE;
	if (length == 0 || size > GPU_BUFFER_MAX) {
		MiniIOSurfaceDrop(s);
		return kIOReturnNoMemory;
	}
	request->size = size;
	request->offset = (uint32_t) (s->info.offset + shift);
	if (gGPUClientSnapshot && s->kpixels != NULL) {          /* (as the copy below will be) */
		request->size = round_page_64(length + 4 * (uint64_t) s->info.bytesPerRow) + PAGE_SIZE;
		request->offset = (uint32_t) s->info.offset;
	}
	request->rowBytes = s->info.bytesPerRow;
	request->width = s->info.width;
	request->height = s->info.height;
	request->pixelFormat = s->info.pixelFormat;
	request->planes = s->info.planeCount;
	if (request->handle == kRedwoodDescribe) {
		request->handle = 0;
		MiniIOSurfaceDrop(s);
		return kIOReturnSuccess;
	}

	IOLockLock(gGPULock);
	b = findSurface(s, &request->handle);
	if (b != NULL) {
		MiniIOSurfaceDrop(s);
	} else if (gGPUClientSnapshot && s->snapshot != NULL) {
		/* the copy made with the surface (MiniIOSurface.h `snapshot`), again if its maker has written it since */
		IOBufferMemoryDescriptor * copy = s->snapshot;

		if (s->shared()->seed != s->snapshotSeed) {
			memcpy(copy->getBytesNoCopy(), s->kpixels, (size_t) length);
			s->snapshotSeed = s->shared()->seed;
		}
		uint64_t mapped = copy->getLength();

		request->size = mapped;
		request->offset = (uint32_t) s->info.offset;
		if ((b = newBuffer(copy, 0, mapped, 0, &request->handle)) != NULL) {
			copy->retain();
			b->memory = copy;
			b->kernel = (uint8_t *) copy->getBytesNoCopy();
			indexSurface(b, s);
			b->seed = s->snapshotSeed;
			gGPUStat.surfaces++;
		}
	} else if (gGPUClientSnapshot && s->kpixels != NULL) {
		/*
		 * (boot-arg gpu_client_snapshot, default 1) The pixels as they are now, copied into memory of the GPU's
		 * own, rather than the program's pages themselves: iconservicesagent hands the window server an icon
		 * made around its own memory and then draws the next picture -- a label -- into that same memory, and the
		 * icons on the home screen had the labels of other icons in their lower part (dada, 27 October). The
		 * window server takes such a surface when it has been drawn; what it is to show is what was there then.
		 */
		IOBufferMemoryDescriptor * copy = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task,
		    kIODirectionInOut | kIOMemoryKernelUserShared | (gGPUCached ? 0 : kIOMapWriteCombineCache),
		    (vm_size_t) round_page_64(length + 4 * (uint64_t) s->info.bytesPerRow) + PAGE_SIZE, PAGE_SIZE);

		if (copy != NULL) {
			uint64_t mapped = copy->getLength();

			memcpy(copy->getBytesNoCopy(), s->kpixels, (size_t) length);
			request->size = mapped;
			request->offset = (uint32_t) s->info.offset;
			if ((b = newBuffer(copy, 0, mapped, 0, &request->handle)) != NULL) {
				b->memory = copy;
				b->kernel = (uint8_t *) copy->getBytesNoCopy();
				indexSurface(b, s);
				gGPUStat.surfaces++;
			} else {
				copy->release();
			}
		}
	} else if ((b = newBuffer(s->client, 0, size, 0, &request->handle, shift, length)) != NULL) {
		s->client->retain();
		b->memory = s->client;
		b->kernel = s->kpixels;
		b->flushSize = length;
		indexSurface(b, s);
		gGPUStat.surfaces++;
	}
	if (b != NULL && s->sid < 16) {
		static uint32_t said;

		/* (dada, flicker hunt: which program's GPU buffers a frame's surface is, and how it was taken) */
		if (said++ < 48) {
			IOLog("RedwoodGPU: surface %u is buffer %u of pid %d (%s, %u bytes a row)\n", s->sid, request->handle, proc_selfpid(),
			    b->memory == s->client ? "its pages" : b->memory->getLength() == s->memory->getLength() ? "the surface" : "a copy",
			    s->info.bytesPerRow);
		}
	}
	gGPUStat.taking += mach_absolute_time() - began;
	IOLockUnlock(gGPULock);
	if (b == NULL) {
		MiniIOSurfaceDrop(s);
		return kIOReturnNoMemory;
	}
	return kIOReturnSuccess;
}

IOReturn
RedwoodGPUUserClient::gemInfo(struct msm_gem_info * request)
{
	struct gpu_buffer * b;
	IOReturn ret = kIOReturnSuccess;

	IOLockLock(gGPULock);
	b = buffer(request->handle);
	if (b == NULL) {
		ret = kIOReturnBadArgument;
	} else if (request->info == MSM_INFO_GET_OFFSET) {
		request->value = (uint64_t) request->handle << 32;      /* nobody maps by it here */
	} else if (request->info == MSM_INFO_GET_IOVA) {
		/*
		 * The address the buffer was given when it was made, and the buffer's until it is
		 * given back. Nothing here ever moves a live buffer, so a caller may ask once and
		 * keep the answer -- which is what freedreno does (fd_bo_init_common).
		 */
		request->value = b->address;
	} else if (request->info == MSM_INFO_SET_IOVA) {
		/*
		 * Where a buffer goes is not the program's to choose here: every client is in the
		 * one SMMU context 0, so an address one program picked would be a place in every
		 * other program's space as well. Linux draws the line in the same place for the
		 * two parameters that describe a space -- VA_START and VA_SIZE are refused unless
		 * the client has page tables of its own (adreno_gpu.c, adreno_get_param) -- and
		 * placing a buffer is the stronger request of the two. Said once, by name, rather
		 * than returned as a bare code nobody can look up.
		 */
		if (!gGPUSaidSetIova) {
			gGPUSaidSetIova = true;
			IOLog("RedwoodGPU: a program asked to place buffer %u at %#llx itself: refused. There is one "
			    "page table here for every client, so addresses are the kernel's to give and "
			    "MSM_INFO_GET_IOVA is how to learn them\n", request->handle, request->value);
		}
		ret = kIOReturnUnsupported;
	} else if (request->info == MSM_INFO_GET_FLAGS) {
		request->value = b->flags;
	} else if (request->info != MSM_INFO_SET_NAME) {            /* a name for somebody's debugger: not kept */
		ret = kIOReturnUnsupported;
	}
	IOLockUnlock(gGPULock);
	return ret;
}

/* The compositor on ring 0 reads surfaces produced on ring 1. Called and returned with gGPULock held.
 * A single ticket covers all older producers on that FIFO. No buffer pointer
 * survives unlocking. Re-resolve after every wait, including a successful one.
 * The original sync threshold is a diagnostic, not permission to read early.
 * Bound the WHOLE transaction even if a producer keeps posting new work. */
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

IOReturn
RedwoodGPUUserClient::submit(struct msm_gem_submit * request)
{
	const bool batchCache = hakios_dada_gpu_ready();
	struct msm_gem_submit_bo * bos = NULL;
	struct msm_gem_submit_cmd * cmds = NULL;
	uint64_t addresses[GPU_SUBMIT_CMDS];
	uint32_t words[GPU_SUBMIT_CMDS], count = 0;
	uint64_t began, nanos, again;
	uint32_t splashMask = 0;
	bool validated = false;
	static uint64_t pushInterval, reportInterval;
	IOReturn ret = kIOReturnBadArgument;

	if (request->nr_cmds == 0 || request->nr_cmds > GPU_SUBMIT_CMDS || request->nr_bos == 0 || request->nr_bos > GPU_SUBMIT_BOS) {
		IOLog("RedwoodGPU: a submission of %u command buffers in %u buffers: not taken\n", request->nr_cmds, request->nr_bos);
		return kIOReturnBadArgument;
	}
	/* Both arrays are plain data. Counts have been bounded above. */
	static_assert(sizeof(*bos) % alignof(struct msm_gem_submit_cmd) == 0, "command alignment");
	const size_t bytesBO = (size_t)request->nr_bos * sizeof(*bos);
	const size_t bytesAll = bytesBO + (size_t)request->nr_cmds * sizeof(*cmds);
	bos = (struct msm_gem_submit_bo *)IOMallocData(bytesAll);
	if (!bos) return kIOReturnNoMemory;
	cmds = (struct msm_gem_submit_cmd *)((uint8_t *)bos + bytesBO);
	if (copyin((user_addr_t) request->bos, bos, request->nr_bos * sizeof(*bos)) != 0 ||
	    copyin((user_addr_t) request->cmds, cmds, request->nr_cmds * sizeof(*cmds)) != 0) {
		ret = kIOReturnVMError;
		goto out;
	}
	IOLockLock(gGPULock);
	if (gGPUFairMs != 0 && fYields && fLastFence != 0 && !redwood_gpu_done(fLastFence)) {
		uint64_t waited = mach_absolute_time();

		(void)gpuWait(fLastFence, gGPUFairMs);
		gGPUFairWaits++;
		gGPUFairWaited += mach_absolute_time() - waited;
	}
	validated = gGPURingSyncMs != 0 && fSurfaceCount != 0 && dada_gpu_rings();
	if (validated && (ret = waitProducer(bos, request->nr_bos)) != kIOReturnSuccess) {
		request->fence = 0;
		IOLockUnlock(gGPULock);
		goto out;
	}
	ret = kIOReturnBadArgument;
	/*
	 * The GPU reads memory and writes memory. What this processor's cache holds of an IOSurface
	 * (somebody has written it, or has read it, as the display's driver does, and the GPU is to
	 * draw into it again) goes out of the cache now: when the surface is said to have changed
	 * (its seed: who writes one is to lock it, and so does a program that has had the GPU draw
	 * into one: userland/src/eagl.c), and in any case once in a few milliseconds, which is once
	 * a frame and not once a submission: not everybody who draws into a surface says so (an
	 * application drawing a picture that is on the screen meanwhile). A surface this program
	 * has mapped, every time. The buffers made here need none of that, unless they are
	 * ordinary memory (gpu_cached=1).
	 */
	began = mach_absolute_time();
	if (!reportInterval) {
		nanoseconds_to_absolutetime(GPU_PUSH_AGAIN_MS * NSEC_PER_MSEC, &pushInterval);
		nanoseconds_to_absolutetime(5ULL * NSEC_PER_SEC, &reportInterval);
	}
	/* Validate handles once in the private copy. gGPULock excludes all
	 * handle recycling until command validation and fence publication finish. */
	again = pushInterval;
	for (uint32_t i = 0; i < request->nr_bos; i++) {
		/* waitProducer succeeded only after a complete pass under the
		 * current lock, including revalidation on every reacquisition. */
		struct gpu_buffer * b = validated ? &fBuffers[bos[i].handle - 1] : buffer(bos[i].handle);

		if (b == NULL) {
			bos[i].handle = 0;
			continue;
		}
		if (b->surface && b->surface->splashSlot >= 0)
			splashMask |= 1u << splashIndex(b->surface);
		const bool host = (b->flags & GPU_BUFFER_HOST) != 0;
		const uint64_t bytes = b->flushSize ? b->flushSize : b->size;
		if ((b->flags & GPU_BUFFER_COHERENT) != 0) {
			continue;
		}
		if (bos[i].flags & GPU_SUBMIT_BO_TRACK) {
			if (host) {
				gGPUStat.hostTrackedBytes += bytes;
			}
			continue;
		}
		if (host && gGPUHostReadOnlyCache != 0 &&
		    (b->flags & MSM_BO_GPU_READONLY) != 0) {
			gGPUStat.hostReadOnlyBytes += bytes;
			continue;
		}
		if (b->surface != NULL) {
			MiniIOSurface * s = b->surface;
			uint32_t seed = s->shared()->seed;

			/* a snapshot of its maker's memory (MiniIOSurface.h): taken again only when the maker has written the
			 * surface under a lock since, and then out of the cache; never merely because time has passed, which
			 * would copy whatever the maker has drawn into that memory since */
			if (s->snapshot != NULL && b->memory == s->snapshot) {
				if (seed == s->snapshotSeed) {
					continue;
				}
				memcpy(s->snapshot->getBytesNoCopy(), s->kpixels, (size_t) s->info.allocSize);
				s->snapshotSeed = seed;
				b->seed = seed;
				b->pushed = began;
			} else if (seed == b->seed && !b->seen && began - b->pushed < again) {
				continue;
			} else {
				b->seed = seed;
				b->pushed = began;
			}
		} else if (!(b->flags & GPU_BUFFER_HOST) && (!b->seen || !gGPUCached)) {
			continue;               /* (a kRedwoodHost buffer is the program's cached memory: pushed out every time) */
		}
		if (b->kernel == NULL) {
			continue;               /* (a buffer of no kernel mapping: write-combined for the program, nothing cached) */
		}
		if (batchCache) {
			dada_gpu_flush_cache_range(b->kernel, bytes);
		} else {
			redwood_gpu_to_memory(b->kernel, bytes);
		}
		gGPUStat.flushed += bytes;
		if (host) {
			gGPUStat.hostFlushedBytes += bytes;
		}
	}
	redwood_gpu_to_memory(NULL, 0);                 /* (and what was written last is in memory: a barrier) */
	gGPUStat.flushing += mach_absolute_time() - began;
	gGPUStat.buffers += request->nr_bos;
	for (uint32_t i = 0; i < request->nr_cmds; i++) {
		struct gpu_buffer * b = NULL;
		if (cmds[i].submit_idx < request->nr_bos) {
			uint32_t handle = bos[cmds[i].submit_idx].handle;
			if (handle) b = &fBuffers[handle - 1];
		}

		if (cmds[i].type != MSM_SUBMIT_CMD_BUF) {
			continue;                               /* the other kinds are for a GPU shared between address spaces */
		}
		if (b == NULL || cmds[i].nr_relocs != 0 || (cmds[i].size & 3) || (cmds[i].submit_offset & 3) ||
		    (uint64_t) cmds[i].submit_offset + cmds[i].size > b->size) {
			IOLog("RedwoodGPU: command buffer %u of a submission: buffer %u, offset %u, %u bytes, %u relocations: not taken\n",
			    i, cmds[i].submit_idx, cmds[i].submit_offset, cmds[i].size, cmds[i].nr_relocs);
			IOLockUnlock(gGPULock);
			goto out;
		}
		addresses[count] = b->address + cmds[i].submit_offset;
		words[count++] = cmds[i].size / 4;
	}
	/*
	 * (With two rings: the window server's to ring 0, everybody else's to ring 1. A client's submissions are all on one
	 * ring, so its own fences -- fLastFence for gpu_fair_ms, its buffers' -- are done in the order they were given.)
	 */
	if (splashMask) splashGates(splashMask, true);
	dada_gpu_next_ring(fYields ? 1 : 0);
	request->fence = redwood_gpu_submit(addresses, words, count);
	/*
	 * The ring is full and the core is not reading it: it has stopped. With gpu_recover=1 it is
	 * reset and given this submission again -- after a reset the ring is empty, so there is
	 * room for it. (A wait of a second or more notices a stopped core first, as a rule; this is
	 * for a program that submits without waiting.)
	 */
	if (request->fence == 0 && !gGPUReported) {
		redwood_gpu_report("the ring is full");
		gGPUReported = !redwood_gpu_recover();
		if (!gGPUReported) {
			dada_gpu_next_ring(fYields ? 1 : 0);
			request->fence = redwood_gpu_submit(addresses, words, count);
		}
	}
	if (request->fence) fLastFence = request->fence;
	if (gpu_log && request->fence != 0) {
		/* "tl: Q FENCE at US: N buffers, B of 4 MB or more, W words of commands": what was given (tl: q: what it took) */
		uint32_t big = 0, all_words = 0;
		uint64_t ns;

		for (uint32_t i = 0; i < request->nr_bos; i++) {
			struct gpu_buffer * b = (bos[i].handle ? &fBuffers[bos[i].handle - 1] : NULL);

			big += b != NULL && b->size >= (4u << 20);
		}
		for (uint32_t i = 0; i < count; i++) {
			all_words += words[i];
		}
		absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
		redwood_tl("tl: Q %u at %llu: %u buffers, %u big, %u words\n", request->fence, ns / 1000, request->nr_bos, big, all_words);
	}
	if (request->flags & MSM_SUBMIT_FENCE_FD_OUT) {
		request->fence_fd = -1;
	}
	/*
	 * The surfaces named are being drawn into, or read, until this submission is done: the
	 * display's driver waits for that before it puts one on the panel (MiniIOSurfaceDrawn()).
	 * (freedreno names every buffer for reading and writing alike, so which it is cannot be
	 * told; the last submission of a frame names the surface the frame is drawn into.)
	 */
	for (uint32_t i = 0; request->fence != 0 && i < request->nr_bos; i++) {
		struct gpu_buffer * b = (bos[i].handle ? &fBuffers[bos[i].handle - 1] : NULL);

		if (b != NULL) {
			b->fence = request->fence;
			if (b->surface != NULL) {
				/*
				 * (with two rings, also as the last of its ring: a surface named on both is drawn when both are done.
				 * waitProducer orders both directions when a surface changes rings.)
				 */
				if (dada_gpu_rings()) {
					b->surface->drawnOn[request->fence & 1] = request->fence;
				}
				__atomic_store_n(&b->surface->drawn, request->fence, __ATOMIC_RELEASE);
			}
		}
	}
	if (splashMask) splashGates(splashMask, false);
	reap();
	if (fSubmits++ < 4) {
		IOLog("RedwoodGPU: submission %u: %u command buffers, the first at %#llx, %u words\n", request->fence, count,
		    addresses[0], words[0]);
	}
	/* every five seconds in which something was submitted: how much, and what it cost here */
	gGPUStat.submissions++;
	gGPUStat.maxBO = MAX(gGPUStat.maxBO, request->nr_bos);
	gGPUStat.maxCmd = MAX(gGPUStat.maxCmd, request->nr_cmds);
	gGPUStat.commands += count;
	if (gGPUStat.since == 0) {
		gGPUStat.since = began;
	}
	if (mach_absolute_time() - gGPUStat.since >= reportInterval) {
		absolutetime_to_nanoseconds(mach_absolute_time() - gGPUStat.since, &nanos);
		uint64_t flushing, waiting, taking, worked;
		uint32_t timed, by[7];

		absolutetime_to_nanoseconds(gGPUStat.flushing, &flushing);
		gGPUStat.over = __atomic_exchange_n(&asyncOver, 0u, __ATOMIC_RELAXED);
		gGPUStat.waits += __atomic_exchange_n(&asyncWaits, 0u, __ATOMIC_RELAXED);
		gGPUStat.waiting += __atomic_exchange_n(&asyncWaiting, 0ULL, __ATOMIC_RELAXED);
		absolutetime_to_nanoseconds(gGPUStat.waiting, &waiting);
		absolutetime_to_nanoseconds(gGPUStat.taking, &taking);
		redwood_gpu_worked(&worked, &timed, by);
		uint64_t making;

		absolutetime_to_nanoseconds(gGPUStat.making, &making);
		IOLog("RedwoodGPU: buffers: %u made in %llu us each, %u kept ones given again (%llu MB kept), "
		    "%llu contiguous SMMU groups mapped since boot\n", gGPUStat.made,
		    gGPUStat.made ? making / NSEC_PER_USEC / gGPUStat.made : 0, gGPUStat.given_again, fKeptBytes >> 20,
		    (unsigned long long)dada_gpu_contiguous_groups());
		IOLog("RedwoodGPU: %u submissions in %llu ms: %u command buffers and %u buffers named, %llu KB out of the cache "
		    "in %llu us a submission; the GPU worked %llu us on each of %u (%u under 0.1 ms, %u under 0.25, %u under 0.5, "
		    "%u under 1, %u under 2, %u under 4, %u longer; %llu ms in all); %u waits of %llu us, %u over before they "
		    "began; %u IOSurfaces taken as buffers in %llu us each; %u buffers, %llu MB\n",
		    gGPUStat.submissions, nanos / NSEC_PER_MSEC, gGPUStat.commands, gGPUStat.buffers,
		    (gGPUStat.flushed >> 10) / gGPUStat.submissions, flushing / NSEC_PER_USEC / gGPUStat.submissions,
		    timed ? worked / timed : 0, timed, by[0], by[1], by[2], by[3], by[4], by[5], by[6], worked / 1000,
		    gGPUStat.waits, gGPUStat.waits ? waiting / NSEC_PER_USEC / gGPUStat.waits : 0, gGPUStat.over,
		    gGPUStat.surfaces, gGPUStat.surfaces ? taking / NSEC_PER_USEC / gGPUStat.surfaces : 0, fBufferCount,
		    fBufferBytes >> 20);
		if (gGPUStat.hostTrackedBytes || gGPUStat.hostReadOnlyBytes || gGPUStat.hostFlushedBytes) {
			IOLog("RedwoodGPU: host-cache/sub: rw_flushed=%llu KB ro_skipped=%llu KB track_skipped=%llu KB\n",
			    gGPUStat.hostFlushedBytes / gGPUStat.submissions / 1024,
			    gGPUStat.hostReadOnlyBytes / gGPUStat.submissions / 1024,
			    gGPUStat.hostTrackedBytes / gGPUStat.submissions / 1024);
		}
		if (gGPUFenceCounters) {
			uint64_t at;
			absolutetime_to_nanoseconds(mach_absolute_time(), &at);
			redwood_tl("RedwoodGPU: fence counters at_us=%llu interval_ms=%llu zero=%u zero_expired=%u "
			    "timed=%u timed_expired=%u cpu_prep_expired=%u\n", at / 1000, nanos / NSEC_PER_MSEC,
			    __atomic_exchange_n(&fenceZero, 0u, __ATOMIC_RELAXED), __atomic_exchange_n(&fenceZeroExpired, 0u, __ATOMIC_RELAXED), __atomic_exchange_n(&fenceTimed, 0u, __ATOMIC_RELAXED), __atomic_exchange_n(&fenceTimedExpired, 0u, __ATOMIC_RELAXED),
			    __atomic_exchange_n(&cpuPrepExpired, 0u, __ATOMIC_RELAXED));
		}
		{
			char by_pid[256];

			dada_gpu_worked_by(by_pid, sizeof(by_pid));
			if (by_pid[0]) {
				uint64_t when;
				absolutetime_to_nanoseconds(mach_absolute_time(), &when);
				redwood_tl("v75 bypid us=%llu%s\n", when / 1000, by_pid);
			}
			IOLog("RedwoodGPU: the GPU's time by process:%s\n", by_pid);
			if (gGPUFairMs != 0) {
				uint64_t waited;

				absolutetime_to_nanoseconds(gGPUFairWaited, &waited);
				IOLog("RedwoodGPU: %llu submissions waited for their program's last first (gpu_fair_ms=%u), %llu us each\n",
				    gGPUFairWaits, gGPUFairMs, gGPUFairWaits ? waited / 1000 / gGPUFairWaits : 0);
				gGPUFairWaits = gGPUFairWaited = 0;
			}
		}
		if (gpu_va != 0) {
			/*
			 * The address space itself, because nothing else said anything about it: what
			 * argument buffers and heaps are built on is that this allocator holds, and
			 * "lost" and "refused" are the two ways it stops holding (bsd/dev/
			 * redwood_adreno.c, redwood_gpu_address_free).
			 */
			uint64_t used, largest, lost;
			uint32_t live, refused;
			unsigned holes, most;

			redwood_gpu_space(&used, &live, &largest, &holes, &most, &lost, &refused);
			IOLog("RedwoodGPU: addresses: %llu MB in %u buffers, longest run free %llu MB, %u holes "
			    "(%u at most, of 1024), %llu KB lost, %u allocations refused\n", used >> 20, live,
			    largest >> 20, holes, most, lost >> 10, refused);
		}
		uint64_t v73At;
		absolutetime_to_nanoseconds(mach_absolute_time(), &v73At);
		const DeadlineSnapshot expired = takeDeadlineSnapshot();
		redwood_tl("v73 gpu us=%llu sub=%u bo=%u cmd=%u waits=%u wait_us=%llu flush_us=%llu timeout=%u prep=%u\n",
		    v73At / 1000, gGPUStat.submissions, gGPUStat.maxBO, gGPUStat.maxCmd, gGPUStat.waits,
		    waiting / 1000, flushing / 1000, expired.total,
		    __atomic_exchange_n(&v73PrepBusy, 0u, __ATOMIC_RELAXED));
		uint64_t producerNS = 0;
		absolutetime_to_nanoseconds(gGPURingSyncWaited, &producerNS);
		redwood_tl("v75 polls us=%llu probe_expired=%u short_expired=%u retry_expired=%u recheck=%u reject=%u\n",
		    v73At / 1000, gGPUStat.over, expired.shortCount,
		    expired.retries,
		    __atomic_exchange_n(&displayRechecks, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&displayRejected, 0u, __ATOMIC_RELAXED));
		redwood_tl("v75 spans us=%llu n=%u b0=%u b1=%u b2=%u b3=%u b4=%u b5=%u b6=%u make_us=%llu\n",
		    v73At / 1000, timed, by[0], by[1], by[2], by[3], by[4], by[5], by[6], making / 1000);
		redwood_tl("v75 sync us=%llu waits=%llu checks=%u slow=%u refused=%u stale=%u peak_us=%llu total_us=%llu retry_park=%u\n",
		    v73At / 1000, gGPURingSyncWaits, ringRescans, ringSlow, ringTimeout, ringInvalid, ringPeak, producerNS / 1000,
		    __atomic_exchange_n(&retryParks, 0u, __ATOMIC_RELAXED));
		if (expired.total)
			redwood_tl("v80 fence us=%llu first_short=%u first_long=%u retry_short=%u retry_long=%u\n",
			    v73At / 1000, expired.shortCount - expired.shortRetries,
			    expired.total - expired.retries - (expired.shortCount - expired.shortRetries),
			    expired.shortRetries, expired.retries - expired.shortRetries);
		if (ringReuses) redwood_tl("v77 surface reuse waits=%u\n", ringReuses);
		ringReuses = 0;
		gGPURingSyncWaits = gGPURingSyncWaited = ringPeak = 0;
		ringRescans = ringSlow = ringTimeout = ringInvalid = 0;
		redwood_tl("v74 submit us=%llu lookups=%u probes=%u hits=%u timed=%u work_us=%llu take_us=%llu\n",
		    v73At / 1000, gGPUStat.lookups, gGPUStat.probes, gGPUStat.hits, timed, worked, taking / 1000);
		bzero(&gGPUStat, sizeof(gGPUStat));
	}
	IOLockUnlock(gGPULock);
	ret = request->fence != 0 ? kIOReturnSuccess : kIOReturnTimeout;
out:
	IOFreeData(bos, bytesAll);
	return ret;
}

/* Pixels of the caller's (32 bits each, blue first) copied to the panel: for a test to show what it has drawn. */
IOReturn
RedwoodGPUUserClient::show(const struct redwood_show * request)
{
	uint64_t size = (uint64_t) request->rowBytes * request->height;
	uint8_t * pixels;
	IOReturn ret = kIOReturnSuccess;

	if (request->width == 0 || request->width > 4096 || request->height == 0 || request->height > 4096 ||
	    request->rowBytes < 4 * request->width) {
		return kIOReturnBadArgument;
	}
	pixels = (uint8_t *) IOMallocData(size);
	if (pixels == NULL) {
		return kIOReturnNoMemory;
	}
	if (copyin((user_addr_t) request->pixels, pixels, size) != 0) {
		ret = kIOReturnVMError;
	} else {
		MiniIOMobileFramebufferShow(pixels, request->width, request->height, request->rowBytes);
	}
	IOFreeData(pixels, size);
	return ret;
}

IOReturn
RedwoodGPUUserClient::clientMemoryForType(UInt32 type, IOOptionBits * options, IOMemoryDescriptor ** memory)
{
	struct gpu_buffer * b;
	IOReturn ret = kIOReturnBadArgument;

	IOLockLock(gGPULock);
	b = buffer(type);
	if (b != NULL) {
		b->memory->retain();
		b->seen = true;
		*memory = b->memory;
		*options = 0;
		ret = kIOReturnSuccess;
	}
	IOLockUnlock(gGPULock);
	return ret;
}

IOReturn
RedwoodGPUUserClient::externalMethod(uint32_t selector, IOExternalMethodArguments * args,
    IOExternalMethodDispatch * dispatch, OSObject * target, void * reference)
{
	union {
		struct msm_param param;
		struct msm_gem_new gemNew;
		struct msm_gem_info gemInfo;
		struct msm_gem_cpu_prep cpuPrep;
		struct msm_gem_submit submit;
		struct msm_wait_fence waitFence;
		struct msm_gem_madvise madvise;
		struct msm_submitqueue queue;
		struct msm_submitqueue_query query;
		struct drm_gem_close close;
		struct redwood_surface surface;
		struct redwood_host host;
		struct redwood_show show;
		struct redwood_worked worked;
	} r;
	size_t size = args->structureInputSize;
	struct gpu_buffer * b;
	IOReturn ret = kIOReturnSuccess;
	uint64_t zero = 0, waitBegan;

	if (args->structureInput != NULL && size >= 8 && ((const uint32_t *) args->structureInput)[0] == kTunnelMagic) {
		return tunnel((const uint32_t *) args->structureInput, size);  /* the pipeline-cache export (gExport) */
	}
	if (args->structureInput == NULL || size > sizeof(r) || fBuffers == NULL) {
		return kIOReturnBadArgument;
	}
	if (!redwood_gpu_ready() && selector != kRedwoodShow) {
		return kIOReturnNotReady;                       /* given back: the run is ending */
	}
	/* Both wait requests consume only their first 24 bytes. Keep the
	 * entire caller payload for the success reply. No partial request
	 * reads an uninitialized tail. */
	if (selector == kMsmWaitFence && size == sizeof(r.waitFence)) {
		memcpy(&r.waitFence, args->structureInput, sizeof(r.waitFence));
	} else if ((selector == kMsmWaitFence || selector == kMsmGemCpuPrep) &&
	    size == sizeof(r.cpuPrep)) {
		memcpy(&r, args->structureInput, sizeof(r.cpuPrep));
	} else {
		bzero(&r, sizeof(r));
		memcpy(&r, args->structureInput, size);
	}

	switch (selector) {
	case kMsmGetParam:
		ret = redwood_gpu_parameter(r.param.param, &r.param.value) ? kIOReturnSuccess : kIOReturnBadArgument;
		break;
	case kMsmSetParam:                              /* the program's name, for Linux's lists of who uses the GPU */
	case kMsmGemCpuFini:
	case kMsmSubmitQueueClose:
		break;
	case kMsmGemNew:
		ret = gemNew(&r.gemNew);
		if (ret != kIOReturnSuccess) {
			static uint32_t v73Failures;
			if (__atomic_fetch_add(&v73Failures, 1u, __ATOMIC_RELAXED) < 32) {
				uint64_t at;
				absolutetime_to_nanoseconds(mach_absolute_time(), &at);
				redwood_tl("v73 gemfail us=%llu pid=%d bytes=%llu ret=%#x\n",
				    at / 1000, proc_selfpid(), (unsigned long long)r.gemNew.size, (unsigned)ret);
			}
		}
		break;
	case kMsmGemInfo:
		ret = gemInfo(&r.gemInfo);
		break;
	case kMsmGemCpuPrep:                            /* is the GPU done with a buffer: with every submission that named it */
		waitBegan = !gGPUFencePollFast || gWaitLines ? mach_absolute_time() : 0;
		{
			uint64_t patience_us = (r.cpuPrep.op & MSM_PREP_NOSYNC) ? 0 : microsecondsUntil(&r.cpuPrep.timeout);
			uint32_t raw[3] = { 0, 0, 0 };
			uint32_t fences[3] = { 0, 0, 0 };
			uint32_t fenceCount = 0;

			IOLockLock(gGPULock);
			struct gpu_buffer * b = buffer(r.cpuPrep.handle);
			uint32_t fence = b != NULL ? b->fence : redwood_gpu_last();
			if (dada_gpu_rings()) {
				raw[0] = fence;
				if (b == NULL) {
					raw[0] = dada_gpu_last_on(0);
					raw[1] = dada_gpu_last_on(1);
				} else if (b->surface != NULL) {
					raw[1] = b->surface->drawnOn[0];
					raw[2] = b->surface->drawnOn[1];
				}
				fenceCount = redwood_dedup_fences(raw, 3, fences);
			} else {
				if (b != NULL && b->surface != NULL && (int32_t)(b->surface->drawn - fence) > 0) {
					fence = b->surface->drawn;
				}
				if (fence != 0) {
					fences[0] = fence;
					fenceCount = 1;
				}
			}
			IOLockUnlock(gGPULock);

			bool done = fenceCount == 0 || gpuWaitListLockFree(fences, fenceCount, patience_us);
			if (!done) {
				if (patience_us) __atomic_fetch_add(&v73PrepBusy, 1u, __ATOMIC_RELAXED);
				ret = kIOReturnBusy;
				if (patience_us == 0 && !(r.cpuPrep.op & MSM_PREP_NOSYNC)) {
					if (gGPUFenceCounters) {
						__atomic_fetch_add(&cpuPrepExpired, 1u, __ATOMIC_RELAXED);
					}
					waitOver(&r.cpuPrep.timeout, fences[0]);
				}
			}
		}
		if (!gGPUFencePollFast || gWaitLines) {
			slowWait("cpu-prep", waitBegan);
		}
		break;
	case kMsmGemSubmit:
		ret = submit(&r.submit);
		break;
	case kMsmWaitFence:
		waitBegan = !gGPUFencePollFast || gWaitLines ? mach_absolute_time() : 0;
		{
			uint64_t patience_us = microsecondsUntil(&r.waitFence.timeout, gGPUFenceUptime);
			if (gGPUFenceCounters) {
				if (patience_us == 0) {
					__atomic_fetch_add(&fenceZero, 1u, __ATOMIC_RELAXED);
				} else {
					__atomic_fetch_add(&fenceTimed, 1u, __ATOMIC_RELAXED);
				}
			}
			const uint32_t ticket = r.waitFence.fence;
			const bool retry = patience_us != 0 && ticket != 0 &&
			    __atomic_load_n(&retryFence[ticket & 1u], __ATOMIC_RELAXED) == ticket;
			if (!gpuWaitLockFree(ticket, patience_us, retry)) {
				if (patience_us && !retry)
					__atomic_store_n(&retryFence[ticket & 1u], ticket, __ATOMIC_RELAXED);
				if (patience_us) countDeadlineMiss(patience_us, retry);
				if (gGPUFenceCounters) {
					if (patience_us == 0) {
						__atomic_fetch_add(&fenceZeroExpired, 1u, __ATOMIC_RELAXED);
					} else {
						__atomic_fetch_add(&fenceTimedExpired, 1u, __ATOMIC_RELAXED);
					}
				}
				ret = kIOReturnTimeout;
				/* v43: cross-poll stall watchdog catches hangs even when userspace polls with
				 * short or zero timeouts, and throttles spin loops to prevent thermal runaway. */
				observeStall(ticket, dada_gpu_rings() ? ticket & 1u : 0u);
				if (patience_us == 0) {
					waitOver(&r.waitFence.timeout, r.waitFence.fence, gGPUFenceUptime);
				}
			}
		}
		if (!gGPUFencePollFast || gWaitLines) {
			slowWait("fence", waitBegan);
		}
		break;
	case kMsmGemMadvise:
		r.madvise.retained = 1;
		break;
	case kMsmSubmitQueueNew:
		r.queue.id = ++fNextQueue;
		break;
	case kMsmSubmitQueueQuery:                      /* how often the GPU has faulted on this client's commands */
		if (r.query.data != 0 && r.query.len >= sizeof(zero)) {
			copyout(&zero, (user_addr_t) r.query.data, sizeof(zero));
		}
		break;
	case kDrmGemClose: {
		struct gpu_zpool_batch zbatch = {};
		IOLockLock(gGPULock);
		b = buffer(r.close.handle);
		if (b == NULL) {
			ret = kIOReturnBadArgument;
		} else {
			freeBuffer(b, &zbatch);
			reap(&zbatch);
		}
		IOLockUnlock(gGPULock);
		gpuZeroPoolSubmitBatch(&zbatch);
		break;
	}
	case kRedwoodGPUWorked:
		/*
		 * Under gGPULock because redwood_gpu_worked() calls gpu_times(), which reads the
		 * scratch page and advances the same counters the submit path advances -- and
		 * submit() holds this lock while it does exactly that. The output goes back
		 * through the common copy at the end of this method, so a caller that passes a
		 * struct of this size in gets it filled on the way out; one that passes fewer
		 * bytes gets as many as it asked for, and the rest of the numbers are lost with
		 * the reset, which is the one way to misuse this request.
		 */
		IOLockLock(gGPULock);
		redwood_gpu_worked(&r.worked.microseconds, &r.worked.submissions, r.worked.by);
		IOLockUnlock(gGPULock);
		break;
	case kRedwoodSurface: {
		static uint32_t said;
		uint32_t asked = r.surface.handle;

		ret = surfaceBuffer(&r.surface);
		/* (the first few, and every refusal of the first forty: which surfaces a program could not have) */
		if (said < 40 && (ret != kIOReturnSuccess || said < 12)) {
			said++;
			IOLog("RedwoodGPU: surface %u%s for pid %d: %#x (%ux%u '%c%c%c%c', %u a row, offset %u, %llu bytes)\n",
			    r.surface.surface, asked == kRedwoodDescribe ? " described" : "", proc_selfpid(), ret, r.surface.width,
			    r.surface.height, (char) (r.surface.pixelFormat >> 24), (char) (r.surface.pixelFormat >> 16),
			    (char) (r.surface.pixelFormat >> 8), (char) r.surface.pixelFormat, r.surface.rowBytes,
			    r.surface.offset, r.surface.size);
		}
		break;
	}
	case kRedwoodShow:
		ret = show(&r.show);
		break;
	case kRedwoodHost:
		ret = hostBuffer(&r.host);
		break;
	default:
		IOLog("RedwoodGPU: request %#x (%zu bytes) is not known here\n", selector, size);
		ret = kIOReturnUnsupported;
		break;
	}
	if (ret == kIOReturnSuccess && args->structureOutput != NULL) {
		if (args->structureOutputSize > size) {
			args->structureOutputSize = (uint32_t) size;
		}
		memcpy(args->structureOutput, &r, args->structureOutputSize);
	}
	return ret;
}
