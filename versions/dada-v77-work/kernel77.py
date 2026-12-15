from pathlib import Path
import difflib,shutil,subprocess,shlex,hashlib,runpy
w=Path(__file__).resolve().parent
base=w.parent/'dada-v75'
v=runpy.run_path(str(w.parent/'build-v71-kernel.py'))
cc=v['compile_unit']
cc.__globals__['WORK']=w
shutil.copy2(base/'redwood_gpu_zpool.inc',w)
files=(base/'link.filelist').read_text().splitlines()
def change(a,b,count=1):
 global s
 assert s.count(a)==count,(s.count(a),a)
 s=s.replace(a,b)
def build(obj,src,extra=None):
 name=Path(src).name
 (w/(name+'.diff')).write_text(''.join(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),'a/'+name,'b/'+name)))
 _,built=cc((obj,src,s,extra or []))
 i,=[i for i,p in enumerate(files) if Path(p).name==Path(obj).name]
 files[i]=built
 print('built',built,flush=True)
s=orig=(base.parent/'dada-v73'/'locore.s').read_text()
# The candidate is already known to be one of the two exact time traps.
a=s.index('\tstp\t\tx3, x4, [sp, #-32]!',s.index('Ldada_time_candidate:'))
s=s[:a]+'''	// -3 has bit 0 set. Only -4 requires the suspended time snapshot.
	tbnz		w16, #0, Ldada_absolute
'''+s[a:]
a=s.index('\tcmn\t\tw16, #-MACH_ARM_TRAP_CONTTIME',s.index('Ldada_time_retry:'))
b=s.index('\tdmb',a)
s=s[:a]+s[b:]
a=s.index('Ldada_time_slow:',s.index('Ldada_time_restore_slow:'))
s=s[:a]+'''	b		Ldada_time_slow
Ldada_absolute:
	stp		x3, x4, [sp, #-16]!
Ldada_absolute_retry:
	ldr		x2, [x1, DADA_CPU_BASE_TIMEBASE]
	isb
	mrs		x3, CNTVCT_EL0
	ldr		x4, [x1, DADA_CPU_BASE_TIMEBASE]
	cmp		x2, x4
	b.ne		Ldada_absolute_retry
	ldr		w4, [x1, CPU_PENDING_AST]
	cbnz		w4, Ldada_absolute_slow
	add		x0, x3, x2
	ldp		x3, x4, [sp], #16
	ldp		x1, x2, [sp], #16
	ERET_NO_STRAIGHT_LINE_SPECULATION
Ldada_absolute_slow:
	ldp		x3, x4, [sp], #16
'''+s[a:]
build('osfmk/DEVELOPMENT/locore.o','osfmk/arm64/locore.s',['-DDADA_CPU_BASE_TIMEBASE=88'])
s=orig=(base.parent/'dada-v74'/'hakios_cpu_idle.c').read_text()
anchor='/* ---- End pure Oryon'
change(anchor,r'''/* When an idle hint is overridden, the opposite tier is guaranteed to
 * have a candidate.  Do not classify the priority or read the policy twice. */
static inline int
hakios_resolve_pure(int hint, uint64_t idle, uint64_t prime, int pri,
    int mode, bool dark, int *cursor)
{
	if (!hakios_should_override_idle_hint_pure_ex(hint, idle, prime, pri, mode, dark))
		return hint;
	if (prime & (1ULL << hint))
		return hakios_lsb_first64(idle & ~prime);
	const int chosen = hakios_lsb_next64(idle & prime, cursor ? *cursor : -1);
	if (cursor && chosen >= 0) *cursor = chosen;
	return chosen;
}

'''+anchor)
anchor='bool hakios_should_override_idle_hint(int hint_cpu, uint64_t idle_map, int pri);'
change(anchor,r'''int hakios_resolve_idle_hint(int, uint64_t, int, int *);
int
hakios_resolve_idle_hint(int hint, uint64_t idle, int pri, int *cursor)
{
	int mode = os_atomic_load(&hakios_prime_bias_mode, relaxed);
	bool dark = os_atomic_load(&hakios_sched_panel_dark, relaxed) != 0u;
	uint64_t prime = hakios_prime_cpu_mask();
	int chosen = hakios_resolve_pure(hint, idle, prime, pri, mode, dark, cursor);
	if (chosen >= 0 && chosen != hint) {
		unsigned cpu = current_processor()->cpu_id;
		os_atomic_inc(&hakios_sched_stats[cpu].hint_migr, relaxed);
		if ((prime >> chosen) & 1ULL)
			os_atomic_inc(&hakios_sched_stats[cpu].to_prime, relaxed);
		else
			os_atomic_inc(&hakios_sched_stats[cpu].to_perf, relaxed);
	}
	return chosen;
}

'''+anchor)
change('hakios_cpu_idle_mach(int cpu)','hakios_cpu_idle_at(int cpu, uint64_t now)',2)
a=s.index('\tuint64_t idle = os_atomic_load(&recount')
b=s.index('\n}',a)
s=s[:a]+r'''	/* A sibling can switch out of idle during sampling. Retry a changed
	 * timestamp once. A new idle period can start after this window. */
	uint64_t stamp = os_atomic_load_wide(&recount->rpr_state_last_abs_time, acquire);
	uint64_t idle = os_atomic_load(&recount->rpr_idle_time_mach, relaxed);
	uint64_t check = os_atomic_load_wide(&recount->rpr_state_last_abs_time, acquire);
	if (__improbable(check != stamp)) {
		stamp = check;
		idle = os_atomic_load(&recount->rpr_idle_time_mach, relaxed);
	}
	const uint64_t start = stamp & ~idling;
	if ((stamp & idling) && start < now) idle += now - start;
	return idle;'''+s[b:]
