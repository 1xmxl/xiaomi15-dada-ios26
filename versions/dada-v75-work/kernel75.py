from pathlib import Path
import difflib,shutil,subprocess,shlex,hashlib,runpy
w=Path(__file__).resolve().parent
base=w.parent/'dada-v74'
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
s=orig=(base/'RedwoodGPU.cpp').read_text()
change('static uint32_t v73TimedOut, v73PrepBusy;',r'''static uint32_t v73TimedOut, v73PrepBusy;
/* A retry of a wait which already exhausted its budget should park on the
 * hardware interrupt immediately. This hint may race: no hint completes a fence. */
static uint32_t retryFence[2], retryParks;
static uint32_t ringRescans, ringSlow, ringTimeout, ringInvalid;
static uint64_t ringPeak;
static TUNABLE(uint32_t, gGPURetryPark, "gpu_retry_park", 1);''')
change('gpuWaitLockFree(uint32_t fence, uint64_t timeout_us)','gpuWaitLockFree(uint32_t fence, uint64_t timeout_us, bool retry = false)')
change('uint32_t spin_us = MIN(gGPUWaitSpinUs, irq_wait ? 60u : 500u);',r'''uint32_t spin_us = MIN(gGPUWaitSpinUs, irq_wait ? 60u : 500u);
	if (retry && irq_wait && spin_us != 0 && gGPURetryPark) {
		spin_us = 0;
		__atomic_fetch_add(&retryParks, 1u, __ATOMIC_RELAXED);
	}''')
change('if (!gpuWaitLockFree(r.waitFence.fence, patience_us)) {',r'''const uint32_t ticket = r.waitFence.fence;
			const bool retry = patience_us != 0 && ticket != 0 &&
			    __atomic_load_n(&retryFence[ticket & 1u], __ATOMIC_RELAXED) == ticket;
			if (!gpuWaitLockFree(ticket, patience_us, retry)) {
				if (patience_us && !retry)
					__atomic_store_n(&retryFence[ticket & 1u], ticket, __ATOMIC_RELAXED);''')
# In the shipping driver a wait-any iteration probes with zero timeout,
# then retries one pending fence for up to 500 us. These two paths have
# different semantics. The statistics on a failed probe need no GPU lock.
change('static uint32_t told;\n\tuint64_t now;\n\n\tgGPUStat.over++;\n\tif (told < 4) {\n\t\ttold++;',r'''static uint32_t told;
	uint64_t now;

	__atomic_fetch_add(&asyncOver, 1u, __ATOMIC_RELAXED);
	if (__atomic_load_n(&told, __ATOMIC_RELAXED) < 4 &&
	    __atomic_fetch_add(&told, 1u, __ATOMIC_RELAXED) < 4) {''')
change('static uint32_t asyncWaits,','static uint32_t asyncOver, shortExpired, retryExpired;\nstatic uint32_t asyncWaits,')
for call in ('waitOver(&r.waitFence.timeout, r.waitFence.fence, gGPUFenceUptime);','waitOver(&r.cpuPrep.timeout, fences[0]);'):
 change('IOLockLock(gGPULock);\n\t\t\t\t\t'+call+'\n\t\t\t\t\tIOLockUnlock(gGPULock);',call)
change('if (patience_us) __atomic_fetch_add(&v73TimedOut, 1u, __ATOMIC_RELAXED);',r'''if (patience_us) {
					__atomic_fetch_add(&v73TimedOut, 1u, __ATOMIC_RELAXED);
					if (patience_us <= 500) __atomic_fetch_add(&shortExpired, 1u, __ATOMIC_RELAXED);
					if (retry) __atomic_fetch_add(&retryExpired, 1u, __ATOMIC_RELAXED);
				}''')
change('gGPUStat.waits += __atomic_exchange_n(&asyncWaits',r'''gGPUStat.over = __atomic_exchange_n(&asyncOver, 0u, __ATOMIC_RELAXED);
		gGPUStat.waits += __atomic_exchange_n(&asyncWaits''')
