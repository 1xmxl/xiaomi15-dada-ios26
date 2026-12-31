static bool
surfaceDetachLast(MiniIOSurface * s)
{
	if (--s->holders != 0) return false;
	gSurfaceTable[s->sid] = NULL;
	gSurfaceCount--;
	gSurfaceBytes -= s->info.allocSize;
	return true;
}

static void
surfaceUnholdDeferred(MiniIOSurface * s, MiniIOSurface ** deadList, unsigned * deadCount, unsigned deadCap)
{
	while (s != NULL && surfaceDetachLast(s)) {
		MiniIOSurface * parent = s->useParent;
		if (*deadCount < deadCap) {
			deadList[(*deadCount)++] = s;
		} else {
			s->release();
		}
		s = parent;
	}
}

static void
changeSurfaceUse(MiniIOSurface * surface, uint32_t category, int delta)
{
	for (MiniIOSurface * s = surface; s != NULL && !s->info.prohibitUseCount; s = s->useParent) {
		if (delta < 0 && s->useCount[category] < (uint32_t) (-delta)) {
			s->useCount[category] = 0;
		} else {
			s->useCount[category] += (uint32_t) delta;
		}
		uint64_t uses = ((uint64_t) s->useCount[1] << 32) | s->useCount[0];
		if (s->kbase != NULL) {
			__atomic_store_n(&s->shared()->useCount, uses, __ATOMIC_RELEASE);
		}
		if (delta < 0 && uses == 0 && gNotifiers != NULL) {
			surfaceHold(s);
			s->nextZero = NULL;
			if (gZeroTail != NULL) {
				gZeroTail->nextZero = s;
			} else {
				gZeroHead = s;
			}
			gZeroTail = s;
		}
	}
}

/* Called with gSurfaceLock held. No recipient or message arrays are allocated. */
void
IOSurfaceRootUserClient::deliverZeroUses(void)
{
	if (gZeroHead == NULL) {
		return;
	}
	gSendingZeroUses = true;
	IOLockUnlock(gSurfaceLock);
	for (MiniIOSurface * s = gZeroHead; s != NULL; s = s->nextZero) {
		io_user_reference_t payload[2] = { 0, s->sid };
		for (minisurf_notifier * n = gNotifiers; n != NULL; n = n->next) {
			if (n->owner->findRef(s->sid, false) != NULL) {
				sendAsyncResult64WithOptions(n->async, kIOReturnSuccess, payload, 2,
				    kIOUserNotifyOptionCanDrop);
			}
		}
	}
	MiniIOSurface * dead = NULL;
	MiniIOSurface ** tail = &dead;
	IOLockLock(gSurfaceLock);
	while (gZeroHead != NULL) {
		MiniIOSurface * s = gZeroHead;
		gZeroHead = s->nextZero;
		s->nextZero = NULL;
		/* Pending notifications own a hold. Only unlinked objects can
		 * reuse nextZero here. Keep child-before-parent release order. */
		while (s != NULL && surfaceDetachLast(s)) {
			*tail = s;
			tail = &s->nextZero;
			s = s->useParent;
		}
	}
	gZeroTail = NULL;
	gSendingZeroUses = false;
	IOLockWakeup(gSurfaceLock, &gSendingZeroUses, false);
	if (dead != NULL) {
		*tail = NULL;
		IOLockUnlock(gSurfaceLock);
		while (dead != NULL) {
			MiniIOSurface * s = dead;
			dead = s->nextZero;
			s->nextZero = NULL;
			s->release();
		}
		lockSurfaceRefs();
	}
}