build('osfmk/DEVELOPMENT/hakios_cpu_idle.o','osfmk/arm64/hakios_cpu_idle.c')
s=orig=(base.parent/'dada-v73'/'sched_prim.c').read_text()
a=s.index('\t\t\t\t\t\tif (!((idle_map & ~(1ULL')
b=s.index('\n#else',a)
s=s[:a]+r'''						if (!(idle_map & ~(1ULL << processor->cpu_id)) ||
						    thread->sched_pri >= BASEPRI_RTQUEUES) return processor;
						/* The full search gives perfcontrol first refusal.  Use the
						 * combined path only if it cannot alter that decision. */
						if (pset->perfcontrol_cpu_migration_bitmask == 0 &&
						    (idle_map & pset->perfcontrol_cpu_preferred_bitmask) == 0) {
							extern int hakios_resolve_idle_hint(int, uint64_t, int, int *);
							assert((idle_map & pset->pending_AST_URGENT_cpu_mask) == 0);
							int resolved = hakios_resolve_idle_hint(processor->cpu_id, idle_map,
							    eff_pri, &pset->cpu_preferred_last_chosen);
							if (resolved >= 0) return processor_array[resolved];
						} else if (!hakios_should_override_idle_hint(processor->cpu_id,
						    non_avoided_idle_map != 0 ? non_avoided_idle_map : idle_map, eff_pri)) {
							return processor;
						}'''+s[b:]
build('osfmk/DEVELOPMENT/sched_prim.o','osfmk/kern/sched_prim.c')
s=orig=(base/'hakios_dada_cpu.c').read_text()
change('extern uint64_t hakios_cpu_idle_mach(int cpu);','extern uint64_t hakios_cpu_idle_at(int cpu, uint64_t now);')
change('\t\tidle_was[c] = hakios_cpu_idle_mach((int)c);\n','')
change('\tat_was = mach_absolute_time();','''	at_was = mach_absolute_time();
	for (uint32_t c = 0; c < cpus; c++) idle_was[c] = hakios_cpu_idle_at((int)c, at_was);''')
change('uint64_t idle = hakios_cpu_idle_mach((int)c), spent = idle - idle_was[c];',r'''uint64_t idle = hakios_cpu_idle_at((int)c, now);
				/* Do not turn a regressed cumulative value into an unsigned
				 * full-window idle sample, nor charge the same idle time twice. */
				if (__improbable(idle < idle_was[c])) idle = idle_was[c];
				uint64_t spent = idle - idle_was[c];''')
build('bsd/DEVELOPMENT/hakios_dada_cpu.o','bsd/dev/hakios_dada_cpu.c')
s=orig=(base/'RedwoodGPU.cpp').read_text()
change('uint16_t fSurfaceHeads[256];','uint16_t fSurfaceHeads[256];\n\tuint32_t fSurfaceCount; /* under gGPULock after initialization */')
change('bzero(fSurfaceHeads, sizeof(fSurfaceHeads));','bzero(fSurfaceHeads, sizeof(fSurfaceHeads));\n\tfSurfaceCount = 0;')
change('b->nextSurface = *head;','b->nextSurface = *head;\n\t\t++fSurfaceCount;')
change('*link = b->nextSurface;','*link = b->nextSurface;\n\t\t\t\t--fSurfaceCount;')
change('static uint32_t ringRescans,','static uint32_t ringReuses;\nstatic uint32_t ringRescans,')
change('uint32_t ticket = b->surface->drawnOn[1];','''/* A compositor read must finish before the application overwrites
			 * the same storage.  Only consider previously submitted work on the
			 * other ring.  No same-ring wait is ever introduced. */
			uint32_t ticket = b->surface->drawnOn[fYields ? 0u : 1u];''')