# A submission on either ring can arrive while the other fence is awaited.
# Publish the per-ring update first. A reader observes a changed ticket and
# retries with the remaining budget only, including in single-ring mode.
change('				b->surface->drawn = request->fence;\n','')
change('					b->surface->drawnOn[request->fence & 1] = request->fence;\n				}',r'''					b->surface->drawnOn[request->fence & 1] = request->fence;
				}
				__atomic_store_n(&b->surface->drawn, request->fence, __ATOMIC_RELEASE);''')
a=s.index('bool\nMiniIOSurfaceDrawn(')
b=s.index('\n}',a)+2
s=s[:a]+r'''static uint32_t displayRechecks, displayRejected;
bool
MiniIOSurfaceDrawn(MiniIOSurface * surface, uint64_t milliseconds)
{
	if (__atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE) == 0) return true;
	if (gGPULock == NULL || !redwood_gpu_ready()) return false;
	const uint64_t start = mach_absolute_time();
	const uint64_t budget = MIN(milliseconds, (uint64_t)GPU_PATIENCE_MS) * 1000ULL;
	uint64_t used = 0;
	for (;;) {
		uint32_t raw[2], dedup[2];
		/* A zero deadline may be a last-moment check under the presenter's
		 * lock. Never take a blocking GPU lock in that case. */
		if (budget == 0) {
			if (!IOLockTryLock(gGPULock)) break;
		} else {
			IOLockLock(gGPULock);
		}
		const uint32_t stamp = __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE);
		if (dada_gpu_rings()) {
			raw[0] = surface->drawnOn[0];
			raw[1] = surface->drawnOn[1];
		} else {
			raw[0] = stamp;
			raw[1] = 0;
		}
		IOLockUnlock(gGPULock);
		const uint32_t n = redwood_dedup_fences(raw, 2, dedup);
		if (!n || !gpuWaitListLockFree(dedup, n, budget - used)) break;
		if (stamp == __atomic_load_n(&surface->drawn, __ATOMIC_ACQUIRE)) return true;
		__atomic_fetch_add(&displayRechecks, 1u, __ATOMIC_RELAXED);
		uint64_t ns;
		absolutetime_to_nanoseconds(mach_absolute_time() - start, &ns);
		used = ns / NSEC_PER_USEC;
		if (used >= budget) break;
	}
	__atomic_fetch_add(&displayRejected, 1u, __ATOMIC_RELAXED);
	return false;
}'''+s[b:]
# The private copy of each BO has a 64-bit presumed field which is never
# read or copied back. Save the handle identity there, never a live pointer.
assert s.count('presumed')==1 and 'copyout(bos' not in s
change('struct gpu_buffer {','struct gpu_buffer {\n\tuint64_t                        generation;')
change('uint32_t                fBufferCount;', 'uint32_t                fBufferCount;\n\tuint64_t                fBufferSerial;')
change('fBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);','fBufferSerial = 0;\n\tfBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);')
change('\tfBufferCount++;\n\tfBufferBytes', '\tb->generation = ++fBufferSerial;\n\tfBufferCount++;\n\tfBufferBytes')
change('\t\t\tfBufferCount++;\n\t\t\tfBufferBytes', '\t\t\tb->generation = ++fBufferSerial;\n\t\t\tfBufferCount++;\n\t\t\tfBufferBytes')
change('	struct gpu_buffer * buffer(uint32_t handle);','	struct gpu_buffer * buffer(uint32_t handle);\n	IOReturn waitProducer(struct msm_gem_submit_bo *bos, uint32_t count);')
a=s.index('	if (gGPURingSyncMs != 0 && !fYields && dada_gpu_rings()) {')
b=s.index('	/*\n	 * The GPU reads memory',a)
s=s[:a]+r'''	if (gGPURingSyncMs != 0 && !fYields && dada_gpu_rings() &&
	    (ret = waitProducer(bos, request->nr_bos)) != kIOReturnSuccess) {
		request->fence = 0;
		IOLockUnlock(gGPULock);
		goto out;
	}
	ret = kIOReturnBadArgument;
'''+s[b:]
change('IOReturn\nRedwoodGPUUserClient::submit(',r'''/* The compositor on ring 0 reads surfaces produced on ring 1. Called and returned with gGPULock held.
 * A single ticket covers all older producers on that FIFO. No buffer pointer
 * survives unlocking. Re-resolve after every wait, including a successful one.
 * The original sync threshold is a diagnostic, not permission to read early.
 * Bound the WHOLE transaction even if a producer keeps posting new work. */
IOReturn
RedwoodGPUUserClient::waitProducer(struct msm_gem_submit_bo *bos, uint32_t count)
{
	uint64_t start = 0, elapsed = 0, spent = 0;
	const uint64_t soft = (uint64_t)MIN(gGPURingSyncMs, 250u) * 1000ULL;
	const uint64_t budget = 250000ULL;
	bool waited = false, ok = false, invalid = false;
	for (;;) {
		if (fBuffers == NULL || !redwood_gpu_ready() || gGPUReported || !dada_gpu_rings()) break;
		uint32_t newest = 0;
		for (uint32_t i = 0; i < count; ++i) {
			struct gpu_buffer *b = buffer(bos[i].handle);
			/* The caller owns this copyin array. Its presumed addresses are unused.
			 * No pointer crosses a lock drop, even if a handle is recycled in place. */
			if (!b || (waited && bos[i].presumed != b->generation)) {
				invalid = true;
				break;
			}
			if (!waited) bos[i].presumed = b->generation;
			if (!b->surface) continue;
			uint32_t ticket = b->surface->drawnOn[1];
			if (ticket && (!newest || (int32_t)(ticket - newest) > 0)) newest = ticket;
		}
		if (invalid) break;
		if (!newest || redwood_gpu_done(newest)) { ok = true; break; }
		if (!waited) {
			start = mach_absolute_time();
			waited = true;
		} else {
			absolutetime_to_nanoseconds(mach_absolute_time() - start, &elapsed);
			if (elapsed / NSEC_PER_USEC >= budget) break;
		}
		const uint64_t remaining = budget - elapsed / NSEC_PER_USEC;
		IOLockUnlock(gGPULock);
		const bool done = gpuWaitLockFree(newest, remaining);
		IOLockLock(gGPULock);
		ringRescans++;
		if (!done && !redwood_gpu_done(newest)) break;
	}
	if (waited) {
		spent = mach_absolute_time() - start;
		gGPURingSyncWaits++;
		gGPURingSyncWaited += spent;
		absolutetime_to_nanoseconds(spent, &elapsed);
		if (elapsed / NSEC_PER_USEC >= soft) ringSlow++;
		ringPeak = MAX(ringPeak, elapsed / NSEC_PER_USEC);
	}
	if (invalid) {
		ringInvalid++;
	} else if (!ok) {
		if (++ringTimeout <= 4 || ringTimeout % 64 == 0)
			redwood_tl("v75 producer blocked count=%u waited_us=%llu\n", ringTimeout, elapsed / NSEC_PER_USEC);
	}
	return ok ? kIOReturnSuccess : (invalid ? kIOReturnBadArgument : kIOReturnTimeout);
}

IOReturn
RedwoodGPUUserClient::submit(''')
change('		redwood_tl("v74 submit us=',r'''		uint64_t producerNS = 0;
		absolutetime_to_nanoseconds(gGPURingSyncWaited, &producerNS);
		redwood_tl("v75 polls us=%llu probe_expired=%u short_expired=%u retry_expired=%u recheck=%u reject=%u\n",
		    v73At / 1000, gGPUStat.over, __atomic_exchange_n(&shortExpired, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&retryExpired, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&displayRechecks, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&displayRejected, 0u, __ATOMIC_RELAXED));
		redwood_tl("v75 spans us=%llu n=%u b0=%u b1=%u b2=%u b3=%u b4=%u b5=%u b6=%u make_us=%llu\n",
		    v73At / 1000, timed, by[0], by[1], by[2], by[3], by[4], by[5], by[6], making / 1000);
		redwood_tl("v75 sync us=%llu waits=%llu checks=%u slow=%u refused=%u stale=%u peak_us=%llu total_us=%llu retry_park=%u\n",
		    v73At / 1000, gGPURingSyncWaits, ringRescans, ringSlow, ringTimeout, ringInvalid, ringPeak, producerNS / 1000,
		    __atomic_exchange_n(&retryParks, 0u, __ATOMIC_RELAXED));
		gGPURingSyncWaits = gGPURingSyncWaited = ringPeak = 0;
		ringRescans = ringSlow = ringTimeout = ringInvalid = 0;
		redwood_tl("v74 submit us=''')