void
IOSurfaceRootUserClient::closeSurfaceRefs(void)
{
	minisurf_notifier * removed = NULL;
	lockSurfaceRefs();
	fClosing = true;
	minisurf_notifier ** slot = &gNotifiers;
	while (*slot != NULL) {
		minisurf_notifier * n = *slot;
		if (n->owner == this) {
			*slot = n->next;
			n->next = removed;
			removed = n;
		} else {
			slot = &n->next;
		}
	}
	/* Once closing, no caller can attach a new reference. */
	for (;;) {
		IOMemoryMap * maps[16], * pixels[16];
		MiniIOSurface * dead[32];
		unsigned nDead = 0, n = 0;
		while (fRefCount != 0 && n < 16) {
			dropRefDeferred(&fRefs[fRefCount - 1], &maps[n], &pixels[n], dead, &nDead, 32);
			n++;
		}
		bool more = fRefCount != 0;
		deliverZeroUses();
		IOLockUnlock(gSurfaceLock);
		for (unsigned i = 0; i < n; i++) {
			OSSafeReleaseNULL(maps[i]);
			OSSafeReleaseNULL(pixels[i]);
		}
		for (unsigned i = 0; i < nDead; i++) {
			dead[i]->release();
		}
		if (!more) break;
		lockSurfaceRefs();
	}
	while (removed != NULL) {
		minisurf_notifier * n = removed;
		removed = n->next;
		releaseAsyncReference64(n->async);
		IODelete(n, minisurf_notifier, 1);
	}
}

struct minisurf_client_ref *
IOSurfaceRootUserClient::findRef(uint32_t sid, bool detached)
{
	/* Entries can be moved or detached. Never trust a cached slot alone. */
	if (!detached) {
		uint32_t i = (uint32_t)fSurfaceHint[sid & 127u] - 1u;
		if (i < fRefCount && !fRefs[i].detached && fRefs[i].surface->sid == sid) {
			return &fRefs[i];
		}
	}
	for (uint32_t i = 0; i < fRefCount; i++) {
		if (fRefs[i].surface->sid == sid && fRefs[i].detached == detached) {
			return &fRefs[i];
		}
	}
	return NULL;
}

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

void
IOSurfaceRootUserClient::dropRefDeferred(struct minisurf_client_ref * ref, IOMemoryMap ** mapOut, IOMemoryMap ** pixelMapOut,
    MiniIOSurface ** deadList, unsigned * deadCount, unsigned deadCap)
{
	MiniIOSurface * s = ref->surface;

	for (unsigned c = 0; c < 2; c++) {
		if (ref->use[c] != 0) {
			changeSurfaceUse(s, c, -1);
		}
	}
	if (mapOut != NULL) {
		*mapOut = ref->map;
		ref->map = NULL;
	} else {
		OSSafeReleaseNULL(ref->map);
	}
	if (pixelMapOut != NULL) {
		*pixelMapOut = ref->pixelMap;
		ref->pixelMap = NULL;
	} else {
		OSSafeReleaseNULL(ref->pixelMap);
	}
	*ref = fRefs[--fRefCount];
	if (ref < fRefs + fRefCount && !ref->detached) {
		uint32_t slot = (uint32_t)(ref - fRefs) + 1;
		if (slot <= UINT16_MAX) fSurfaceHint[ref->surface->sid & 127u] = (uint16_t)slot;
	}
	surfaceUnholdDeferred(s, deadList, deadCount, deadCap);
}



IOReturn
IOSurfaceRootUserClient::methodLookup(IOExternalMethodArguments * args)
{
	IOReturn ret = kIOReturnNotFound;
	uint32_t sid;
	struct minisurf_client_ref * ref;

	if (args->scalarInputCount < 1) {
		return kIOReturnBadArgument;
	}
	sid = (uint32_t) args->scalarInput[0];
	lockSurfaceRefs();
	ref = findRef(sid, false);
	if (ref == NULL && sid != 0 && sid < MINISURF_TABLE_SIZE && gSurfaceTable[sid] != NULL) {
		MiniIOSurface * s = gSurfaceTable[sid];
		surfaceHold(s);
		IOLockUnlock(gSurfaceLock);
		return mapAndReturn(s, false, args);
	}
	if (ref != NULL) {
		ret = returnSurface(ref, false, args);
	}
	IOLockUnlock(gSurfaceLock);
	return ret;
}

