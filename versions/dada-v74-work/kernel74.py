from pathlib import Path
import os,runpy,difflib,subprocess,shlex,shutil,hashlib
w=Path(__file__).resolve().parent
base=w.parent/'dada-v73'
v=runpy.run_path(str(w.parent/'build-v71-kernel.py'))
cc=v['compile_unit']
cc.__globals__['WORK']=w
shutil.copy2(base/'redwood_gpu_zpool.inc',w)
files=(base/'link.filelist').read_text().splitlines()
def change(a,b,count=1):
    global s
    assert s.count(a)==count,(s.count(a),a)
    s=s.replace(a,b)
def build(obj,src):
    name=Path(src).name
    (w/(name+'.diff')).write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name,'b/'+name)))
    _,built=cc((obj,src,s,[]))
    i,=[i for i,p in enumerate(files) if Path(p).name==Path(obj).name]
    files[i]=built
orig=(base/'RedwoodGPU.cpp').read_text()
s=(w.parent/'dada-v73-usblog'/'RedwoodGPU.cpp').read_text()
change('} gGPUStat;', '''	uint32_t lookups, probes, hits;
} gGPUStat;
/* The lock-free fence waiter runs concurrently with the periodic stats reset. */
static uint32_t asyncWaits;
static uint64_t asyncWaiting;''')
for field in ['waits','waiting']:
    change('__atomic_fetch_add(&gGPUStat.'+field+',','__atomic_fetch_add(&async'+field.capitalize()+',')
change('absolutetime_to_nanoseconds(gGPUStat.waiting, &waiting);','''gGPUStat.waits += __atomic_exchange_n(&asyncWaits, 0u, __ATOMIC_RELAXED);
		gGPUStat.waiting += __atomic_exchange_n(&asyncWaiting, 0ULL, __ATOMIC_RELAXED);
		absolutetime_to_nanoseconds(gGPUStat.waiting, &waiting);''')
change('gpuWaitListLockFree(const uint32_t * fences, unsigned count, uint64_t timeout_us)\n{','''gpuWaitListLockFree(const uint32_t * fences, unsigned count, uint64_t timeout_us)
{
	if (count == 1) return gpuWaitLockFree(fences[0], timeout_us);''')
change('		bzero(&gGPUStat, sizeof(gGPUStat));',r'''		redwood_tl("v74 submit us=%llu lookups=%u probes=%u hits=%u timed=%u work_us=%llu take_us=%llu\n",
		    v73At / 1000, gGPUStat.lookups, gGPUStat.probes, gGPUStat.hits, timed, worked, taking / 1000);
		bzero(&gGPUStat, sizeof(gGPUStat));''')
change('	uint32_t                        fence;          /* the last submission that names it', '	uint16_t                        nextSurface;    /* per-client hash chain, 1-based handles */\n	uint32_t                        fence;          /* the last submission that names it')
change('	fBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);','	bzero(fSurfaceHeads, sizeof(fSurfaceHeads));\n	fBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);')
change('	if (busy && fLeftCount < GPU_LEFT) {','	if (b->surface != NULL) unindexSurface(b);\n	if (busy && fLeftCount < GPU_LEFT) {')
change('''	for (uint32_t i = 0; i < GPU_BUFFERS; i++) {
		if (fBuffers[i].memory != NULL && fBuffers[i].surface == s) {
			b = &fBuffers[i];
			request->handle = i + 1;
			break;
		}
	}''','	b = findSurface(s, &request->handle);',2)
change('b->surface = s;','indexSurface(b, s);',5)
anchor='	struct gpu_buffer * buffer(uint32_t handle);'
change(anchor,'''	/* gGPULock protects these chains. A live buffer holds its surface until unlink. */
	static_assert(GPU_BUFFERS <= 65535, "surface handle width");
	uint16_t fSurfaceHeads[256];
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
		*head = (uint16_t)(b - fBuffers + 1);
	}
	void unindexSurface(struct gpu_buffer * b) {
		uint16_t * link = &fSurfaceHeads[surfaceKey(b->surface)];
		while (*link) {
			struct gpu_buffer * at = &fBuffers[*link - 1];
			if (at == b) {
				*link = b->nextSurface;
				b->nextSurface = 0;
				return;
			}
			link = &at->nextSurface;
		}
	}
'''+anchor)
# All of these accesses run under gGPULock. Convert fixed intervals only once.
change('	uint64_t began, nanos, again;', '''	uint64_t began, nanos, again;
	static uint64_t pushInterval, reportInterval;''')