change('Nothing here orders the GPU\'s own work across the rings: backboardd reading a surface that a program\n				 * on ring 1 is still drawing reads it as it is then -- with one ring, the order of submission did that)', 'waitProducer orders the compositor after the current application producers on ring 1.)')
change('			dada_gpu_worked_by(by_pid, sizeof(by_pid));',r'''			dada_gpu_worked_by(by_pid, sizeof(by_pid));
			if (by_pid[0]) {
				uint64_t when;
				absolutetime_to_nanoseconds(mach_absolute_time(), &when);
				redwood_tl("v75 bypid us=%llu%s\n", when / 1000, by_pid);
			}''')
build('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp')
s=orig=(base/'hakios_dada_dpu.c').read_text()
change('static TUNABLE(uint32_t, scan_latch_stride,', 'static TUNABLE(uint32_t, scan_ack_probe_ms, "dadascan_ack_probe_ms", 0);\nstatic TUNABLE(uint32_t, scan_latch_stride,')
a=s.index('		/* On an early CTL acknowledgement')
b=s.index('	sc.track_frame = false;',a)
s=s[:a]+'''		/* Frame count is not a reliable release event in command mode.
		 * Keep this observation separate from actual CTL failure above. */
		sc.guards++;
		/* For matched comparisons, 3 restores the v74 delay. */
		for (uint32_t n = 0; n < scan_ack_probe_ms && n < 3; n++) {
			IOSleep(1);
			if (dpu(INTF(sc.intf) + INTF_FRAME_COUNT) != sc.frame_before) break;
		}
	}
'''+s[b:]
change('repeat, guards, guard_expired, busy_panel;', 'repeat, guards, busy_panel;')
change('v74 scan us=%llu flips=%llu repeat=%llu guards=%llu expired=%llu timeout=', 'v75 scan us=%llu flips=%llu repeat=%llu same_at_ack=%llu timeout=')
change('sc.repeat, sc.guards, sc.guard_expired, sc.waits_long','sc.repeat, sc.guards, sc.waits_long')
build('bsd/DEVELOPMENT/hakios_dada_dpu.o','bsd/dev/hakios_dada_dpu.c')
s=orig=(base/'MiniIOMobileFramebuffer.cpp').read_text()
change('uint32_t        fScanDeferredCount;',r'''uint32_t        fScanDeferredCount;
	uint32_t        fScanPreempted, fScanRetried;''')
