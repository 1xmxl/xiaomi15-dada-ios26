void
RedwoodGPUUserClient::freeBuffer(struct gpu_buffer * b, struct gpu_zpool_batch * batch)
{
	unlinkSurface(b); /* Before any wait that can recycle this handle. */
	bool busy = redwood_gpu_ready() && b->fence != 0 && !redwood_gpu_done(b->fence);

	/* V103u (dada-v78): reclaim finished fLeft slots before blocking; detach before gpuWait drops gGPULock. */
	if (busy && fLeftCount == GPU_LEFT) {
		reap(batch);
	}
	struct gpu_buffer detached;
	if (busy && fLeftCount == GPU_LEFT) {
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
		left->kernel = b->kernel;
		left->address = b->address;
		left->size = b->size;
		left->fence = b->fence;
		left->flags = b->flags;
	} else {
		if (busy) {
			static uint32_t said;

			/* GPU may still write: keep map, backing memory, and surface ref pinned on terminal timeout. */
			if (said++ < 8) {
				IOLog("RedwoodGPU: the GPU is not done with what it was given: a buffer of %llu bytes stays its own\n", b->size);
			}
		} else if (b->surface == NULL && redwood_gpu_ready() && keep(b->memory, b->kernel, b->address, b->size, b->flags, batch)) {
			b->memory = NULL;               /* (now the kept one's) */
		} else if (redwood_gpu_ready()) {
			redwood_gpu_unmap(b->address, b->size);
			redwood_gpu_address_free(b->address, b->size);
		}
		if (!busy) {
			if (b->memory && !b->surface && !b->map && redwood_gpu_ready() &&
			    gpuZeroPoolStage(batch, b->memory, b->size, b->flags)) b->memory = NULL;
			gpuFinishLater(batch, b->map, b->memory, b->surface);
			b->map = NULL;
		}
	}
	if (b == &detached) {
		return;
	}
	b->memory = NULL;
	b->surface = NULL;
	b->map = NULL;
	fBufferCount--;
	fBufferBytes -= b->size;
}

/* The buffers that were given back early and that the GPU is done with now: freed. With the lock held. */
void
RedwoodGPUUserClient::reap(struct gpu_zpool_batch * batch)
{
	uint32_t pending = 0;
	for (uint32_t i = 0; i < fLeftCount;) {
		struct gpu_left * left = &fLeft[i];

		if ((pending != 0 && pending == left->fence) ||
		    (redwood_gpu_ready() && !redwood_gpu_done(left->fence))) {
			pending = left->fence;
			i++;
			continue;
		}
		if (left->surface == NULL && redwood_gpu_ready() &&
		    keep(left->memory, left->kernel, left->address, left->size, left->flags, batch)) {
			left->memory = NULL;
		} else if (redwood_gpu_ready()) {
			redwood_gpu_unmap(left->address, left->size);
			redwood_gpu_address_free(left->address, left->size);
		}
		if (left->memory && !left->surface && !left->map && redwood_gpu_ready() &&
		    gpuZeroPoolStage(batch, left->memory, left->size, left->flags)) left->memory = NULL;
		gpuFinishLater(batch, left->map, left->memory, left->surface);
		*left = fLeft[--fLeftCount];
	}
}