change('	nanoseconds_to_absolutetime(GPU_PUSH_AGAIN_MS * NSEC_PER_MSEC, &again);','''	if (!reportInterval) {
		nanoseconds_to_absolutetime(GPU_PUSH_AGAIN_MS * NSEC_PER_MSEC, &pushInterval);
		nanoseconds_to_absolutetime(5ULL * NSEC_PER_SEC, &reportInterval);
	}
	again = pushInterval;''')
change('''	absolutetime_to_nanoseconds(mach_absolute_time() - gGPUStat.since, &nanos);
	if (nanos >= 5 * NSEC_PER_SEC) {''','''	if (mach_absolute_time() - gGPUStat.since >= reportInterval) {
		absolutetime_to_nanoseconds(mach_absolute_time() - gGPUStat.since, &nanos);''')
# Keep optional asynchronous fence counters outside of the lock-protected bzero too.
fields='fenceZero, fenceZeroExpired, fenceTimed, fenceTimedExpired, cpuPrepExpired'
change('	uint32_t '+fields+';\n','')
change('static uint32_t asyncWaits;', 'static uint32_t asyncWaits, '+fields+';')
for field in sorted(fields.split(', '),key=len,reverse=True):
    change('__atomic_fetch_add(&gGPUStat.'+field+',','__atomic_fetch_add(&'+field+',')
    change('gGPUStat.'+field,'__atomic_exchange_n(&'+field+', 0u, __ATOMIC_RELAXED)')
# Query-only requests use the metadata and never map or retain the subdescriptor.
a=s.index('	if (s->splashMem != NULL) {',s.index('RedwoodGPUUserClient::surfaceBuffer('))
b=s.index('	request->size = mapped;',a)
c=s.index('	IOLockLock(gGPULock);',b)
allocation=s[a:b]
description=s[b:c].replace('\t\tmemory->release();\n','')
change(s[a:c],'''	if (size == 0 || size > GPU_BUFFER_MAX ||
	    (s->splashMem != NULL && (mapped > s->splashBytes || mapped > GPU_BUFFER_MAX)) ||
	    (s->splashMem == NULL && (s->memory == NULL || s->memory->getLength() < PAGE_SIZE + size))) {
		MiniIOSurfaceDrop(s);
		return kIOReturnNoMemory;
	}
'''+description+allocation.replace('		if (size == 0 || mapped > s->splashBytes || mapped > GPU_BUFFER_MAX) { MiniIOSurfaceDrop(s); return kIOReturnNoMemory; }\n','').replace('memory == NULL || size == 0 || size > GPU_BUFFER_MAX','memory == NULL'))
build('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp')
orig=s=(base/'hakios_cpu_idle.c').read_text()
change('''static uint32_t hakios_prime_mask_inited;
static uint64_t hakios_prime_mask_cached;''','''/* All-Prime topologies normalize to zero, so all ones is reserved for
 * the pre-topology state. One acquire load suffices on the scheduler path. */
static uint64_t hakios_prime_mask_cached = ~0ULL;''')
change('''uint64_t
hakios_prime_cpu_mask(void)
{
	if (os_atomic_load(&hakios_prime_mask_inited, acquire) != 0u) {
		return hakios_prime_mask_cached;
	}''','''static __attribute__((noinline, cold)) uint64_t
hakios_init_prime_mask(void)
{''')
change('''	hakios_prime_mask_cached = pmask;
	os_atomic_store(&hakios_prime_mask_inited, 1u, release);
	return pmask;
}''','''	os_atomic_store(&hakios_prime_mask_cached, pmask, release);
	return pmask;
}

uint64_t
hakios_prime_cpu_mask(void)
{
	const uint64_t mask = os_atomic_load(&hakios_prime_mask_cached, acquire);
	if (__builtin_expect(mask == ~0ULL, 0)) return hakios_init_prime_mask();
	return mask;
}''')
build('osfmk/DEVELOPMENT/hakios_cpu_idle.o','osfmk/arm64/hakios_cpu_idle.c')
orig=s=(base/'MiniIOMobileFramebuffer.cpp').read_text()
change('MiniIOSurface * fScanRetiringSurface;', '''MiniIOSurface * fScanRetiringSurface;
	MiniIOSurface * fScanDeferred;
	uint32_t        fScanDeferredCount;''')
