/*
 * Global asynchronous pre-zeroing reclaim pool (Phase G11-G1 / zpool 2.0):
 * Eliminates 4.3-9.6 ms synchronous single-core 32 MiB buffer allocation/zeroing spikes in gemNew()
 * when a new or newly-woken process allocates large GPU buffers (e.g. cold app launch / MapKit).
 *
 * Concurrency & isolation invariants:
 *  1. Strict two-queue separation: dirty descriptors enter pending[] ONLY after SMMU unmap + TLB
 *     flush and ONLY when getRetainCount() == 1 (zero lingering user IOMemoryMap). Only the low-
 *     priority background worker ("redwood-gpu-zpool") zeroes + dc-civac-flushes a descriptor
 *     outside all locks and commits it into ready[]. gemNew() pops EXCLUSIVELY from ready[].
 *  2. Hard two-bucket quotas (192 MiB / 16 slots): dedicated 32 MiB big bucket (128 MiB / 4 slots,
 *     prioritized by worker) + mid-size 4..<32 MiB bucket (64 MiB / 12 slots, FIFO oldest-mid
 *     eviction when full so mid buffers can never starve 32 MiB allocations).
 *  3. Disjoint lock domains: gZeroPoolLock is NEVER acquired while holding gGPULock, and gGPULock
 *     is NEVER acquired while holding gZeroPoolLock. Buffers staged under gGPULock (including
 *     submit() -> reap(&zbatch)) are submitted only after IOLockUnlock(gGPULock).
 *  4. No heavy work or descriptor release under gZeroPoolLock: bzero, dc civac, IOLog, prewarm
 *     allocation, and IOBufferMemoryDescriptor::release() ALWAYS execute outside gZeroPoolLock.
 *  5. Immediate full drain on reclaimMemory() (VM pressure) and RedwoodGPUStop() (shutdown) with
 *     monotonic drain_gen so in-flight worker / prewarm items abort and release outside lock.
 */
extern "C" kern_return_t kernel_thread_start_priority(
	thread_continue_t continuation,
	void * parameter,
	integer_t priority,
	thread_t * new_thread);

static TUNABLE(uint32_t, gGPUZeroPool, "gpu_zero_pool", 1);
static TUNABLE(uint32_t, gGPUZeroPrewarm, "gpu_zero_prewarm", 2);

/* BEGIN REDWOOD_ZPOOL_CORE */
#define GPU_ZPOOL_BIG_BYTES             (32ull << 20)
#define GPU_ZPOOL_BIG_SLOTS             4u
#define GPU_ZPOOL_BIG_MAX               (128ull << 20)
#define GPU_ZPOOL_MID_SLOTS             12u
#define GPU_ZPOOL_MID_MAX               (64ull << 20)
#define GPU_ZPOOL_MAX_BUCKET_SLOTS      GPU_ZPOOL_MID_SLOTS
#define GPU_ZPOOL_SLOTS                 (GPU_ZPOOL_BIG_SLOTS + GPU_ZPOOL_MID_SLOTS)
#define GPU_ZPOOL_MIN_BYTES             (4ull << 20)
#define GPU_ZPOOL_MAX_ITEM              GPU_ZPOOL_BIG_BYTES
#define GPU_ZPOOL_MAX_BYTES             (GPU_ZPOOL_BIG_MAX + GPU_ZPOOL_MID_MAX)

struct redwood_zpool_item {
	void *          handle;
	uint64_t        size;
};

struct redwood_zpool_bucket {
	struct redwood_zpool_item       pending[GPU_ZPOOL_MAX_BUCKET_SLOTS];
	uint32_t                        pending_count;
	uint64_t                        pending_bytes;
	struct redwood_zpool_item       ready[GPU_ZPOOL_MAX_BUCKET_SLOTS];
	uint32_t                        ready_count;
	uint64_t                        ready_bytes;
	uint64_t                        in_flight_bytes;
	uint32_t                        max_slots;
	uint64_t                        max_bytes;
	uint64_t                        hit;
	uint64_t                        miss;
	uint64_t                        async_zeroed;
};

struct redwood_zpool_core {
	struct redwood_zpool_bucket     big;    /* == 32 MiB: 128 MiB / 4 slots */
	struct redwood_zpool_bucket     mid;    /* 4..<32 MiB: 64 MiB / 12 slots (FIFO evict) */
	uint64_t                        drain_gen;
	bool                            shutdown;
	uint64_t                        enqueued;
	uint64_t                        dropped_full;
	uint64_t                        drained;
	uint64_t                        evicted_mid;
	uint64_t                        prewarmed;
};