change('gGPURingSyncMs != 0 && !fYields && dada_gpu_rings() &&','gGPURingSyncMs != 0 && fSurfaceCount != 0 && dada_gpu_rings() &&')
change('gGPURingSyncWaits++;','gGPURingSyncWaits++;\n\t\tif (fYields) ringReuses++;')
change('gGPURingSyncWaits = gGPURingSyncWaited = ringPeak = 0;',r'''if (ringReuses) redwood_tl("v77 surface reuse waits=%u\n", ringReuses);
		ringReuses = 0;
		gGPURingSyncWaits = gGPURingSyncWaited = ringPeak = 0;''')
change('waitProducer orders the compositor after the current application producers on ring 1.', 'waitProducer orders both directions when a surface changes rings.')
# After the last lock drop validate each index once. The local copyin buffers
# neither escape nor get copied out. Preserve prior invalid command rejection.
a=s.index('\tagain = pushInterval;')
b=s.index('\n\treap();',a)
t=s[a:b]
assert t.count('buffer(bos[i].handle)')==3
t=t.replace('if (b == NULL) {\n\t\t\tcontinue;', 'if (b == NULL) {\n\t\t\tbos[i].handle = 0;\n\t\t\tcontinue;',1)
i=t.index('redwood_gpu_to_memory(NULL, 0)')
u=t[i:].replace('buffer(bos[i].handle)', '(bos[i].handle ? &fBuffers[bos[i].handle - 1] : NULL)')
u=u.replace('cmds[i].submit_idx < request->nr_bos ? buffer(bos[cmds[i].submit_idx].handle) : NULL;',r'''NULL;
		if (cmds[i].submit_idx < request->nr_bos) {
			uint32_t handle = bos[cmds[i].submit_idx].handle;
			if (handle) b = &fBuffers[handle - 1];
		}''')
assert 'bos[i].handle = 0;' in t and 'buffer(bos[' not in u
s=s[:a]+'''	/* Validate handles once in the private copy. gGPULock excludes all
	 * handle recycling until command validation and fence publication finish. */
'''+t[:i]+u+s[b:]
build('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp')

s=orig=(base/'MiniIOMobileFramebuffer.cpp').read_text()
change('#define SWAP_SIZE               0x46c','#define SWAP_SIZE               0x46c\n#define SWAP_KEEP               0x110 /* last diagnostic word is at 0x10c */')
change('fSwap[SWAP_QUEUE][SWAP_SIZE]', 'fSwap[SWAP_QUEUE][SWAP_KEEP]')
change('memcpy(fSwap[slot], swap, SWAP_SIZE);',r'''static_assert(SWAP_LAYERS_CLEARED + 4 <= SWAP_KEEP && SWAP_KEEP <= SWAP_SIZE, "swap header");
	memcpy(fSwap[slot], swap, SWAP_KEEP);
	const uint32_t set = swapWord(swap, SWAP_LAYERS_SET);
	const uint32_t clear = swapWord(swap, SWAP_LAYERS_CLEARED);''')
change('fSwapSurfaces[slot][layer] = sid != 0 ? MiniIOSurfaceCopy(sid) : NULL;',r'''if (!fb_layer_update(set, clear, layer)) sid = 0;
		fSwapSurfaces[slot][layer] = sid != 0 ? MiniIOSurfaceCopy(sid) : NULL;''')
a=s.index('void\nIOMobileFramebuffer::present(const')
s=s[:a]+r'''/* Unspecified layers retain their state. Legacy callers may omit both masks. */
static inline bool
fb_layer_update(uint32_t set, uint32_t clear, unsigned layer)
{
	const uint32_t bit = 1u << layer;
	return !(clear & bit) && ((set & bit) || !(set | clear));
}

'''+s[a:]
a=s.index('\tstatic uint8_t swap[SWAP_SIZE]')
b=s.index('\tfor (;;)',a)
s=s[:a]+s[b:]
a=s.index('\t\tmemcpy(swap, fSwap[')
b=s.index('\t\tIOLockUnlock(fSwapLock);',a)
s=s[:a]+r'''		/* Only this consumer advances fSwapFirst, after show and release.
		 * Producers append at first + waiting and cannot reuse this slot. */
		const uint8_t *swap = fSwap[fSwapFirst];
		MiniIOSurface **surfaces = fSwapSurfaces[fSwapFirst];
'''+s[b:]
a=s.index('\t\t\tuint8_t old[SWAP_SIZE];')
b=s.index('\t\t\treturn kIOReturnSuccess;',a)
s=s[:a]+r'''			static_assert(SWAP26_SHIFT + SWAP_SIZE <= SWAP26_SIZE, "shifted swap");
			fOwner->present((const uint8_t *)args->structureInput + SWAP26_SHIFT);
'''+s[b:]
change('\tuint32_t cleared = swapWord(swap, SWAP_LAYERS_CLEARED);\n','')
change('\tuint32_t observed[SWAP_LAYERS] = {};',r'''	const uint32_t cleared = swapWord(swap, SWAP_LAYERS_CLEARED);
	for (unsigned i = 0; i < SWAP_LAYERS; ++i) {
		uint32_t sid = swapWord(swap, SWAP_SURFACE(i));
		if (sid && fb_layer_update(set, cleared, i) &&
		    (!surfaces[i] || surfaces[i]->sid != sid)) {
			static uint32_t missing;
			if (++missing <= 4 || !(missing & 63))
				redwood_tl("v77 missing swap=%u layer=%u sid=%u count=%u\n",
				    swapWord(swap, SWAP_ID), i, sid, missing);
			return;
		}
	}
	uint32_t observed[SWAP_LAYERS] = {};''')