change('void drainScanRetire(void);', 'bool drainScanRetire(void);')
change('a frame the GPU has not drawn by then is shown as it is','keep the last complete frame on a timeout')
change('shown as it is\\n",','keeping previous frame\\n",')
change('swapWord(swap, SWAP_SURFACE(layer)), SWAP_GPU_MS);','swapWord(swap, SWAP_SURFACE(layer)), SWAP_GPU_MS);\n\t\t\treturn;')
change('(void) hakios_dada_scanout_wait_latch(12000);', 'bool latched = hakios_dada_scanout_wait_latch(12000);',2)
change('''		if (old != NULL) {
			MiniIOSurfaceSetKernelUse(old, -1);''','''		/* Publish the deferred reference through fRetireDoneGen under fRetireLock. */
		if (!latched && old != NULL) {
			fScanDeferred = old;
		} else if (old != NULL) {
			MiniIOSurfaceSetKernelUse(old, -1);''')
change('''			MiniIOSurfaceSetKernelUse(prev, -1);
			MiniIOSurfaceDrop(prev);''','''			if (latched) {
				MiniIOSurfaceSetKernelUse(prev, -1);
				MiniIOSurfaceDrop(prev);
			} else {
				fScanDeferred = prev;
			}''')
a=s.index('void\nIOMobileFramebuffer::drainScanRetire(void)')
b=s.index('\n}',a)+2
change(s[a:b],r'''bool
IOMobileFramebuffer::drainScanRetire(void)
{
	/* The presenter owns fLock. Retire at most one outstanding generation. */
	if (fRetireStarted && fRetireLock != NULL) {
		IOLockLock(fRetireLock);
		if (fRetireDoneGen != fRetireGen) {
			uint64_t waitBegan = mach_absolute_time();
			while (fRetireDoneGen != fRetireGen) {
				IOLockSleep(fRetireLock, &fRetireDoneGen, THREAD_UNINT);
			}
			fScanZcPipeWait += mach_absolute_time() - waitBegan;
		}
		IOLockUnlock(fRetireLock);
	}
	if (fScanDeferred != NULL) {
		const bool done = hakios_dada_scanout_wait_latch(20000);
		if (++fScanDeferredCount <= 4 || fScanDeferredCount % 64 == 0)
			redwood_tl("v74 retire retries=%u done=%u sid=%u\n", fScanDeferredCount, (unsigned)done, fScanDeferred->sid);
		if (!done) return false;
		MiniIOSurfaceSetKernelUse(fScanDeferred, -1);
		MiniIOSurfaceDrop(fScanDeferred);
		fScanDeferred = NULL;
	}
	return true;
}''')
change('''		if (usePipe) {
			drainScanRetire();
		}
		uint64_t flipBegan''','''		if (!drainScanRetire()) return false;
		uint64_t flipBegan''')
change('''		if (!hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) return false;
		fScanCopying += mach_absolute_time() - flipBegan;
		MiniIOSurface * prev = NULL;
		if (fScanLiveSurface != s) {
			MiniIOSurface * held = MiniIOSurfaceCopy(s->sid);
			if (held != NULL) MiniIOSurfaceSetKernelUse(held, 1);
			prev = fScanLiveSurface; fScanLiveSurface = held;
		}''','''		MiniIOSurface * held = NULL;
		if (fScanLiveSurface != s) {
			held = MiniIOSurfaceCopy(s->sid);
			if (held != s) {
				if (held != NULL) MiniIOSurfaceDrop(held);
				return false;
			}
			MiniIOSurfaceSetKernelUse(held, 1);
		}
		if (!fGraphics) {
			PE_initialize_console(NULL, kPEGraphicsMode);
			fGraphics = true;
		}
		if (!hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) {
			if (held != NULL) {
				MiniIOSurfaceSetKernelUse(held, -1);
				MiniIOSurfaceDrop(held);
			}
			return false;
		}
		fScanCopying += mach_absolute_time() - flipBegan;
		MiniIOSurface * prev = NULL;
		if (held != NULL) {
			prev = fScanLiveSurface;
			fScanLiveSurface = held;
		}''')
