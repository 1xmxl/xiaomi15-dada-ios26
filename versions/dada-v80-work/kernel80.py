from pathlib import Path
import difflib,shutil,subprocess,shlex,hashlib,runpy,json,re

w=Path(__file__).resolve().parent
root=w.parent;base=root/'dada-v79'
v=runpy.run_path(str(root/'build-v71-kernel.py'))
cc=v['compile_unit'];cc.__globals__['WORK']=w
files=(base/'link.filelist').read_text().splitlines()
old=json.loads((base/'inputs79.json').read_text())
for f in files:assert hashlib.sha256(Path(f).read_bytes()).hexdigest()==old[f],f
for name in ('MiniIOMobileFramebuffer.cpp','guard79.py','regress79.py','test78.py','bufferTests78.py','hakios_dada_gpu.c','hakios_cpu_idle.c','hakios_dada_cpu.c','hakios_dada_dpu.c','test77.py','bounds77.py','redwood_gpu_zpool.inc'):
 shutil.copy2(base/name,w)
def change(a,b,count=1):
 global s
 assert s.count(a)==count,(s.count(a),a)
 s=s.replace(a,b)
def build(obj,src):
 name=Path(src).name
 (w/(name+'.diff')).write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name,'b/'+name)))
 _,built=cc((obj,src,s,[]))
 # XNU's post-assembly setsegname step is outside the captured clang command.
 if name in ('bcopy.s','bzero.s'):
  import struct
  def hib(b):
   pos=32;found=0
   for _ in range(struct.unpack_from('<I',b,16)[0]):
    cmd,size=struct.unpack_from('<II',b,pos)
    if cmd==25:
     for j in range(struct.unpack_from('<I',b,pos+64)[0]):
      off=pos+72+80*j
      assert b[off:off+16].rstrip(bytes(1))==b'__text'
      assert b[off+16:off+32].rstrip(bytes(1))==b'__TEXT'
      b[off+16:off+32]=b'__HIB'.ljust(16,bytes(1));found+=1
    pos+=size
   assert found==1
   return b
  objpath=Path(built)
  objpath.write_bytes(hib(bytearray(objpath.read_bytes())))
 i,=[i for i,p in enumerate(files) if Path(p).name==Path(obj).name]
 files[i]=built
 print('built',built,flush=True)

orig=s=(base/'hakios_cpu_idle.c').read_text()
change('''	uint64_t hint_migr;
} hakios_sched_stats''','''	uint64_t hint_migr;
	/* The combined path accounts for both a pick and an override.
	 * Use one increment and fold it into both totals at sample time. */
	uint64_t override_to_prime;
	uint64_t override_to_perf;
} hakios_sched_stats''')
change('''		migrations += os_atomic_load(&hakios_sched_stats[cpu].hint_migr, relaxed);''','''		const uint64_t up = os_atomic_load(&hakios_sched_stats[cpu].override_to_prime, relaxed);
		const uint64_t down = os_atomic_load(&hakios_sched_stats[cpu].override_to_perf, relaxed);
		prime += up;
		perf += down;
		migrations += up + down + os_atomic_load(&hakios_sched_stats[cpu].hint_migr, relaxed);''')