change('\tint singleIdx = -1;',r'''	/* Acquire replacements before changing the first layer. A failed lookup
	 * must not expose a previous desktop layer through a partial commit. */
	MiniIOSurface *staged[SWAP_LAYERS] = {};
	for (unsigned i = 0; i < SWAP_LAYERS; ++i) {
		if (!surfaces[i] || surfaces[i] == fRetained[i].surface) continue;
		staged[i] = MiniIOSurfaceCopy(surfaces[i]->sid);
		if (staged[i] != surfaces[i]) {
			for (unsigned j = 0; j <= i; ++j) if (staged[j]) MiniIOSurfaceDrop(staged[j]);
			IOLockUnlock(fLock);
			return;
		}
	}
	int singleIdx = -1;''')
a=s.index('} else if (inSid != 0u) {')
b=s.index('\t\t\tfRetained[layer].sid = inSid;',a)
s=s[:a]+r'''} else if (inSid != 0u && fb_layer_update(set, cleared, layer)) {
			if (staged[layer]) {
				if (fRetained[layer].surface) MiniIOSurfaceDrop(fRetained[layer].surface);
				fRetained[layer].surface = staged[layer];
			}
'''+s[b:]
change('\t\tif (!drainScanRetire()) return false;\n\t\tuint64_t flipBegan','\t\tuint64_t flipBegan')
change('\tif (!drainScanRetire()) return false;\n\tif ((buffer =','\tif ((buffer =')
change('\t\t\t/* A newer draw may arrive between',r'''			/* Finish the previous flip BEFORE the final fence check. Retiring
			 * can sleep for a whole refresh and admit a newer submission. */
			if (!drainScanRetire()) { IOLockUnlock(fLock); return; }
			/* A newer draw may arrive between''')
change('if (candidate == surfaces[singleIdx] && candidate->splashSlot >= 0) {','if (candidate != NULL) {')
change('if (latest != observed[singleIdx]) {','if (latest != observed[singleIdx] || candidate != surfaces[singleIdx]) {')
build('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/MiniIOMobileFramebuffer.cpp')
s=orig=(base/'hakios_dada_dpu.c').read_text()
change('if (slot == sc.shown && !sc.on_panel) sc.repeat++;',r'''if (slot == sc.shown && !sc.on_panel) sc.repeat++;
	/* Both scanout paths program identical geometry. Restoring panel
	 * registers invalidates the cache through on_panel. Refresh all fields
	 * periodically as well as on a mode change. Never skip a flush or DSB. */
	const bool address_only = !sc.on_panel && sc.shown >= 0 && sc.w == w &&
	    sc.h == h && sc.stride == stride && (sc.zc_shows & 63u) != 0;''')
change('wr(b + SSPP_SRC0_ADDR, sc.buffer_pa[slot]);','wr(b + SSPP_SRC0_ADDR, sc.buffer_pa[slot]);\n\t\tif (address_only) continue;')
build('bsd/DEVELOPMENT/hakios_dada_dpu.o','bsd/dev/hakios_dada_dpu.c')
obj=v['XNU_OBJ']
libs=v['LIBS']
ls=w/'link.filelist'
ls.write_text('\n'.join(files)+'\n')
out=w/'dada-v77-kernel'
for p in files:
 if Path(p).parent==w:
  dump=subprocess.check_output(['llvm-objdump','--mattr=+v8.5a,+pauth,+lse,+rcpc,+crypto,+fp16fml,+fullfp16','-d',p],text=True)
  for bad in ('fadd','fsub','fmul','fdiv','scvtf','ucvtf'):
   assert '\t'+bad+'\t' not in dump
  print('checked',p,dump.count('<unknown>'))
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
k=out.read_bytes()
for key in (b'v77 missing swap=',b'v77 surface reuse waits=',b'v75 producer blocked',b'v75 hold swap=',b'dadascan_ack_probe_ms'):
 assert key in k,key
print(out,len(k),hashlib.sha256(k).hexdigest())
