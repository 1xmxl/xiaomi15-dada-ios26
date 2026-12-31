void
RedwoodGPUUserClient::dropKeptDeferred(struct gpu_kept * k, struct gpu_zpool_batch * batch)
{
	if (k->memory == NULL) {
		return;
	}
	if (redwood_gpu_ready()) {
		if (batch && batch->nfinished < GPU_ZPOOL_BATCH_MAX && hakios_dada_gpu_ready()) {
			dada_gpu_unmap_deferred(k->address, k->size);
		} else {
			redwood_gpu_unmap(k->address, k->size);
		}
		redwood_gpu_address_free(k->address, k->size);
	}
	if (!redwood_gpu_ready() || !gpuZeroPoolStage(batch, k->memory, k->size, k->flags)) {
		gpuFinishLater(batch, NULL, k->memory, NULL);
	}
	k->memory = NULL;
	fKeptBytes -= k->size;
}

void
RedwoodGPUUserClient::trimIdle(void)
{
	if (!gGPULock || !IOLockTryLock(gGPULock)) return;
	if (!redwood_gpu_ready()) {
		IOLockUnlock(gGPULock);
		return;
	}
	IOMemoryDescriptor *drop[64];
	unsigned n = 0;
	const bool streaming = hakios_dada_camera_streaming();
	const uint64_t now = mach_absolute_time();
	uint64_t age;
	nanoseconds_to_absolutetime((uint64_t) GPU_KEPT_SECONDS * NSEC_PER_SEC, &age);
	const bool deferred = hakios_dada_gpu_ready();
	for (unsigned i = 0; i < GPU_CLIENTS && n < 64; ++i) {
		RedwoodGPUUserClient *c = gGPUClients[i];
		if (!c || c->fClosed || !c->fKeptBytes) continue;
		for (unsigned j = 0; j < GPU_KEPT && n < 64; ++j) {
			gpu_kept &k = c->fKept[j];
			if (!k.memory) continue;
			if (!(c->fCamera && !streaming) && (now <= k.since || now - k.since <= age)) continue;
			if (deferred) dada_gpu_unmap_deferred(k.address, k.size);
			else redwood_gpu_unmap(k.address, k.size);
			redwood_gpu_address_free(k.address, k.size);
			drop[n++] = k.memory;
			c->fKeptBytes -= k.size;
			k.memory = NULL;
		}
	}
	if (deferred && n) dada_gpu_tlb_flush();
	IOLockUnlock(gGPULock);
	for (unsigned i = 0; i < n; ++i) drop[i]->release();
}

