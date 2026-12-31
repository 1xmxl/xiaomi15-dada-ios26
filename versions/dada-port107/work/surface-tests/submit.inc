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
			} else if (s->client != NULL && s->snapshot == NULL && b->memory != s->client) {
				if (seed == b->seed && b->pushed != 0) {
					continue;
				}
				if (seed != b->seed) {
					memcpy(b->kernel, s->kpixels, (size_t)s->info.allocSize);
					b->seed = seed;
				}
				b->pushed = began;
			} else if (seed == b->seed && !b->seen && began - b->pushed < again) {
				continue;
			} else {
				b->seed = seed;
				b->pushed = began;
			}
		}
