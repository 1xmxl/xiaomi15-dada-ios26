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

