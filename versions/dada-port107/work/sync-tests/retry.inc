	__atomic_store_n(&gpuPublishing, true, __ATOMIC_SEQ_CST);
	dada_gpu_next_ring(fYields ? 1 : 0);
	request->fence = redwood_gpu_submit(addresses, words, count);
	/*
	 * The ring is full and the core is not reading it: it has stopped. With gpu_recover=1 it is
	 * reset and given this submission again -- after a reset the ring is empty, so there is
	 * room for it. (A wait of a second or more notices a stopped core first, as a rule; this is
	 * for a program that submits without waiting.)
	 */
	if (request->fence == 0 && !__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE)) {
		redwood_gpu_report("the ring is full");
		bool still_dead = !redwood_gpu_recover();
		__atomic_store_n(&gGPUReported, still_dead, __ATOMIC_RELEASE);
		if (!still_dead) {
			dada_gpu_next_ring(fYields ? 1 : 0);
			request->fence = redwood_gpu_submit(addresses, words, count);
		}
	}
	if (request->fence != 0) fLastFence = request->fence;
	for (uint32_t i = 0; request->fence != 0 && i < request->nr_bos; i++) {
		struct gpu_buffer * b = buffer(bos[i].handle);

		if (b != NULL) {
			b->fence = request->fence;
			if (b->surface != NULL) {
				/*
				 * (with two rings, also as the last of its ring: a surface named on both is drawn when both are done.
				 * Nothing here orders the GPU's own work across the rings: backboardd reading a surface that a program
				 * on ring 1 is still drawing reads it as it is then -- with one ring, the order of submission did that)
				 */
				if (dada_gpu_rings()) {
					b->surface->drawnOn[request->fence & 1] = request->fence;
				}
				__atomic_store_n(&b->surface->drawn, request->fence, __ATOMIC_RELEASE);
			}
		}
	}
	__atomic_store_n(&gpuPublishing, false, __ATOMIC_RELEASE);
