from pathlib import Path
import difflib,shutil,subprocess,shlex,hashlib,runpy,json,re
from memory78 import memory
w=Path(__file__).resolve().parent
root=w.parent;base=root/'dada-v77'
v=runpy.run_path(str(root/'build-v71-kernel.py'))
cc=v['compile_unit'];cc.__globals__['WORK']=w
files=(base/'link.filelist').read_text().splitlines()
old=json.loads((base/'recovered-files.json').read_text())
for f in files:assert hashlib.sha256(Path(f).read_bytes()).hexdigest()==old[f],f
for name in ('hakios_cpu_idle.c','hakios_dada_cpu.c','hakios_dada_dpu.c','test77.py','bounds77.py','redwood_gpu_zpool.inc'):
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
for name in ['bcopy.s','bzero.s']:
 src='osfmk/arm64/'+name
 orig=(v['XNU_SRC']/src).read_text()
 s=memory(name,orig)
 build('osfmk/DEVELOPMENT/'+name[:-1]+'o',src)
s=orig=(root/'dada-v68/hakios_dada_gpu.c').read_text()
# Only one caller. It has just polled on entry, during the spin, or on the last wake.
# Do not invalidate the same fence cache line and issue dsb sy again immediately before arming.
change('''	if (ticket == 0 || dada_gpu_done(ticket)) {
		return true;
	}
	if (!hakios_dada_gpu_fence_irq_active() || timeout_us == 0) {''','''	/* gpuWaitLockFree already sampled the fence. Recheck after arming
	 * to cover an IRQ before registration. A wake alone never completes it. */
	if (ticket == 0) return true;
	if (!hakios_dada_gpu_fence_irq_active() || timeout_us == 0) {''')
# Scope the unrolling to the submission's explicit batch. Internal four-byte
# timestamp and fence operations should never run through a long-range loop.
change('''	flush_cache_range((vm_offset_t)start, size);''','''	vm_offset_t line = (vm_offset_t)start & ~(vm_offset_t)63;
	const vm_offset_t end = (vm_offset_t)start + size;
	/* Keep the small-range loop short. Advance by a full batch only
	 * when the entire 256 bytes are within the original line span. */
	if (size >= 256 && line < end) {
		do {
			__asm__ volatile ("dc civac, %0\\n\\tdc civac, %1\\n\\tdc civac, %2\\n\\tdc civac, %3"
			    : : "r"(line), "r"(line + 64), "r"(line + 128), "r"(line + 192) : "memory");
			line += 256;
		} while (end - line >= 256);
	}
	for (; line < end; line += 64) {
		__asm__ volatile ("dc civac, %0" : : "r"(line) : "memory");
	}''')
change('''	to_memory((vm_offset_t)word, sizeof(*word));
	finished = *word;''','''	/* The naturally aligned 32-bit mailbox fits in one cache line.
	 * Keep both the clean/invalidate and the completion barrier. */
	__asm__ volatile ("dc civac, %0\\n\\tdsb sy" : : "r"((vm_offset_t)word & ~(vm_offset_t)63) : "memory");
	finished = *word;''')
build('bsd/DEVELOPMENT/hakios_dada_gpu.o','bsd/dev/hakios_dada_gpu.c')
s=orig=(base/'RedwoodGPU.cpp').read_text()
change('''	if (busy && fLeftCount == GPU_LEFT) {
		busy = !gpuWait(b->fence, 1000);        /* (nowhere to keep it: this one is waited for) */
	}
	if (b->surface != NULL) unindexSurface(b);''','''	/* Reclaim completed entries before considering a blocking wait. */
	if (busy && fLeftCount == GPU_LEFT) reap(zbatch);
	if (b->surface != NULL) unindexSurface(b);
	struct gpu_buffer detached;
	if (busy && fLeftCount == GPU_LEFT) {
		/* gpuWait can drop gGPULock. Hand the old resources to this stack
		 * owner first. The handle may be reused while the lock is out. */
		detached = *b;
		b->memory = NULL;
		b->surface = NULL;
		b->map = NULL;
		fBufferCount--;
		fBufferBytes -= detached.size;
		b = &detached;
		busy = !gpuWait(b->fence, 1000);
	}''')
change('''			if (b->surface == NULL) {
				b->memory->retain();
			} else {
				b->surface->memory->retain();
			}''','''			/* The GPU may still write. A splash surface's memory owns only
			 * its metadata page. Preserve the actual mapping, backing and
			 * surface reference on this terminal timeout, as for fLeft
			 * entries at client close. Never recycle its display slot. */''')
change('''		if (b->map != NULL) {
			b->map->release();''','''		if (!busy && b->map != NULL) {
			b->map->release();''')
change('''		if (b->memory != NULL) {
			if (!busy && b->surface == NULL && gpuZeroPoolStage''','''		if (!busy && b->memory != NULL) {
			if (b->surface == NULL && gpuZeroPoolStage''')
change('''		if (b->surface != NULL) {
			MiniIOSurfaceDrop(b->surface);
		}
	}
	b->memory = NULL;''','''		if (!busy && b->surface != NULL) {
			MiniIOSurfaceDrop(b->surface);
		}
	}
	if (b == &detached) return;
	b->memory = NULL;''')
change('''	bool needTlbFlush = false;
	for (uint32_t i = 0; i < fLeftCount;) {''','''	bool needTlbFlush = false;
	uint32_t pending = 0;
	for (uint32_t i = 0; i < fLeftCount;) {''')