i=s.index('static inline int\nhakios_resolve_pure(')
j=s.index('/* ---- End pure',i)
s=s[:i]+'''static inline int
hakios_resolve_pure(int hint, uint64_t idle, uint64_t prime, int pri,
    int mode, bool dark, int *cursor)
{
	if ((unsigned)hint >= 64u || !idle || !prime || !mode) return hint;
	if ((prime >> (unsigned)hint) & 1u) {
		/* On a lit display only low-priority and 80..85 housekeeping
		 * tasks can displace an otherwise valid Prime hint. */
		if (dark ? pri >= 97 : ((mode != 1 && mode != 2) ||
		    (pri > 20 && (unsigned)pri - 80u >= 6u))) return hint;
		uint64_t perf = idle & ~prime;
		return perf ? __builtin_ctzll(perf) : hint;
	}
	if (dark || pri >= 80 ||
	    !(mode == 2 ? pri >= 31 : mode == 1 && pri >= 37)) return hint;
	uint64_t available = idle & prime;
	if (!available) return hint;
	int chosen = hakios_lsb_next64(available, cursor ? *cursor : -1);
	if (cursor) *cursor = chosen;
	return chosen;
}

'''+s[j:]
i=s.index('int hakios_resolve_idle_hint(')
j=s.index('bool hakios_should_override_idle_hint(',i)
s=s[:i]+'''int hakios_resolve_idle_hint(int, uint64_t, int, int *);
int
hakios_resolve_idle_hint(int hint, uint64_t idle, int pri, int *cursor)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t prime = hakios_prime_cpu_mask();
	int chosen = hakios_resolve_pure(hint, idle, prime, pri, mode, dark, cursor);
	if (chosen != hint) {
		unsigned cpu = current_processor()->cpu_id;
		if ((prime >> (unsigned)hint) & 1u)
			os_atomic_inc(&hakios_sched_stats[cpu].override_to_perf, relaxed);
		else
			os_atomic_inc(&hakios_sched_stats[cpu].override_to_prime, relaxed);
	}
	return chosen;
}

'''+s[j:]
build('osfmk/DEVELOPMENT/hakios_cpu_idle.o','osfmk/arm64/hakios_cpu_idle.c')

orig=s=(base/'RedwoodGPU.cpp').read_text()
# WAIT_FENCE alone takes a deadline built with CLOCK_UPTIME_RAW in Turnip.
change('static TUNABLE(uint32_t, gGPUFenceUptime, "gpu_fence_uptime", 0);',
       '/* Turnip rw_call_inner builds selector 0x47 from CLOCK_UPTIME_RAW. */\nstatic TUNABLE(uint32_t, gGPUFenceUptime, "gpu_fence_uptime", 1);')
change('static uint32_t asyncOver, shortExpired, retryExpired;', '''static uint32_t asyncOver;
/* One relaxed increment per expired timed wait. Disjoint buckets make
 * the total, <=500us, and retry counters consistent at the snapshot. */
static uint32_t deadlineMisses[4];
static inline void
countDeadlineMiss(uint64_t us, bool retry)
{
	const unsigned bin = (retry ? 2u : 0u) | (us <= 500u ? 1u : 0u);
	__atomic_fetch_add(&deadlineMisses[bin], 1u, __ATOMIC_RELAXED);
}

struct DeadlineSnapshot {
	uint32_t total, shortCount, retries, shortRetries;
};
static inline DeadlineSnapshot
takeDeadlineSnapshot(void)
{
	uint32_t bins[4];
	for (unsigned i = 0; i < 4; ++i)
		bins[i] = __atomic_exchange_n(&deadlineMisses[i], 0u, __ATOMIC_RELAXED);
	return {bins[0] + bins[1] + bins[2] + bins[3], bins[1] + bins[3],
	    bins[2] + bins[3], bins[3]};
}
''')
change('static uint32_t v73TimedOut, v73PrepBusy;', 'static uint32_t v73PrepBusy;')
change('''				if (patience_us) {
					__atomic_fetch_add(&v73TimedOut, 1u, __ATOMIC_RELAXED);
					if (patience_us <= 500) __atomic_fetch_add(&shortExpired, 1u, __ATOMIC_RELAXED);
					if (retry) __atomic_fetch_add(&retryExpired, 1u, __ATOMIC_RELAXED);
				}''','''				if (patience_us) countDeadlineMiss(patience_us, retry);''')
change('''		redwood_tl("v73 gpu us=''','''		const DeadlineSnapshot expired = takeDeadlineSnapshot();
		redwood_tl("v73 gpu us=''')
change('__atomic_exchange_n(&v73TimedOut, 0u, __ATOMIC_RELAXED)', 'expired.total')
change('__atomic_exchange_n(&shortExpired, 0u, __ATOMIC_RELAXED)', 'expired.shortCount')
change('__atomic_exchange_n(&retryExpired, 0u, __ATOMIC_RELAXED)', 'expired.retries')
change('''		if (ringReuses) redwood_tl''',r'''		if (expired.total)
			redwood_tl("v80 fence us=%llu first_short=%u first_long=%u retry_short=%u retry_long=%u\n",
			    v73At / 1000, expired.shortCount - expired.shortRetries,
			    expired.total - expired.retries - (expired.shortCount - expired.shortRetries),
			    expired.shortRetries, expired.retries - expired.shortRetries);
		if (ringReuses) redwood_tl''')