change('	uint32_t set = swapWord(swap, SWAP_LAYERS_SET);',r'''	uint32_t set = swapWord(swap, SWAP_LAYERS_SET);
	uint32_t observed[SWAP_LAYERS] = {};''')
change('		if (surfaces[layer] != NULL && !MiniIOSurfaceDrawn(surfaces[layer], SWAP_GPU_MS)) {',r'''		if (surfaces[layer] == NULL) continue;
		observed[layer] = __atomic_load_n(&surfaces[layer]->drawn, __ATOMIC_ACQUIRE);
		if (!MiniIOSurfaceDrawn(surfaces[layer], SWAP_GPU_MS)) {''')
change('		if (fullDst) {\n			scanned = scanout(',r'''		if (fullDst) {
			/* A newer draw may arrive between the layer waits and presentation.
			 * Recheck only input surfaces. A delayed frame cannot spend a second
			 * wait budget under fLock or fall through to the CPU copy path. */
			MiniIOSurface *candidate = fRetained[singleIdx].surface;
			if (candidate == surfaces[singleIdx] && candidate->splashSlot >= 0) {
				const uint32_t latest = __atomic_load_n(&candidate->drawn, __ATOMIC_ACQUIRE);
				if (latest != observed[singleIdx]) {
					++fScanRetried;
					if (!MiniIOSurfaceDrawn(candidate, 0)) {
						++fScanPreempted;
						if (fScanPreempted <= 4 || (fScanPreempted & 63u) == 0)
							redwood_tl("v75 hold swap=%u sid=%u slot=%d before=%u after=%u checks=%u held=%u\n",
							    swapWord(swap, SWAP_ID), candidate->sid, (int)candidate->splashSlot,
							    observed[singleIdx], latest, fScanRetried, fScanPreempted);
						IOLockUnlock(fLock);
						return;
					}
				}
			}
			scanned = scanout(''')