static inline void
redwood_zpool_ensure_init(struct redwood_zpool_core * c)
{
	if (c->big.max_slots == 0) {
		c->big.max_slots = GPU_ZPOOL_BIG_SLOTS;
		c->big.max_bytes = GPU_ZPOOL_BIG_MAX;
	}
	if (c->mid.max_slots == 0) {
		c->mid.max_slots = GPU_ZPOOL_MID_SLOTS;
		c->mid.max_bytes = GPU_ZPOOL_MID_MAX;
	}
}

static inline bool
redwood_zpool_size_ok(uint64_t size)
{
	return size >= GPU_ZPOOL_MIN_BYTES && size <= GPU_ZPOOL_MAX_ITEM && (size & 4095ull) == 0;
}

static inline struct redwood_zpool_bucket *
redwood_zpool_bucket_for(struct redwood_zpool_core * c, uint64_t size)
{
	return size == GPU_ZPOOL_BIG_BYTES ? &c->big : &c->mid;
}

static inline uint64_t
redwood_zpool_bucket_bytes(const struct redwood_zpool_bucket * b)
{
	return b->pending_bytes + b->in_flight_bytes + b->ready_bytes;
}

static inline uint64_t
redwood_zpool_total_bytes(const struct redwood_zpool_core * c)
{
	return redwood_zpool_bucket_bytes(&c->big) + redwood_zpool_bucket_bytes(&c->mid);
}

static inline bool
redwood_zpool_bucket_evict_oldest(struct redwood_zpool_bucket * b, struct redwood_zpool_item * evicted,
    uint32_t ev_cap, uint32_t * ev_count)
{
	if (evicted == NULL || ev_count == NULL || *ev_count >= ev_cap) {
		return false;
	}
	if (b->ready_count > 0) {
		struct redwood_zpool_item old = b->ready[0];
		for (uint32_t i = 1; i < b->ready_count; i++) {
			b->ready[i - 1] = b->ready[i];
		}
		b->ready_count--;
		b->ready[b->ready_count].handle = NULL;
		b->ready[b->ready_count].size = 0;
		b->ready_bytes = b->ready_bytes >= old.size ? (b->ready_bytes - old.size) : 0;
		evicted[(*ev_count)++] = old;
		return true;
	}
	if (b->pending_count > 0) {
		struct redwood_zpool_item old = b->pending[0];
		for (uint32_t i = 1; i < b->pending_count; i++) {
			b->pending[i - 1] = b->pending[i];
		}
		b->pending_count--;
		b->pending[b->pending_count].handle = NULL;
		b->pending[b->pending_count].size = 0;
		b->pending_bytes = b->pending_bytes >= old.size ? (b->pending_bytes - old.size) : 0;
		evicted[(*ev_count)++] = old;
		return true;
	}
	return false;
}

static inline bool
redwood_zpool_enqueue_pending(struct redwood_zpool_core * c, void * handle, uint64_t size, bool enabled,
    struct redwood_zpool_item * evicted, uint32_t ev_cap, uint32_t * ev_count)
{
	redwood_zpool_ensure_init(c);
	if (!enabled || c->shutdown || handle == NULL || !redwood_zpool_size_ok(size)) {
		return false;
	}
	struct redwood_zpool_bucket * b = redwood_zpool_bucket_for(c, size);
	if (b == &c->mid) {
		while ((b->pending_count >= b->max_slots ||
		        (b->pending_count + b->ready_count) >= b->max_slots ||
		        redwood_zpool_bucket_bytes(b) + size > b->max_bytes)) {
			if (!redwood_zpool_bucket_evict_oldest(b, evicted, ev_cap, ev_count)) {
				break;
			}
			c->evicted_mid++;
		}
	}
	if (b->pending_count >= b->max_slots ||
	    (b->pending_count + b->ready_count) >= b->max_slots ||
	    redwood_zpool_bucket_bytes(b) + size > b->max_bytes) {
		c->dropped_full++;
		return false;
	}
	b->pending[b->pending_count].handle = handle;
	b->pending[b->pending_count].size = size;
	b->pending_count++;
	b->pending_bytes += size;
	c->enqueued++;
	return true;
}