change('''		if (redwood_gpu_ready() && !redwood_gpu_done(left->fence)) {
			i++;''','''		/* Defer all buffers sharing a pending ticket to the next pass.
		 * Forget the sample on return. Never infer success from it. */
		if ((pending != 0 && pending == left->fence) ||
		    (redwood_gpu_ready() && !redwood_gpu_done(left->fence))) {
			pending = left->fence;
			i++;''')
change('''				place = place != NULL ? place : &fKept[i];''','''				if (!place) place = &fKept[i];
				/* Keep first-free ordering. No oldest candidate needed
				 * unless there is pressure on the byte or slot budget. */
				if (fKeptBytes + size <= GPU_KEPT_BYTES) break;''')
change('''	nanoseconds_to_absolutetime(GPU_KEPT_SECONDS * NSEC_PER_SEC, &old);
	for (uint32_t i = 0; i < GPU_KEPT; i++) {''','''	/* began predates the lock. Another thread may have returned a BO
	 * later. Unsigned subtraction must not evict that fresh entry. */
	nanoseconds_to_absolutetime(GPU_KEPT_SECONDS * NSEC_PER_SEC, &old);
	for (uint32_t i = 0; fKeptBytes != 0 && i < GPU_KEPT; i++) {''')
change('began - k->since > old','began > k->since && began - k->since > old')
build('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp')
s=orig=(base/'MiniIOMobileFramebuffer.cpp').read_text()
change('uint32_t        fScanPreempted, fScanRetried;', '''uint32_t        fScanPreempted, fScanRetried;
	uint32_t        fScanChangedBeforeKick, fScanChangedDuringKick;''')
# A queued single layer that changes during preparation must not fall through
# to the CPU fallback, which redirects the panel before drawing into it.
change('scanout(MiniIOSurface * s, const int32_t * src, const int32_t * dst)', 'scanout(MiniIOSurface * s, const int32_t * src, const int32_t * dst, bool *defer)',2)
change('''		uint64_t flipBegan = mach_absolute_time();
		if (fIsland.h''','''		const uint32_t prepared = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
		uint64_t flipBegan = mach_absolute_time();
		if (fIsland.h''')
change('''		if (!hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) {''','''		/* Never publish a surface acquired for a different draw. A new render
		 * after the CPU mask was applied may also have overwritten that mask.
		 * Leave the last complete frame live and wait for the producer's swap. */
		const uint32_t current = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
		*defer = current != prepared;
		if (*defer) ++fScanChangedBeforeKick;
		if (*defer || !hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) {''')
change('''		fScanCopying += mach_absolute_time() - flipBegan;''','''		if (__atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE) != prepared) ++fScanChangedDuringKick;
		fScanCopying += mach_absolute_time() - flipBegan;''')
change('''			scanned = scanout(fRetained[singleIdx].surface, fRetained[singleIdx].src, fRetained[singleIdx].dst);''','''			scanned = scanout(fRetained[singleIdx].surface, fRetained[singleIdx].src, fRetained[singleIdx].dst, &defer);
			if (defer) { IOLockUnlock(fLock); return; }''')
change('''			MiniIOSurface *candidate = fRetained''','''			bool defer = false;
			MiniIOSurface *candidate = fRetained''')
change('''		fStatPeakWait = 0;''','''		if (fScanChangedBeforeKick || fScanChangedDuringKick) {
			redwood_tl("v78 draw changed before=%u during=%u\\n",
			    fScanChangedBeforeKick, fScanChangedDuringKick);
			fScanChangedBeforeKick = fScanChangedDuringKick = 0;
		}
		fStatPeakWait = 0;''')
# Propagate an already validated stamp, rather than capture a new, unchecked one.
change('bool *defer)', 'bool *defer, uint32_t prepared)',2)
change('''		const uint32_t prepared = __atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE);
''','')
change('''			bool defer = false;''','''			bool defer = false;
			uint32_t prepared = 0;''')
change('''				if (latest != observed[singleIdx]''','''				prepared = latest;
				if (latest != observed[singleIdx]''')
change('fRetained[singleIdx].dst, &defer);','fRetained[singleIdx].dst, &defer, prepared);')
build('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/MiniIOMobileFramebuffer.cpp')
obj=v['XNU_OBJ'];libs=v['LIBS']
ls=w/'link.filelist';ls.write_text('\n'.join(files)+'\n')
out=w/'dada-v78-kernel'
for file in files:
 if Path(file).parent!=w:continue
 dump=subprocess.check_output(['llvm-objdump','--no-show-raw-insn','--mattr=+v8.5a,+pauth,+lse,+rcpc,+crypto,+fp16fml,+fullfp16','-d',file],text=True)
 (w/(Path(file).name+'.asm')).write_text(dump)
 assert not re.search(r'\b(?:fadd|fsub|fmul|fdiv|scvtf|ucvtf)\b',dump)
 if file.endswith(('bcopy.o','bzero.o')):assert not re.search(r'\b[vdq][0-9]+\b(?=[,\s])',dump)
 print('checked',Path(file).name,dump.count('<unknown>'))
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
for path in [base/'dada-v77-kernel',out]:
 text=subprocess.check_output(['llvm-nm','-n',path],text=True)
 (w/(path.name+'.nm')).write_text('\n'.join(l for l in text.splitlines() if l.split() and l.split()[-1] in ('_memcpy','_memmove','_bcopy','_ovbcopy','_secure_memset','_memset','___bzero','_bzero','_dada_gpu_done','_hakios_dada_gpu_wait_fence_irq','_dada_gpu_flush_cache_range')))
k=out.read_bytes()
assert b'v78 draw changed before=' in k and b'v77 surface reuse waits=' in k
h={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files+[str(out),str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a')]}
(w/'inputs78.json').write_text(json.dumps(h,indent=2))
print(out,len(k),h[str(out)])