change('	drainScanRetire();\n	if ((buffer =', '	if (!drainScanRetire()) return false;\n	if ((buffer =')
change('	if (!hakios_dada_scanout_show(s->info.bytesPerRow, s->info.width, s->info.height)) {\n		return false;\n	}', '''	if (!fGraphics) {
		PE_initialize_console(NULL, kPEGraphicsMode);
		fGraphics = true;
	}
	if (!hakios_dada_scanout_show(s->info.bytesPerRow, s->info.width, s->info.height)) {
		return false;
	}
	if (fScanLiveSurface != NULL) {
		fScanDeferred = fScanLiveSurface;
		fScanLiveSurface = NULL;
	}''')
change('''		drainScanRetire();
		if (!hakios_dada_scanout_panel()) {''','''		if (!drainScanRetire() || !hakios_dada_scanout_panel()) {''')
change('''	}
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		uint32_t sid = fRetained[layer].sid;''','''		if (fScanLiveSurface != NULL) {
			MiniIOSurfaceSetKernelUse(fScanLiveSurface, -1);
			MiniIOSurfaceDrop(fScanLiveSurface);
			fScanLiveSurface = NULL;
		}
	}
	for (unsigned layer = 0; layer < SWAP_LAYERS; layer++) {
		uint32_t sid = fRetained[layer].sid;''')
change('		hakios_dada_scanout_end(fb->fBase, fb->fRowBytes);','		if (fb->drainScanRetire()) hakios_dada_scanout_end(fb->fBase, fb->fRowBytes);')
build('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/MiniIOMobileFramebuffer.cpp')
orig=s=(w.parent/'xnu-v64/src/bsd/dev/hakios_dada_dpu.c').read_text()
change('bool sample_latch;','''bool sample_latch;
	/* Driver and IOSurface claims use the same atomic mask. Only the presenter
	 * or its ordered latch worker updates driver_slots. */
	uint32_t driver_slots, frame_before;
	bool moving[3], track_frame;
	uint64_t repeat, guards, guard_expired, busy_panel;''')
change('		IOSleep(20);\n		say("intf%u:', '		IOSleep(20);\n		sc.moving[n] = frame != dpu(i + INTF_FRAME_COUNT);\n		say("intf%u:')
change('/* A timeout never releases the previous scanout buffer for reuse. */',r'''/* Atomically exclude new surface imports while copying or scanning a driver-owned slot. */
static bool
reserve_driver_slot(unsigned slot)
{
	uint32_t bit = 1u << slot;
	if (sc.driver_slots & bit) return true;
	if (__atomic_fetch_or(&sc.zc_claimed, bit, __ATOMIC_ACQ_REL) & bit) return false;
	sc.driver_slots |= bit;
	return true;
}

/* A timeout never releases the previous scanout buffer for reuse. */''')
change('	sc.pending = false;',r'''	if (sc.track_frame && dpu(INTF(sc.intf) + INTF_FRAME_COUNT) == sc.frame_before) {
		/* On an early CTL acknowledgement, give a running DSI counter time
		 * to cross the refresh edge. Some command-mode panels stop the counter
		 * at idle. In that case retain the existing CTL contract and log it. */
		sc.guards++;
		for (uint32_t n = 0; n < 3; n++) {
			IOSleep(1);
			if (dpu(INTF(sc.intf) + INTF_FRAME_COUNT) != sc.frame_before) break;
		}
		if (dpu(INTF(sc.intf) + INTF_FRAME_COUNT) == sc.frame_before) {
			sc.guard_expired++;
			if (sc.guard_expired <= 4 || sc.guard_expired % 64 == 0)
				say("v74 sameframe count=%llu before=%u slot=%d\n", sc.guard_expired, sc.frame_before, sc.shown);
		}
	}
	sc.track_frame = false;
	sc.pending = false;
	if (sc.driver_slots) {
		const uint32_t keep = 1u << (sc.on_panel ? 2u : (uint32_t)sc.shown);
		const uint32_t retire = sc.driver_slots & ~keep;
		sc.driver_slots &= keep;
		if (retire) __atomic_fetch_and(&sc.zc_claimed, ~retire, __ATOMIC_RELEASE);
	}''')
