from pathlib import Path
import os, shlex, shutil, subprocess, difflib, runpy
from concurrent.futures import ThreadPoolExecutor
w=Path(__file__).resolve().parent
root=w.parent
v=runpy.run_path(str(root/'build-v71-kernel.py'))
compile_unit=v['compile_unit']
compile_unit.__globals__['WORK']=w
x=v['XNU_SRC']
obj=v['XNU_OBJ']
lib=v['LIBS']
base=root/'dada-v71'
specs=[]
diff=[]
def replace(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b)
def unit(path,s,origin,flags=None):
    p=Path(path)
    out=p.stem+('.cpo' if p.suffix=='.cpp' else '.o')
    specs.append((f'{p.parts[0]}/DEVELOPMENT/{out}',path,s,flags or []))
    diff.extend(difflib.unified_diff(origin.splitlines(True),s.splitlines(True),'a/'+path,'b/'+path))
shutil.copy2(base/'redwood_gpu_zpool.inc',w)
p='osfmk/arm64/locore.s'
s=orig=(v['V69']/'locore.s').read_text()
a=s.index('\tcmn',s.index('// Screen the trap number'))
b=s.index('Ldada_time_candidate:',a)
s=s[:a]+'''#if MACH_ARM_TRAP_ABSTIME != -3 || MACH_ARM_TRAP_CONTTIME != -4
#error Unexpected ARM time trap numbers
#endif
	// Unsigned -4..-3 only. Positive calls take the first branch.
	cmn		w16, #4
	b.cc		Ldada_normal_sync
	cmn		w16, #2
	b.cs		Ldada_normal_sync
'''+s[b:]
unit(p,s,orig,['-DDADA_CPU_BASE_TIMEBASE=88'])
p='osfmk/kern/sched_prim.c'
s=orig=(x/p).read_text()
s=replace(s,'return pri >= BASEPRI_DEFAULT && pri < 80 &&','return idle != 0 && pri >= BASEPRI_DEFAULT && pri < 80 &&')
s=replace(s,'if (!(thread->sched_pri < BASEPRI_RTQUEUES &&\n\t\t\t\t\t\t    hakios_should_override_idle_hint','if (!((idle_map & ~(1ULL << processor->cpu_id)) != 0 && thread->sched_pri < BASEPRI_RTQUEUES &&\n\t\t\t\t\t\t    hakios_should_override_idle_hint')
s=replace(s,'cpuid = hakios_pick_idle_cpu(idle_map, pick_pri, &pset->cpu_preferred_last_chosen);','cpuid = idle_map ? hakios_pick_idle_cpu(idle_map, pick_pri, &pset->cpu_preferred_last_chosen) : -1;')
unit(p,s,orig)
p='osfmk/arm64/hakios_cpu_idle.c'
s=orig=(x/p).read_text()
a=s.index('\tint mode =',s.index('bool\nhakios_should_promote_running_thread('))
b=s.index('\n}',a)
s=s[:a]+'''	/* Only an idle Prime can be the destination here. */
	if ((unsigned)cpu >= 64u || !idle_map) return false;
	const uint64_t prime = hakios_prime_cpu_mask();
	if (!(idle_map & prime) || (prime & (1ULL << cpu))) return false;
	const int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	return hakios_prime_tier_for_pri(pri, mode) > 0 &&
	    !os_atomic_load(&hakios_sched_panel_dark, relaxed);'''+s[b:]
unit(p,s,orig)
p='bsd/dev/hakios_dada_cpu.c'
s=orig=(base/Path(p).name).read_text()
s=replace(s,'uint32_t cpu_burst[4] = { 0 };','''uint32_t cpu_burst[4] = { 0 };
	uint32_t limited[2] = {0}, top_req[2] = {0}, heavy = 0, gpu_sum = 0;
	int32_t peak_temp = INT32_MIN;
	uint32_t first_top[4] = {0};''')
s=replace(s,'cap[d] = dom[d].top_sustained;','''cap[d] = dom[d].top_sustained;
		/* Preserve first-match semantics even for duplicate OPPs. */
		while (first_top[d] < cap[d] && dom[d].khz[first_top[d]] < dom[d].khz[cap[d]]) first_top[d]++;''')
s=replace(s,'while (want < dom[d].top_sustained && dom[d].khz[want] < want_khz) {','''if (want_khz == dom[d].khz[dom[d].top_sustained]) {
					want = first_top[d];
				} else while (want < dom[d].top_sustained && dom[d].khz[want] < want_khz) {''')