# Preserve legacy small and extended inputs. Take a private copy once as before.
change('''	bzero(&r, sizeof(r));
	memcpy(&r, args->structureInput, size);''','''	/* Both wait requests consume only their first 24 bytes. Keep the
	 * entire caller payload for the success reply. No partial request
	 * reads an uninitialized tail. */
	if (selector == kMsmWaitFence && size == sizeof(r.waitFence)) {
		memcpy(&r.waitFence, args->structureInput, sizeof(r.waitFence));
	} else if ((selector == kMsmWaitFence || selector == kMsmGemCpuPrep) &&
	    size == sizeof(r.cpuPrep)) {
		memcpy(&r, args->structureInput, sizeof(r.cpuPrep));
	} else {
		bzero(&r, sizeof(r));
		memcpy(&r, args->structureInput, size);
	}''')
a=s.index('\tuint64_t now;',s.index('microsecondsUntil(const struct msm_timespec'))
b=s.index('\n}',a)
s=s[:a]+'''	if (!(when->seconds | when->nanoseconds)) return 0;
	const __int128 deadline = (__int128)when->seconds * NSEC_PER_SEC + when->nanoseconds;
	uint64_t now;
	absolutetime_to_nanoseconds(uptime ? mach_absolute_time() : mach_continuous_time(), &now);
	const __int128 left = deadline - now;
	if (left <= 0) return 0;
	const uint64_t max_us = (uint64_t)GPU_PATIENCE_MS * 1000ULL;
	if (left >= max_us * NSEC_PER_USEC) return max_us;
	return ((uint64_t)left + NSEC_PER_USEC - 1u) / NSEC_PER_USEC;'''+s[b:]
# Publish coherent start time + fence per ring. Avoid taking the global driver
# lock on a poll. A racing reader may skip one diagnostic sample.
i=s.index('\t\t\t\tstatic uint32_t gStallFence;')
j=s.index('\t\t\t\tif (patience_us == 0)',i)
s=s[:i]+'''				observeStall(ticket, dada_gpu_rings() ? ticket & 1u : 0u);
'''+s[j:]
i=s.index('static uint32_t asyncWaits')
s=s[:i]+'''/* A poller can be preempted between reading the ticket and the
 * clock. Use a per-ring sequence. Do not spin behind another observer.
 * Protocol data is atomic. Only the rare diagnostic uses gGPULock. */
struct __attribute__((aligned(64))) StallWatch {
	uint64_t sequence, since, reportedSequence;
	uint32_t ticket;
};
static StallWatch stallWatch[2];
static void
observeStall(uint32_t ticket, unsigned ring)
{
	StallWatch &watch = stallWatch[ring];
	uint64_t seq = __atomic_load_n(&watch.sequence, __ATOMIC_ACQUIRE);
	if (seq & 1u) return;
	if (__atomic_load_n(&watch.ticket, __ATOMIC_RELAXED) != ticket) {
		if (!__atomic_compare_exchange_n(&watch.sequence, &seq, seq + 1u, false,
		    __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) return;
		__atomic_store_n(&watch.since, mach_absolute_time(), __ATOMIC_RELAXED);
		__atomic_store_n(&watch.ticket, ticket, __ATOMIC_RELEASE);
		__atomic_store_n(&watch.sequence, seq + 2u, __ATOMIC_RELEASE);
		return;
	}
	const uint64_t since = __atomic_load_n(&watch.since, __ATOMIC_RELAXED);
	const uint64_t now = mach_absolute_time();
	if (now < since) return;
	uint64_t ns;
	absolutetime_to_nanoseconds(now - since, &ns);
	if (ns < 3000ULL * NSEC_PER_MSEC) return;
	__atomic_thread_fence(__ATOMIC_ACQUIRE);
	if (seq != __atomic_load_n(&watch.sequence, __ATOMIC_RELAXED)) return;
	if (!__atomic_load_n(&gGPUReported, __ATOMIC_ACQUIRE) &&
	    __atomic_load_n(&watch.reportedSequence, __ATOMIC_RELAXED) != seq) {
		IOLockLock(gGPULock);
		if (seq == __atomic_load_n(&watch.sequence, __ATOMIC_ACQUIRE) &&
		    __atomic_load_n(&watch.reportedSequence, __ATOMIC_RELAXED) != seq &&
		    !redwood_gpu_done(ticket)) {
			__atomic_store_n(&watch.reportedSequence, seq, __ATOMIC_RELAXED);
			redwood_gpu_report("fence stalled >=3s");
		}
		IOLockUnlock(gGPULock);
	}
	delay_for_interval(200, NSEC_PER_USEC);
}

'''+s[i:]
build('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp')
orig=s=(base/'MiniIOMobileFramebuffer.cpp').read_text()
i=s.index('bool\nIOMobileFramebuffer::superseded')
j=s.index('void\nIOMobileFramebuffer::show(',i)
part=s[i:j]
part=part.replace('bool skip = false;', '''MiniIOSurface *replacement = NULL;
	uint32_t replacementTicket = 0;''').replace('skip = ticket &&', 'bool skip = ticket &&').replace('skip = false;', '''skip = false;
			if (skip) {
				replacement = other;
				replacementTicket = ticket;
			}''')