/* Reserve a 32 MiB slot for the background worker. An active drain invalidates it. */
static inline bool
redwood_zpool_begin_prewarm(struct redwood_zpool_core * c, uint64_t size, bool enabled, uint64_t * out_gen)
{
	redwood_zpool_ensure_init(c);
	if (!enabled || c->shutdown || size != GPU_ZPOOL_BIG_BYTES) {
		return false;
	}
	struct redwood_zpool_bucket * b = &c->big;
	if ((b->pending_count + b->ready_count) >= b->max_slots ||
	    redwood_zpool_bucket_bytes(b) + size > b->max_bytes) {
		return false;
	}
	b->in_flight_bytes += size;
	*out_gen = c->drain_gen;
	return true;
}

/* Worker always prioritizes 32 MiB big bucket ahead of mid-size bucket. */
static inline bool
redwood_zpool_pop_pending(struct redwood_zpool_core * c, struct redwood_zpool_item * out, uint64_t * out_gen)
{
	redwood_zpool_ensure_init(c);
	if (c->shutdown) {
		return false;
	}
	struct redwood_zpool_bucket * b = NULL;
	if (c->big.pending_count > 0) {
		b = &c->big;
	} else if (c->mid.pending_count > 0) {
		b = &c->mid;
	} else {
		return false;
	}
	*out = b->pending[0];
	for (uint32_t i = 1; i < b->pending_count; i++) {
		b->pending[i - 1] = b->pending[i];
	}
	b->pending_count--;
	b->pending[b->pending_count].handle = NULL;
	b->pending[b->pending_count].size = 0;
	b->pending_bytes = b->pending_bytes >= out->size ? (b->pending_bytes - out->size) : 0;
	b->in_flight_bytes += out->size;
	*out_gen = c->drain_gen;
	return true;
}

static inline bool
redwood_zpool_commit_clean(struct redwood_zpool_core * c, void * handle, uint64_t size, uint64_t pop_gen,
    bool zeroed_ok, bool enabled, struct redwood_zpool_item * evicted, uint32_t ev_cap, uint32_t * ev_count)
{
	redwood_zpool_ensure_init(c);
	struct redwood_zpool_bucket * b = redwood_zpool_bucket_for(c, size);
	b->in_flight_bytes = b->in_flight_bytes >= size ? (b->in_flight_bytes - size) : 0;
	if (!zeroed_ok || !enabled || c->shutdown || c->drain_gen != pop_gen || handle == NULL ||
	    !redwood_zpool_size_ok(size)) {
		return false;
	}
	if (b == &c->mid) {
		while ((b->ready_count >= b->max_slots ||
		        redwood_zpool_bucket_bytes(b) + size > b->max_bytes)) {
			if (!redwood_zpool_bucket_evict_oldest(b, evicted, ev_cap, ev_count)) {
				break;
			}
			c->evicted_mid++;
		}
	}
	if (b->ready_count >= b->max_slots ||
	    redwood_zpool_bucket_bytes(b) + size > b->max_bytes) {
		c->dropped_full++;
		return false;
	}
	b->ready[b->ready_count].handle = handle;
	b->ready[b->ready_count].size = size;
	b->ready_count++;
	b->ready_bytes += size;
	b->async_zeroed++;
	return true;
}

static inline void *
redwood_zpool_take_clean(struct redwood_zpool_core * c, uint64_t size, bool enabled)
{
	redwood_zpool_ensure_init(c);
	if (!enabled || c->shutdown || !redwood_zpool_size_ok(size)) {
		return NULL;
	}
	struct redwood_zpool_bucket * b = redwood_zpool_bucket_for(c, size);
	for (uint32_t i = b->ready_count; i > 0; i--) {
		uint32_t idx = i - 1;
		if (b->ready[idx].size == size) {
			void * handle = b->ready[idx].handle;
			for (uint32_t j = idx + 1; j < b->ready_count; j++) {
				b->ready[j - 1] = b->ready[j];
			}
			b->ready_count--;
			b->ready[b->ready_count].handle = NULL;
			b->ready[b->ready_count].size = 0;
			b->ready_bytes = b->ready_bytes >= size ? (b->ready_bytes - size) : 0;
			b->hit++;
			return handle;
		}
	}
	b->miss++;
	return NULL;
}

