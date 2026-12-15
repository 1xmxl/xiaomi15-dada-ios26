from pathlib import Path
f=Path('kernel75.py')
s=f.read_text()
idx=s.index("change('\tstruct gpu_buffer * buffer(")
s=s[:idx]+r"""# The private copy of each BO has a 64-bit presumed field which is never
# read or copied back. Save the handle identity there, never a live pointer.
assert s.count('presumed')==1 and 'copyout(bos' not in s
change('struct gpu_buffer {','struct gpu_buffer {\n\tuint64_t                        generation;')
change('uint32_t                fBufferCount;', 'uint32_t                fBufferCount;\n\tuint64_t                fBufferSerial;')
change('fBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);','fBufferSerial = 0;\n\tfBuffers = IONewZero(struct gpu_buffer, GPU_BUFFERS);')
change('\tfBufferCount++;\n\tfBufferBytes', '\tb->generation = ++fBufferSerial;\n\tfBufferCount++;\n\tfBufferBytes')
change('\t\t\tfBufferCount++;\n\t\t\tfBufferBytes', '\t\t\tb->generation = ++fBufferSerial;\n\t\t\tfBufferCount++;\n\t\t\tfBufferBytes')
"""+s[idx:]
s=s.replace('ringRescans, ringSlow, ringTimeout;', 'ringRescans, ringSlow, ringTimeout, ringInvalid;')
s=s.replace('waitProducer(const struct msm_gem_submit_bo *bos','waitProducer(struct msm_gem_submit_bo *bos')
s=s.replace('bool waited = false, ok = false;', 'bool waited = false, ok = false, invalid = false;')
s=s.replace('if (!b || !b->surface) continue;',r'''/* The caller owns this copyin array. Its presumed addresses are unused.
			 * No pointer crosses a lock drop, even if a handle is recycled in place. */
			if (!b || (waited && bos[i].presumed != b->generation)) {
				invalid = true;
				break;
			}
			if (!waited) bos[i].presumed = b->generation;
			if (!b->surface) continue;''')
s=s.replace('		if (!newest || redwood_gpu_done(newest))','		if (invalid) break;\n		if (!newest || redwood_gpu_done(newest))')
s=s.replace('	if (!ok) {\n		if (++ringTimeout','	if (invalid) {\n		ringInvalid++;\n	} else if (!ok) {\n		if (++ringTimeout')
s=s.replace('refused=%u peak_us=', 'refused=%u stale=%u peak_us=').replace('ringSlow, ringTimeout, ringPeak,','ringSlow, ringTimeout, ringInvalid, ringPeak,').replace('ringRescans = ringSlow = ringTimeout = 0;', 'ringRescans = ringSlow = ringTimeout = ringInvalid = 0;')
s=s.replace('bool waitProducer(struct', 'IOReturn waitProducer(struct').replace("r'''/* Compositor reads from ring 1.", "r'''/* The compositor on ring 0 reads surfaces produced on ring 1.")
s=s.replace('bool\nRedwoodGPUUserClient::waitProducer(', 'IOReturn\nRedwoodGPUUserClient::waitProducer(')
s=s.replace('	return ok;\n}', '	return ok ? kIOReturnSuccess : (invalid ? kIOReturnBadArgument : kIOReturnTimeout);\n}')
s=s.replace('!waitProducer(bos, request->nr_bos)) {','(ret = waitProducer(bos, request->nr_bos)) != kIOReturnSuccess) {').replace('		ret = kIOReturnTimeout;\n		goto out;\n	}', '		goto out;\n	}\n	ret = kIOReturnBadArgument;')
s=s.replace('		redwood_tl("v75 sync us=',r'''		redwood_tl("v75 spans us=%llu n=%u b0=%u b1=%u b2=%u b3=%u b4=%u b5=%u b6=%u make_us=%llu\n",
		    v73At / 1000, timed, by[0], by[1], by[2], by[3], by[4], by[5], by[6], making / 1000);
		redwood_tl("v75 sync us=''')
s=s.replace("build('iokit/DEVELOPMENT/RedwoodGPU.cpo'",r"""change('			dada_gpu_worked_by(by_pid, sizeof(by_pid));',r'''			dada_gpu_worked_by(by_pid, sizeof(by_pid));
			if (by_pid[0]) {
				uint64_t when;
				absolutetime_to_nanoseconds(mach_absolute_time(), &when);
				redwood_tl("v75 bypid us=%llu%s\n", when / 1000, by_pid);
			}''')
build('iokit/DEVELOPMENT/RedwoodGPU.cpo'""")
s=s.replace("obj=v['XNU_OBJ']",r"""s=orig=(base.parent/'dada-v73'/'hakios_dada_cpu.c').read_text()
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
obj=v['XNU_OBJ']""")
s=s.replace("b'v75 producer blocked'", "b'v75 producer blocked',b'v75 spans us=',b'v75 bypid us=',b'v75 dispatch us='")
f.write_text(s)
f=Path('test75.py')
s=f.read_text().replace("producer=fn(g,'bool\\n","producer=fn(g,'IOReturn\\n").replace('struct gpu_buffer{MiniIOSurface *surface;};', 'struct gpu_buffer{MiniIOSurface *surface;uint64_t generation;};\nusing IOReturn=int;enum {kIOReturnSuccess=0,kIOReturnBadArgument=1,kIOReturnTimeout=2};')
s=s.replace('ringTimeout,retryParks','ringTimeout,ringInvalid,retryParks').replace('bool waitProducer(const msm_gem_submit_bo*,uint32_t);','IOReturn waitProducer(msm_gem_submit_bo*,uint32_t);\n bool waitOK(msm_gem_submit_bo *bo,uint32_t n){return waitProducer(bo,n)==kIOReturnSuccess;}').replace('c.waitProducer(', 'c.waitOK(')
s=s.replace("old=old.replace('bounded edge wait'", """old=old.replace('ack=true;assert(return_to_panel(false)', 'ack=true;sc.track_frame=true;sc.frame_before=0xffffffff;frame=0;assert(return_to_panel(false)').replace('assert(reserve_driver_slot(0));sc.pending=true;', 'assert(sc.guards==1);assert(reserve_driver_slot(0));sc.pending=true;')
old=old.replace('bounded edge wait'""")
s=s.replace(' finished=0;surf[0].drawnOn[1]=0xffffffff;',r''' finished=0;surf[0].drawnOn[1]=7;finishUs=clockUs+400;
 post=[&](){++b[1].generation;};
 assert(c.waitProducer(bo,2)==kIOReturnBadArgument&&ringInvalid==1&&gGPULock);
 post={};assert(c.waitOK(bo,2));
 finished=0;finishUs=clockUs+400;post=[&](){bo[0].handle=0;};
 assert(c.waitProducer(bo,2)==kIOReturnBadArgument&&ringInvalid==2&&gGPULock);
 post={};bo[0].handle=1;assert(c.waitOK(bo,2));
 puts("handle recycled and released during unlocked wait: rejected, new request valid");
 finished=0;surf[0].drawnOn[1]=0xffffffff;''')
s=s.replace('assert(!c.waitOK(bo,128)&&gGPULock&&clockUs-t<=250010&&ringTimeout==1);','assert(c.waitProducer(bo,128)==kIOReturnTimeout&&gGPULock&&clockUs-t<=250010&&ringTimeout==1);')
f.write_text(s)