part=part.replace('return skip;', '''/* Only the presenter drains this queue. The next slot still holds
	 * the surface. Never nest the queue lock with a GPU lock and never
	 * sleep for a possible replacement. Verify the exact draw again. */
	if (!replacement || !MiniIOSurfaceDrawn(replacement, 0)) return false;
	return __atomic_load_n(&replacement->drawn, __ATOMIC_ACQUIRE) == replacementTicket;''')
assert part.count('replacementTicket')==3
s=s[:i]+part+s[j:]
build('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/MiniIOMobileFramebuffer.cpp')
obj=v['XNU_OBJ'];libs=v['LIBS']
ls=w/'link.filelist';ls.write_text('\n'.join(files)+'\n')
out=w/'dada-v80-kernel'
for file in files:
 if Path(file).parent!=w:continue
 dump=subprocess.check_output(['llvm-objdump','--no-show-raw-insn','--mattr=+v8.5a,+pauth,+lse,+rcpc,+crypto,+fp16fml,+fullfp16','-d',file],text=True)
 (w/(Path(file).name+'.asm')).write_text(dump)
 assert not re.search(r'\b(?:fadd|fsub|fmul|fdiv|scvtf|ucvtf)\b',dump)
 if file.endswith(('bcopy.o','bzero.o')):assert not re.search(r'\b[vdq][0-9]+\b(?=[,\s])',dump)
 print('checked',Path(file).name,dump.count('<unknown>'))
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
for path in [base/'dada-v79-kernel',out]:
 text=subprocess.check_output(['llvm-nm','-n',path],text=True)
 (w/(path.name+'.nm')).write_text('\n'.join(l for l in text.splitlines() if l.split() and ('gGPUFenceUptime' in l.split()[-1] or 'gGPUFencePollFast' in l.split()[-1] or 'RedwoodGPUUserClient14externalMethod' in l.split()[-1] or l.split()[-1] in ('__ZL17microsecondsUntilPK12msm_timespecb','__ZL15gpuWaitLockFreejyb','_redwood_gpu_ready','_mach_absolute_time','_mach_continuous_time','_absolutetime_to_nanoseconds','_gGPUFencePollFast','_gWaitLines','_gGPUFenceUptime','_gGPUFenceCounters','_hakios_resolve_idle_hint','_hakios_prime_sched_stats','_hakios_should_promote_running_thread','_hakios_prime_mask_cached','_hakios_sched_panel_dark','_hakios_prime_bias_mode','_hakios_sched_stats','_current_processor','__bcopyin','__bcopyout','_copyin','_copyout','_memcpy','_memmove','_bcopy','_ovbcopy','_secure_memset','_memset','___bzero','_bzero','_dada_gpu_done','_hakios_dada_gpu_wait_fence_irq','_dada_gpu_flush_cache_range'))))
k=out.read_bytes()
assert b'v80 fence us=' in k and b'v79 scan changed=' in k and b'v77 surface reuse waits=' in k
h={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files+[str(out),str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a')]}
(w/'inputs80.json').write_text(json.dumps(h,indent=2))
print(out,len(k),h[str(out)])