static inline uint32_t
redwood_zpool_drain_bucket(struct redwood_zpool_bucket * b, struct redwood_zpool_item * out, uint32_t out_cap,
    uint32_t n, uint64_t * freed)
{
	for (uint32_t i = 0; i < b->ready_count && n < out_cap; i++) {
		out[n++] = b->ready[i];
		*freed += b->ready[i].size;
		b->ready[i].handle = NULL;
		b->ready[i].size = 0;
	}
	b->ready_count = 0;
	b->ready_bytes = 0;
	for (uint32_t i = 0; i < b->pending_count && n < out_cap; i++) {
		out[n++] = b->pending[i];
		*freed += b->pending[i].size;
		b->pending[i].handle = NULL;
		b->pending[i].size = 0;
	}
	b->pending_count = 0;
	b->pending_bytes = 0;
	return n;
}

static inline uint32_t
redwood_zpool_drain(struct redwood_zpool_core * c, struct redwood_zpool_item * out, uint32_t out_cap,
    bool mark_shutdown, uint64_t * out_bytes)
{
	uint32_t n = 0;
	uint64_t freed = 0;

	redwood_zpool_ensure_init(c);
	c->drain_gen++;
	if (mark_shutdown) {
		c->shutdown = true;
	}
	n = redwood_zpool_drain_bucket(&c->big, out, out_cap, n, &freed);
	n = redwood_zpool_drain_bucket(&c->mid, out, out_cap, n, &freed);
	c->drained += n;
	if (out_bytes != NULL) {
		*out_bytes = freed;
	}
	return n;
}
/* END REDWOOD_ZPOOL_CORE */

#define GPU_ZPOOL_BATCH_MAX     16u

struct gpu_zpool_batch_item {
	IOBufferMemoryDescriptor *      memory;
	uint64_t                        size;
};

struct gpu_zpool_batch {
	struct gpu_zpool_batch_item     items[GPU_ZPOOL_BATCH_MAX];
	uint32_t                        count;
};

static IOLock * gZeroPoolLock;
static struct redwood_zpool_core gZeroPoolCore;
static bool gZeroPoolWorkerRunning;
static bool gZeroPoolRefill;
static uint64_t gZeroPoolRefillAfter;

static uint64_t
gpuZeroPoolReserveBytes(void)
{
	return MIN(gGPUZeroPrewarm, GPU_ZPOOL_BIG_SLOTS) * GPU_ZPOOL_BIG_BYTES;
}

/* Stage an unmapped, GPU-idle buffer under gGPULock without touching gZeroPoolLock. */
static inline bool
gpuZeroPoolStage(struct gpu_zpool_batch * batch, IOMemoryDescriptor * memory, uint64_t size, uint32_t flags)
{
	if (batch == NULL || memory == NULL || gZeroPoolLock == NULL || gGPUZeroPool == 0 || gGPUCached) {
		return false;
	}
	if ((flags & GPU_BUFFER_HOST) != 0 || gGPUCoherent != ((flags & GPU_BUFFER_COHERENT) != 0) ||
	    !redwood_zpool_size_ok(size) ||
	    batch->count >= GPU_ZPOOL_BATCH_MAX) {
		return false;
	}
	IOBufferMemoryDescriptor * buf = OSDynamicCast(IOBufferMemoryDescriptor, memory);
	if (buf == NULL || (uint64_t) buf->getLength() != size) {
		return false;
	}
	/* Refuse if any userland IOMemoryMap or external retain still references this descriptor. */
	if (buf->getRetainCount() != 1) {
		return false;
	}
	batch->items[batch->count].memory = buf;
	batch->items[batch->count].size = size;
	batch->count++;
	return true;
}

/* Submit staged buffers to pending_zero OUTSIDE gGPULock (and after SMMU TLB flush). */
static void
gpuZeroPoolSubmitBatch(struct gpu_zpool_batch * batch)
{
	if (batch == NULL || batch->count == 0) {
		return;
	}
	struct redwood_zpool_item evicted[2 * GPU_ZPOOL_MID_SLOTS];
	uint32_t evCount = 0;
	bool wake = false;
	if (gZeroPoolLock != NULL) {
		IOLockLock(gZeroPoolLock);
		for (uint32_t i = 0; i < batch->count; i++) {
			if (batch->items[i].memory != NULL &&
			    redwood_zpool_enqueue_pending(&gZeroPoolCore, batch->items[i].memory,
			        batch->items[i].size, gGPUZeroPool != 0 && !gGPUCached && gZeroPoolWorkerRunning,
			        evicted, 2 * GPU_ZPOOL_MID_SLOTS, &evCount)) {
				batch->items[i].memory = NULL;
				wake = true;
			}
		}
		if (wake) {
			IOLockWakeup(gZeroPoolLock, &gZeroPoolCore, true);
		}
		IOLockUnlock(gZeroPoolLock);
	}
	/* Release any rejected or FIFO-evicted items completely outside all locks. */
	for (uint32_t i = 0; i < batch->count; i++) {
		if (batch->items[i].memory != NULL) {
			batch->items[i].memory->release();
			batch->items[i].memory = NULL;
		}
	}
	for (uint32_t i = 0; i < evCount; i++) {
		if (evicted[i].handle != NULL) {
			((IOBufferMemoryDescriptor *) evicted[i].handle)->release();
		}
	}
	batch->count = 0;
}