a=s.index('\t\tif (!short_sample && ++ticks %')
s=s[:a]+'''		if (!short_sample) {
			for (uint32_t i = 0; i < domains && i < 2; i++) {
				limited[i] += cap[i] < dom[i].top_sustained;
				top_req[i] += dom[i].khz[level[i]] == dom[i].khz[dom[i].top_sustained];
			}
			heavy += cpu_memory_native && cpu_memory_level == CPU_MEMORY_HEAVY;
			gpu_sum += gpu_busy;
			peak_temp = MAX(peak_temp, temp);
		}
'''+s[a:]
a=s.index('\t\t\tsay("governor: cpu ')
s=s[:a]+r'''			say("v73 cpu us=%llu n=%u cap0=%u cap1=%u top0=%u top1=%u mem=%u heavy=%u gpu=%u gcap=%u temp10=%d\n",
			    timestamp / NSEC_PER_USEC, (unsigned)(2000 / WINDOW_MS), limited[0], limited[1], top_req[0], top_req[1],
			    (unsigned)cpu_memory_native, heavy, gpu_sum / (2000 / WINDOW_MS), gpu_heat_limited, peak_temp);
			limited[0] = limited[1] = top_req[0] = top_req[1] = heavy = gpu_sum = 0;
			peak_temp = INT32_MIN;
'''+s[a:]
unit(p,s,orig)
p='iokit/Kernel/RedwoodGPU.cpp'
s=orig=(base/Path(p).name).read_text()
a=s.index('\tbos = IONew(struct msm_gem_submit_bo')
b=s.index('\tif (copyin',a)
s=s[:a]+'''	/* Both arrays are plain data. Counts have been bounded above. */
	static_assert(sizeof(*bos) % alignof(struct msm_gem_submit_cmd) == 0, "command alignment");
	const size_t bytesBO = (size_t)request->nr_bos * sizeof(*bos);
	const size_t bytesAll = bytesBO + (size_t)request->nr_cmds * sizeof(*cmds);
	bos = (struct msm_gem_submit_bo *)IOMallocData(bytesAll);
	if (!bos) return kIOReturnNoMemory;
	cmds = (struct msm_gem_submit_cmd *)((uint8_t *)bos + bytesBO);
'''+s[b:]
a=s.index('\tif (bos != NULL)',s.index('out:\n',a))
b=s.index('\treturn ret;',a)
s=s[:a]+'\tIOFreeData(bos, bytesAll);\n'+s[b:]
s=replace(s,'if (f1 != 0 && !redwood_gpu_done(f1))','if (f1 != 0 && f1 != newest_r1 && !redwood_gpu_done(f1))')
s=replace(s,'uint32_t submissions, commands, buffers, surfaces, waits, over;', 'uint32_t submissions, commands, buffers, surfaces, waits, over, maxBO, maxCmd;')
s=replace(s,'} gGPUStat;','} gGPUStat;\nstatic uint32_t v73TimedOut, v73PrepBusy;')
s=replace(s,'gGPUStat.submissions++;','''gGPUStat.submissions++;
	gGPUStat.maxBO = MAX(gGPUStat.maxBO, request->nr_bos);
	gGPUStat.maxCmd = MAX(gGPUStat.maxCmd, request->nr_cmds);''')
s=replace(s,'if (!gpuWaitLockFree(r.waitFence.fence, patience_us)) {','''if (!gpuWaitLockFree(r.waitFence.fence, patience_us)) {
				if (patience_us) __atomic_fetch_add(&v73TimedOut, 1u, __ATOMIC_RELAXED);''')
s=replace(s,'if (!done) {\n\t\t\t\tret = kIOReturnBusy;', '''if (!done) {
				if (patience_us) __atomic_fetch_add(&v73PrepBusy, 1u, __ATOMIC_RELAXED);
				ret = kIOReturnBusy;''')
s=replace(s,'bzero(&gGPUStat, sizeof(gGPUStat));',r'''uint64_t v73At;
		absolutetime_to_nanoseconds(mach_absolute_time(), &v73At);
		IOLog("v73 gpu us=%llu sub=%u bo=%u cmd=%u waits=%u wait_us=%llu flush_us=%llu timeout=%u prep=%u\n",
		    v73At / 1000, gGPUStat.submissions, gGPUStat.maxBO, gGPUStat.maxCmd, gGPUStat.waits,
		    waiting / 1000, flushing / 1000, __atomic_exchange_n(&v73TimedOut, 0u, __ATOMIC_RELAXED),
		    __atomic_exchange_n(&v73PrepBusy, 0u, __ATOMIC_RELAXED));
		bzero(&gGPUStat, sizeof(gGPUStat));''')
unit(p,s,orig)
p='iokit/Kernel/MiniIOMobileFramebuffer.cpp'
s=orig=(x/p).read_text()
s=replace(s,'uint64_t        fStatWaiting;', 'uint64_t        fStatPeakWait;\n\tuint64_t        fStatWaiting;')
s=replace(s,'fStatWaiting += ready - began;', 'fStatWaiting += ready - began;\n\tfStatPeakWait = MAX(fStatPeakWait, ready - began);')
s=replace(s,'fStatSwapsLate = fStatStale = fStatStaleShown = 0;',r'''uint64_t peakWait, frameAt;
		absolutetime_to_nanoseconds(fStatPeakWait, &peakWait);
		absolutetime_to_nanoseconds(mach_absolute_time(), &frameAt);
		IOLog("v73 frame us=%llu frames=%u avg_us=%llu peak_us=%llu late=%u lost=%u stale=%u shown=%u\n",
		    frameAt / 1000, fStatFrames, waiting / fStatFrames / 1000, peakWait / 1000,
		    fStatSwapsLate, fStatLost, fStatStale, fStatStaleShown);
		fStatPeakWait = 0;
		fStatSwapsLate = fStatStale = fStatStaleShown = 0;''')
unit(p,s,orig)
(w/'kernel.diff').write_text(''.join(diff))
manifest=(base/'link.filelist').read_text().splitlines()
with ThreadPoolExecutor(4) as pool:
    for key,path in pool.map(compile_unit,specs):
        i,=[i for i,f in enumerate(manifest) if Path(f).name==Path(key).name]
        manifest[i]=path
ls=w/'link.filelist'
ls.write_text('\n'.join(manifest)+'\n')
out=w/'dada-v73-kernel'
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(lib/'ios26-firehose.a'),str(lib/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
print(out,out.stat().st_size)