struct gpu_buffer *
RedwoodGPUUserClient::newBuffer(IOMemoryDescriptor * memory, uint64_t from, uint64_t size, uint32_t flags, uint32_t * handle,
    uint64_t shift, uint64_t length, MiniIOSurface *surface)
{
	struct gpu_buffer * b = NULL;
	bool mapped = true;
	uint64_t address = redwood_gpu_address(size);

	if (address == 0) {
		address = reclaimSpace(size);
		if (surface != NULL && (b = findSurface(surface, handle)) != NULL) {
			if (address != 0 && redwood_gpu_ready()) {
				redwood_gpu_address_free(address, size);
			}
			return b;
		}
	}
	if (address == 0) {
		redwood_tl("RedwoodGPU: no addresses left for a buffer of %llu bytes\n", size);
		return NULL;
	}
	if (fClosed || fBuffers == NULL || !redwood_gpu_ready()) {
		if (redwood_gpu_ready()) {
			redwood_gpu_address_free(address, size);
		}
		return NULL;
	}
	for (uint32_t n = 0; n < GPU_BUFFERS; n++) {
		uint32_t i = (fNextBuffer + n) % GPU_BUFFERS;

		if (fBuffers[i].memory == NULL) {
			b = &fBuffers[i];
			*handle = i + 1;
			fNextBuffer = i + 1;
			break;
		}
	}
	if (b == NULL) {
		redwood_gpu_address_free(address, size);
		redwood_tl("RedwoodGPU: no handles left for a buffer of %llu bytes\n", size);
		return NULL;
	}
	b->address = address;
	{
		bool fastRange = hakios_dada_gpu_ready();
		bool ro = (flags & MSM_BO_GPU_READONLY) != 0;
		bool coherent = fastRange && redwood_bo_is_coherent_w54(flags, dada_gpu_iocoher_ready());
		uint64_t fastLimit = (shift == 0) ? ((length != 0 && length < size) ? (length & ~4095ull) : size) : 0;

		for (uint64_t offset = 0; offset < size && mapped; ) {
			IOByteCount got = 0;
			addr64_t phys;

			if (fastRange && offset < fastLimit) {
				phys = memory->getPhysicalSegment(from + offset, &got, kIOMemoryMapperNone);
				if (phys != 0 && (phys & 4095ull) == 0 && got >= 4096) {
					uint64_t span = (uint64_t) (got & ~(IOByteCount) 4095);
					if (offset + span > fastLimit) {
						span = fastLimit - offset;
					}
					mapped = dada_gpu_map_range_ex(b->address + offset, phys, span, ro, coherent);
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

			mapped = phys != 0 && (coherent ? dada_gpu_map_ex(b->address + offset, phys, ro, true) :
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
	fBufferCount++;
	fBufferBytes += size;
	return b;
}

/* All index access is under gGPULock. Handles are 1-based, with zero as the
 * end marker. These links have no ownership of the surface or descriptor. */
struct gpu_buffer *
RedwoodGPUUserClient::findSurface(MiniIOSurface *s, uint32_t *handle)
{
	if (fClosed || fBuffers == NULL) {
		return NULL;
	}
	for (uint16_t h = fSurfaceHeads[s->sid % GPU_SURFACE_BUCKETS]; h != 0; ) {
		struct gpu_buffer *b = &fBuffers[h - 1];
		if (b->surface == s && b->memory != NULL) {
			*handle = h;
			return b;
		}
		h = b->surfaceNext;
	}
	return NULL;
}

void
RedwoodGPUUserClient::unlinkSurface(struct gpu_buffer *b)
{
	if (b->surface == NULL) {
		return;
	}
	uint16_t *link = &fSurfaceHeads[b->surface->sid % GPU_SURFACE_BUCKETS];
	while (*link != 0) {
		struct gpu_buffer *item = &fBuffers[*link - 1];
		if (item == b) {
			*link = b->surfaceNext;
			b->surfaceNext = 0;
			return;
		}
		link = &item->surfaceNext;
	}
}

/* Describe, import, or reuse one surface. A mapping owns one reference to
 * the surface and one to the descriptor, independent of the handle index. */
IOReturn
RedwoodGPUUserClient::surfaceBuffer(struct redwood_surface *request)
{
	MiniIOSurface *s = MiniIOSurfaceCopy(request->surface);
	if (s == NULL) {
		return kIOReturnNotFound;
	}
	const uint64_t began = mach_absolute_time();
	const bool client = s->client != NULL;
	const bool snapshot = client && gGPUClientSnapshot && s->kpixels != NULL;
	const bool direct = client && !snapshot;
	const bool splash = !client && s->splashMem != NULL;
	const uint64_t length = s->info.allocSize;
	const uint64_t shift = direct ? (s->clientAddress & 4095) : 0;
	const uint64_t size = client ? length : round_page_64(length);
	/* The last page repeats for non-snapshot imports. The spare rows cover
	 * freedreno's four-row alignment. A client address can start mid-page. */
	const uint64_t mapped = direct ? round_page_64(shift + length) + PAGE_SIZE :
	    round_page_64(size + 4 * (uint64_t)s->info.bytesPerRow) + PAGE_SIZE;
	if (size == 0 || size > GPU_SURFACE_MAX ||
	    (splash && mapped > s->splashBytes) ||
	    ((splash || direct) && mapped > GPU_SURFACE_MAX) ||
	    (!client && !splash && (s->memory == NULL || s->memory->getLength() < PAGE_SIZE + size))) {
		MiniIOSurfaceDrop(s);
		return kIOReturnNoMemory;
	}
	request->size = mapped;
	request->offset = (uint32_t)(s->info.offset + shift);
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
	struct gpu_buffer *b = findSurface(s, &request->handle);
	if (b != NULL || fClosed || fBuffers == NULL) {
		const bool found = b != NULL;
		gGPUStat.taking += mach_absolute_time() - began;
		IOLockUnlock(gGPULock);
		MiniIOSurfaceDrop(s);
		return found ? kIOReturnSuccess : kIOReturnNoMemory;
	}

	IOMemoryDescriptor *memory = NULL;
	uint8_t *pixels = NULL;
	uint32_t seed = 0;
	if (snapshot && s->snapshot != NULL) {
		memory = s->snapshot;
		memory->retain();
		pixels = (uint8_t *)s->snapshot->getBytesNoCopy();
		seed = s->shared()->seed;
		if (seed != s->snapshotSeed) {
			memcpy(pixels, s->kpixels, (size_t)length);
			s->snapshotSeed = seed;
		}
		request->size = memory->getLength();
	} else if (direct) {
		memory = s->client;
		memory->retain();
		pixels = s->kpixels;
	} else {
		/* Descriptor creation can sleep. Recheck the index after taking
		 * the lock again, even if allocation failed. */
		IOLockUnlock(gGPULock);
		if (snapshot) {
			IOBufferMemoryDescriptor *copy = IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task,
			    kIODirectionInOut | kIOMemoryKernelUserShared | (gGPUCached ? 0 : kIOMapWriteCombineCache),
			    (vm_size_t)mapped, PAGE_SIZE);
			if (copy != NULL) {
				pixels = (uint8_t *)copy->getBytesNoCopy();
				seed = s->shared()->seed;
				memcpy(pixels, s->kpixels, (size_t)length);
				memory = copy;
				request->size = copy->getLength();
			}
		} else if (splash) {
			memory = IOMemoryDescriptor::withPhysicalAddress((IOPhysicalAddress)s->splashPa,
			    mapped, kIODirectionInOut);
		} else {
			memory = IOSubMemoryDescriptor::withSubRange(s->memory, PAGE_SIZE, size, kIODirectionInOut);
			pixels = s->kbase + PAGE_SIZE;
		}
		IOLockLock(gGPULock);
		b = findSurface(s, &request->handle);
	}
	if (!fClosed && fBuffers != NULL && b == NULL && memory != NULL && redwood_gpu_ready()) {
		const bool ordinary = !client && !splash;
		b = newBuffer(ordinary ? s->memory : memory, ordinary ? PAGE_SIZE : 0,
		    request->size, 0, &request->handle, shift, snapshot ? 0 : (splash ? mapped : size), s);
	}
	/* newBuffer may have dropped the lock to reclaim GPU addresses. In
	 * that case it can return a competing import, already fully set up. */
	const bool created = b != NULL && b->memory == NULL;
	const bool success = b != NULL;
	if (created) {
		b->memory = memory;
		b->kernel = pixels;
		b->flushSize = (direct || (!client && !splash)) ? size : 0;
		b->seed = seed;
		b->surface = s;
		uint16_t &head = fSurfaceHeads[s->sid % GPU_SURFACE_BUCKETS];
		b->surfaceNext = head;
		head = (uint16_t)request->handle;
		gGPUStat.surfaces++;
	}
	gGPUStat.taking += mach_absolute_time() - began;
	IOLockUnlock(gGPULock);
	if (!created) {
		OSSafeReleaseNULL(memory);
		MiniIOSurfaceDrop(s);
	}
	return success ? kIOReturnSuccess : kIOReturnNoMemory;
}