/* Pop a pre-zeroed, dc-civac-flushed descriptor from ready_clean OUTSIDE gGPULock. */
static IOBufferMemoryDescriptor *
gpuZeroPoolTake(uint64_t size)
{
	if (gZeroPoolLock == NULL || gGPUZeroPool == 0 || gGPUCached || !redwood_zpool_size_ok(size)) {
		return NULL;
	}
	IOLockLock(gZeroPoolLock);
	void * handle = redwood_zpool_take_clean(&gZeroPoolCore, size, gGPUZeroPool != 0 && !gGPUCached);
	if (size == GPU_ZPOOL_BIG_BYTES && gZeroPoolWorkerRunning && !gZeroPoolCore.shutdown &&
	    !gZeroPoolRefill && redwood_zpool_bucket_bytes(&gZeroPoolCore.big) < gpuZeroPoolReserveBytes() &&
	    mach_absolute_time() >= gZeroPoolRefillAfter) {
		gZeroPoolRefill = true;
		IOLockWakeup(gZeroPoolLock, &gZeroPoolCore, true);
	}
	IOLockUnlock(gZeroPoolLock);
	return (IOBufferMemoryDescriptor *) handle;
}

/* Drain ready_clean + pending_zero OUTSIDE gGPULock; release descriptors outside all locks. */
static uint64_t
gpuZeroPoolDrain(bool markShutdown)
{
	struct redwood_zpool_item drained[2 * GPU_ZPOOL_SLOTS];
	uint32_t count = 0;
	uint64_t freed = 0;

	if (gZeroPoolLock == NULL) {
		return 0;
	}
	IOLockLock(gZeroPoolLock);
	gZeroPoolRefill = false;
	clock_interval_to_deadline(2, NSEC_PER_SEC, &gZeroPoolRefillAfter);
	count = redwood_zpool_drain(&gZeroPoolCore, drained, 2 * GPU_ZPOOL_SLOTS, markShutdown, &freed);
	if (markShutdown) {
		IOLockWakeup(gZeroPoolLock, &gZeroPoolCore, false);
	}
	IOLockUnlock(gZeroPoolLock);
	for (uint32_t i = 0; i < count; i++) {
		if (drained[i].handle != NULL) {
			((IOBufferMemoryDescriptor *) drained[i].handle)->release();
		}
	}
	return freed;
}

