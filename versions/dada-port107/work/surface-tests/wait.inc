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

/* Pure-integer wraparound-safe newest fence selector for a single FIFO ring (host-testable, FP_ARITH=0):
 * collapses N in-flight Ring-1 surface fences into one newest fence wait, eliminating N-1 redundant
 * gGPULock unlock/relock cycles during multi-layer 120 Hz + camera composition with no 16-fence cap. */
static inline uint32_t
redwood_newest_ring_fence(const uint32_t * fences, uint32_t count)
{
	uint32_t newest = 0;

	if (fences == NULL) {
		return 0;
	}
	for (uint32_t i = 0; i < count; i++) {
		uint32_t f = fences[i];
		if (f == 0) {
			continue;
		}
		if (newest == 0 || (int32_t) (f - newest) > 0) {
			newest = f;
		}
	}
	return newest;
}

/* Lock-free microsecond wait across multiple fences (strictly outside gGPULock). */
static bool
gpuWaitListLockFree(const uint32_t * fences, unsigned count, uint64_t timeout_us)
{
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

static bool gpuPublishing;
static inline uint32_t
gpuPublishedDraw(MiniIOSurface *surface)
{
	if (gGPULock && __atomic_load_n(&gpuPublishing, __ATOMIC_ACQUIRE)) {
		IOLockLock(gGPULock);
		uint32_t value = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
		IOLockUnlock(gGPULock);
		return value;
	}
	return __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
}

bool
MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds, uint32_t &observed)
{
	uint64_t began = mach_absolute_time();
	uint64_t timeout_us = MIN(milliseconds, (uint64_t)GPU_PATIENCE_MS) * 1000u;
	uint32_t fence = gpuPublishedDraw(surface);
	if (fence == 0 || gGPULock == NULL) {
		observed = fence;
		return true;
	}
	/* A concurrent submit can replace either ticket while we sleep. The display
	 * records only the generation we checked, with one deadline for all retries. */
	for (;;) {
		uint64_t ns;
		if (dada_gpu_rings()) {
			uint32_t raw[2], uniq[2];
			IOLockLock(gGPULock);
			bool ready = redwood_gpu_ready();
			fence = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
			raw[0] = surface->drawnOn[0];
			raw[1] = surface->drawnOn[1];
			IOLockUnlock(gGPULock);
			if (!ready) {
				observed = fence;
				return true;
			}
			uint32_t count = redwood_dedup_fences(raw, 2u, uniq);
			absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
			uint64_t used = ns / NSEC_PER_USEC;
			if (!gpuWaitListLockFree(uniq, count, used < timeout_us ? timeout_us - used : 0)) return false;
		} else if (!redwood_gpu_ready()) {
			observed = fence;
			return true;
		} else if (!redwood_gpu_done(fence)) {
			absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
			uint64_t used = ns / NSEC_PER_USEC;
			if (used >= timeout_us || !gpuWaitLockFree(fence, timeout_us - used)) return false;
		}
		uint32_t latest = gpuPublishedDraw(surface);
		if (latest == fence || latest == 0) {
			observed = latest;
			return true;
		}
		absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
		if (ns / NSEC_PER_USEC >= timeout_us) return false;
		fence = latest;
	}
}