build('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/MiniIOMobileFramebuffer.cpp')
s=orig=(base.parent/'dada-v73'/'hakios_dada_cpu.c').read_text()
change('extern uint64_t hakios_cpu_idle_mach(int cpu);',r'''extern uint64_t hakios_cpu_idle_mach(int cpu);
extern void hakios_prime_sched_stats(uint64_t *, uint64_t *, uint64_t *);''')
change('uint32_t limited[2] = {0},', 'uint32_t perf_only = 0, both_hot = 0;\n\tuint32_t limited[2] = {0},')
change('			heavy += cpu_memory_native',r'''			if (domains > 1 && busy[0] >= 900u) {
				perf_only += busy[1] <= 100u;
				both_hot += busy[1] >= 900u;
			}
			heavy += cpu_memory_native''')
change('			say("v73 cpu us=',r'''			uint64_t prime_choices, perf_choices, overrides;
			hakios_prime_sched_stats(&prime_choices, &perf_choices, &overrides);
			say("v75 dispatch us=%llu n=%u prime=%llu perf=%llu hint=%llu perf_only=%u both_hot=%u\n",
			    timestamp / NSEC_PER_USEC, (unsigned)(2000 / WINDOW_MS), prime_choices, perf_choices, overrides,
			    perf_only, both_hot);
			perf_only = both_hot = 0;
			say("v73 cpu us=''')
build('bsd/DEVELOPMENT/hakios_dada_cpu.o','bsd/dev/hakios_dada_cpu.c')
obj=v['XNU_OBJ']
libs=v['LIBS']
ls=w/'link.filelist'
ls.write_text('\n'.join(files)+'\n')
out=w/'dada-v75-kernel'
for p in files:
 if Path(p).parent==w:
  dump=subprocess.check_output(['llvm-objdump','-d',p],text=True)
  for bad in ('fadd','fsub','fmul','fdiv','scvtf','ucvtf'):
   assert '\t'+bad+'\t' not in dump
  print('checked',p)
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
k=out.read_bytes()
for key in (b'v73 gemfail us=',b'v74 submit us=',b'v75 scan us=',b'v74 retire retries=',b'v75 sync us=',b'v75 producer blocked',b'v75 spans us=',b'v75 polls us=',b'v75 bypid us=',b'v75 dispatch us=',b'v75 hold swap=',b'dadascan_ack_probe_ms'):
 assert key in k,key
assert b'v74 sameframe' not in k
print(out,len(k),hashlib.sha256(k).hexdigest())