static void
redwood_gpu_zpool_worker(void * arg __unused, wait_result_t wr __unused)
{
	IOLockLock(gZeroPoolLock);
	while (!gZeroPoolCore.shutdown) {
		struct redwood_zpool_item item = {};
		uint64_t popGen = 0;
		bool fresh = false;
		if (!redwood_zpool_pop_pending(&gZeroPoolCore, &item, &popGen)) {
			fresh = gZeroPoolRefill &&
			    redwood_zpool_bucket_bytes(&gZeroPoolCore.big) < gpuZeroPoolReserveBytes() &&
			    redwood_zpool_begin_prewarm(&gZeroPoolCore, GPU_ZPOOL_BIG_BYTES,
			    gGPUZeroPool != 0 && !gGPUCached, &popGen);
			if (!fresh) {
				gZeroPoolRefill = false;
				IOLockSleep(gZeroPoolLock, &gZeroPoolCore, THREAD_UNINT);
				continue;
			}
			item.size = GPU_ZPOOL_BIG_BYTES;
		}
		IOLockUnlock(gZeroPoolLock);

		IOBufferMemoryDescriptor * mem = (IOBufferMemoryDescriptor *) item.handle;
		bool zeroedOk;
		if (fresh) {
			mem = gpuAllocateBuffer((vm_size_t)item.size);
			zeroedOk = mem != NULL && mem->prepare() == kIOReturnSuccess;
			if (zeroedOk) {
				/* prepare() zero-fills new anonymous pages. Coherent mappings only
				 * need publication ordering, as in the foreground GEM path. */
				if (gGPUCoherent && gGPUCoherentZero != 0) {
					redwood_gpu_to_memory(NULL, 0);
				} else {
					zeroedOk = gpuZeroBuffer(mem, item.size);
				}
			}
		} else {
			zeroedOk = gpuZeroBuffer(mem, item.size);
		}

		struct redwood_zpool_item evicted[GPU_ZPOOL_MAX_BUCKET_SLOTS];
		uint32_t evCount = 0;
		IOLockLock(gZeroPoolLock);
		bool kept = redwood_zpool_commit_clean(&gZeroPoolCore, mem, item.size, popGen,
		    zeroedOk, gGPUZeroPool != 0 && !gGPUCached, evicted, GPU_ZPOOL_MAX_BUCKET_SLOTS, &evCount);
		if (fresh && kept) {
			gZeroPoolCore.prewarmed++;
		} else if (fresh && popGen == gZeroPoolCore.drain_gen) {
			/* Retry a failed reservation only after the next allocation asks for it. */
			gZeroPoolRefill = false;
		}
		if (!kept || evCount > 0) {
			IOLockUnlock(gZeroPoolLock);
			if (!kept && mem != NULL) {
				mem->release();
			}
			for (uint32_t e = 0; e < evCount; e++) {
				if (evicted[e].handle != NULL) {
					((IOBufferMemoryDescriptor *) evicted[e].handle)->release();
				}
			}
			IOLockLock(gZeroPoolLock);
		}
	}
	gZeroPoolWorkerRunning = false;
	IOLockWakeup(gZeroPoolLock, &gZeroPoolWorkerRunning, false);
	IOLockUnlock(gZeroPoolLock);
	thread_terminate(current_thread());
}

static void
gpuZeroPoolStart(void)
{
	gZeroPoolLock = IOLockAlloc();
	if (gZeroPoolLock == NULL) {
		return;
	}
	bzero(&gZeroPoolCore, sizeof(gZeroPoolCore));
	redwood_zpool_ensure_init(&gZeroPoolCore);
	gZeroPoolWorkerRunning = false;
	if (gGPUZeroPool == 0 || gGPUCached) {
		return;
	}
	IOLockLock(gZeroPoolLock);
	gZeroPoolWorkerRunning = true;
	gZeroPoolRefill = true;
	IOLockUnlock(gZeroPoolLock);
	thread_t worker = THREAD_NULL;
	/* Priority 46 == XNU BASEPRI_BACKGROUND: below BASEPRI_KERNEL (81) & UI compositor threads. */
	if (kernel_thread_start_priority(&redwood_gpu_zpool_worker, NULL, 46, &worker) == KERN_SUCCESS) {
		thread_set_thread_name(worker, "redwood-gpu-zpool");
		thread_deallocate(worker);
		IOLog("RedwoodGPU: async zero-pool 2.0 active (cap=%llu MB: big=%llu MB/%u + mid=%llu MB/%u, prewarm=%u)\n",
		    GPU_ZPOOL_MAX_BYTES >> 20, GPU_ZPOOL_BIG_MAX >> 20, GPU_ZPOOL_BIG_SLOTS,
		    GPU_ZPOOL_MID_MAX >> 20, GPU_ZPOOL_MID_SLOTS,
		    gGPUZeroPrewarm > GPU_ZPOOL_BIG_SLOTS ? GPU_ZPOOL_BIG_SLOTS : gGPUZeroPrewarm);
	} else {
		IOLockLock(gZeroPoolLock);
		gZeroPoolWorkerRunning = false;
		gZeroPoolCore.shutdown = true;
		IOLockUnlock(gZeroPoolLock);
		IOLog("RedwoodGPU: async zero-pool worker failed to start (disabled)\n");
	}
}

static void
gpuZeroPoolStop(void)
{
	if (gZeroPoolLock == NULL) {
		return;
	}
	(void)gpuZeroPoolDrain(true);
	uint64_t deadline = 0;
	clock_interval_to_deadline(2, NSEC_PER_SEC, &deadline);
	IOLockLock(gZeroPoolLock);
	while (gZeroPoolWorkerRunning) {
		if (IOLockSleepDeadline(gZeroPoolLock, &gZeroPoolWorkerRunning, deadline, THREAD_UNINT) == THREAD_TIMED_OUT) {
			break;
		}
	}
	IOLockUnlock(gZeroPoolLock);
}