change('	sc.ready = true;', '''	/* Keep the boot framebuffer reserved through the first flip, too. */
	if (sc.zc_slots == 3 && !reserve_driver_slot(2)) return -1;
	sc.ready = true;''')
change('''	if ((__atomic_load_n(&sc.zc_claimed, __ATOMIC_ACQUIRE) & (1u << (uint32_t)next)) != 0u) return NULL;
	if (!await_scanout_flush(40000)) return NULL;''','''	if (!await_scanout_flush(40000) || !reserve_driver_slot((unsigned)next)) return NULL;''')
change('''	if (!await_scanout_flush(20000)) return false;
	__builtin_arm_dsb(0xf);''','''	if (!await_scanout_flush(20000)) return false;
	if (slot == sc.shown && !sc.on_panel) sc.repeat++;
	__builtin_arm_dsb(0xf);''')
change('	kick();\n	sc.stride = stride; sc.w = w; sc.h = h;', '''	sc.track_frame = sc.intf != 0 && sc.moving[sc.intf];
	if (sc.track_frame) sc.frame_before = dpu(INTF(sc.intf) + INTF_FRAME_COUNT);
	kick();
	sc.stride = stride; sc.w = w; sc.h = h;''')
change('	sc.shows++; sc.zc_shows++; sc.pending = true;',r'''	sc.shows++; sc.zc_shows++; sc.pending = true;
	if (sc.zc_shows % 600 == 1) {
		uint64_t now;
		absolutetime_to_nanoseconds(mach_absolute_time(), &now);
		say("v74 scan us=%llu flips=%llu repeat=%llu guards=%llu expired=%llu timeout=%llu panel_busy=%llu tracking=%u\n",
		    now / 1000, sc.zc_shows, sc.repeat, sc.guards, sc.guard_expired, sc.waits_long, sc.busy_panel, (unsigned)sc.track_frame);
	}''')
change('	sc.on_panel = false;', '	__atomic_store_n(&sc.on_panel, false, __ATOMIC_RELEASE);')
change('	sc.on_panel = true;', '	__atomic_store_n(&sc.on_panel, true, __ATOMIC_RELEASE);',2)
change('''bool
hakios_dada_scanout_panel(void)
{''','''static bool
return_to_panel(bool ending)
{''')
change('	if (!sc.on_panel) {\n		pipes_to_panel();',r'''	/* Slot 2 aliases the boot framebuffer. Normal fallback may never write
	 * through a live IOSurface. The loader handoff runs after rendering stops. */
	if (!ending && sc.zc_slots == 3 && !reserve_driver_slot(2)) {
		if (++sc.busy_panel <= 4 || sc.busy_panel % 64 == 0)
			say("v74 panel busy=%llu slot=%d\n", sc.busy_panel, sc.shown);
		return false;
	}
	if (!sc.on_panel) {
		pipes_to_panel();''')
change('	return await_scanout_flush(40000);\n}', '''	return await_scanout_flush(40000);
}

bool
hakios_dada_scanout_panel(void)
{
	return return_to_panel(false);
}''')
change('	if (hakios_dada_scanout_panel()) {','	if (return_to_panel(true)) {')
build('bsd/DEVELOPMENT/hakios_dada_dpu.o','bsd/dev/hakios_dada_dpu.c')
obj=v['XNU_OBJ']
libs=v['LIBS']
ls=w/'link.filelist'
ls.write_text('\n'.join(files)+'\n')
out=w/'dada-v74-kernel'
for p in files:
    if Path(p).parent==w:
        dump=subprocess.check_output(['llvm-objdump','-d',p],text=True)
        for bad in ('fadd','fsub','fmul','fdiv','scvtf','ucvtf'):
            assert '\t'+bad+'\t' not in dump
        print('checked',p)
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
k=out.read_bytes()
for key in (b'v73 gemfail us=',b'v74 submit us=',b'v74 scan us=',b'v74 retire retries='):
    assert key in k,key
print(out,len(k),hashlib.sha256(k).hexdigest())
