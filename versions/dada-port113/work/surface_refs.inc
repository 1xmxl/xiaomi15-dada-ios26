/*
 * Like nx789j W22, build potentially expensive task mappings outside the
 * global table lock. The caller owns one temporary hold (new or acquired
 * under lock). No pointer into fRefs may survive the unlocked interval.
 * Consume the hold on every exit. Called without gSurfaceLock.
 */
IOReturn
IOSurfaceRootUserClient::mapAndReturn(MiniIOSurface * s, bool fromPort, IOExternalMethodArguments * args)
{
	IOMemoryMap * map = s->memory->createMappingInTask(fTask, 0, kIOMapAnywhere);
	IOMemoryMap * pixels = NULL;
	bool ok = map != NULL;
	if (ok && s->splashMem != NULL) {
		pixels = s->splashMem->createMappingInTask(fTask, 0, kIOMapAnywhere | kIOMapWriteCombineCache);
		ok = pixels != NULL;
	} else if (ok && s->client != NULL && s->clientTask != fTask) {
		pixels = s->client->createMappingInTask(fTask, 0, kIOMapAnywhere);
		/* Never send the producer's address to a different task. */
		ok = pixels != NULL;
	}

	IOReturn ret = kIOReturnNoMemory;
	MiniIOSurface * dead[4];
	unsigned nDead = 0;
	lockSurfaceRefs();
	if (!fClosing) {
		struct minisurf_client_ref * ref = findRef(s->sid, false);
		if (ref != NULL) {
			ret = returnSurface(ref, fromPort, args);
		} else if (ok) {
			ref = attachRefLocked(s, map, pixels);
			if (ref != NULL) {
				map = pixels = NULL;
				ret = returnSurface(ref, false, args);
				if (ret != kIOReturnSuccess) {
					dropRefDeferred(ref, &map, &pixels, dead, &nDead, 4);
				}
			}
		}
	}
	surfaceUnholdDeferred(s, dead, &nDead, 4);
	IOLockUnlock(gSurfaceLock);
	OSSafeReleaseNULL(map);
	OSSafeReleaseNULL(pixels);
	for (unsigned i = 0; i < nDead; i++) {
		dead[i]->release();
	}
	return ret;
}

/* With lockSurfaceRefs held. Only install fully mapped references. */
struct minisurf_client_ref *
IOSurfaceRootUserClient::attachRefLocked(MiniIOSurface * surface, IOMemoryMap * map, IOMemoryMap * pixelMap)
{
	if (fRefCount == fRefCapacity) {
		if (fRefCapacity > UINT32_MAX / 2u) {
			return NULL;
		}
		uint32_t capacity = fRefCapacity ? fRefCapacity * 2u : 16u;
		struct minisurf_client_ref * refs = IONew(struct minisurf_client_ref, capacity);
		if (refs == NULL) {
			return NULL;
		}
		if (fRefs != NULL) {
			memcpy(refs, fRefs, fRefCount * sizeof(*refs));
			IODelete(fRefs, struct minisurf_client_ref, fRefCapacity);
		}
		fRefs = refs;
		fRefCapacity = capacity;
	}
	struct minisurf_client_ref * ref = &fRefs[fRefCount++];
	bzero(ref, sizeof(*ref));
	ref->surface = surface;
	if (fRefCount <= UINT16_MAX) fSurfaceHint[surface->sid & 127u] = (uint16_t)fRefCount;
	ref->map = map;
	ref->pixelMap = pixelMap;
	surfaceHold(surface);
	return ref;
}
