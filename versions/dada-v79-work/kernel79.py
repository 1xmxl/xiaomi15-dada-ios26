from pathlib import Path
import difflib,shutil,subprocess,shlex,hashlib,runpy,json,re

w=Path(__file__).resolve().parent
root=w.parent;base=root/'dada-v78'
v=runpy.run_path(str(root/'build-v71-kernel.py'))
cc=v['compile_unit'];cc.__globals__['WORK']=w
files=(base/'link.filelist').read_text().splitlines()
old=json.loads((base/'inputs78.json').read_text())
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

orig=s=(w/'machine.orig').read_text()
start=s.index('2:\n    /* If len is less than 16 bytes')
end=s.index('    //Fallthrough if copy finishes here.',start)
# Keep the same access width, order, exception region and scratch regs as XNU.
# No loads past the end, including in the tag recovery variants of the macro.
def pairs(n):
 code=''
 for i in range(n):
  r='x3, x4' if i%2==0 else 'x5, x6'
  code+=f'    ldp     {r}, [\\src], #16\n    stp     {r}, [\\dst], #16\n'
 return code
def bytes_seq(n):
 code=''
 for j in range(n):
  reg='w4' if j%2 else 'w3'
  code+=f'    ldrb    {reg}, [\\src], #1\n    strb    {reg}, [\\dst], #1\n'
 return code
tail=r'''2:
    /* 0..255 bytes. Keep every access in forward order, in the same
     * recovery range and at the same width as the original copy. */
    cmp     \len, #4
    b.lo    8f
    cmp     \len, #32
    b.hs    5f
    tbz     \len, #4, 1f
4:
'''+pairs(1)+r'''    subs    \len, \len, #17
    b.lo    \end_label
    b.eq    9f
    cmp     \len, #3
    b.lo    7f
    add     \len, \len, #1
1:
    tbz     \len, #3, 6f
'''+bytes_seq(8)+r'''6:
0:
    tbz     \len, #2, 6f
'''+bytes_seq(4)+r'''6:
    tbz     \len, #1, 6f
'''+bytes_seq(2)+r'''6:
    tbz     \len, #0, \end_label
    b       9f
5:
    cmp     \len, #64
    b.lo    3f
5:
'''+pairs(4)+r'''    sub     \len, \len, #64
    cmp     \len, #64
    b.hs    5b
    cbz     \len, \end_label
    tbz     \len, #5, 2f
3:
'''+pairs(2)+r'''    sub     \len, \len, #32
    cbz     \len, \end_label
2:
    tbnz    \len, #4, 4b
    cmp     \len, #2
    b.lo    9f
    b.eq    2f
    tbnz    \len, #3, 1b
    tbnz    \len, #2, 0b
'''+bytes_seq(1)+r'''2:
'''+bytes_seq(2)+r'''    b       \end_label
7:
    /* 2 or 3 bytes left, biased by -1 above. */
'''+bytes_seq(2)+r'''    tbnz    \len, #0, \end_label
    b       9f
8:
    cbz     \len, \end_label
    tbz     \len, #1, 9f
'''+bytes_seq(2)+r'''    tbz     \len, #0, \end_label
9:
'''+bytes_seq(1)
s=s[:start]+tail+s[end:]
build('osfmk/DEVELOPMENT/machine_routines_asm.o','osfmk/arm64/machine_routines_asm.s')

orig=s=(base/'RedwoodGPU.cpp').read_text()
anchor='static uint32_t displayRechecks, displayRejected;'
change(anchor,r'''/* GPU submit holds gGPULock, then each named splash gate in ascending
 * order from before the doorbell through fence publication. A presenter
 * takes just one gate, never blocks, and only runs bounded mask + MMIO.
 * Allocation failure uses the already-held GPU mutex on both paths. */
static IOLock *gSplashGate[3];
static inline unsigned splashIndex(const MiniIOSurface *surface)
{
	return (unsigned)surface->splashSlot % 3u;
}
static inline void splashGates(uint32_t mask, bool enter)
{
	for (unsigned n = 0; n < 3; ++n) {
		unsigned i = enter ? n : 2u - n;
		if ((mask & (1u << i)) && gSplashGate[i]) {
			if (enter) IOLockLock(gSplashGate[i]);
			else IOLockUnlock(gSplashGate[i]);
		}
	}
}

IOLock *MiniIOSurfaceBeginPresent(MiniIOSurface *s, uint32_t prepared, bool *changed);
IOLock *
MiniIOSurfaceBeginPresent(MiniIOSurface *s, uint32_t prepared, bool *changed)
{
	IOLock *gate = gSplashGate[splashIndex(s)];
	if (gate == NULL) gate = gGPULock;
	*changed = false;
	if (!gate || !IOLockTryLock(gate)) return NULL;
	if (__atomic_load_n(&s->drawn, __ATOMIC_ACQUIRE) != prepared) {
		*changed = true;
		IOLockUnlock(gate);
		return NULL;
	}
	return gate;
}

'''+anchor)
change('\tgGPULock = IOLockAlloc();','\tgGPULock = IOLockAlloc();\n\tfor (unsigned i = 0; i < 3; ++i) gSplashGate[i] = IOLockAlloc();')
change('\tuint64_t began, nanos, again;', '''	uint64_t began, nanos, again;
	uint32_t splashMask = 0;
	bool validated = false;''')
change('if (gGPURingSyncMs != 0 && fSurfaceCount != 0 && dada_gpu_rings() &&\n\t    (ret = waitProducer', '''validated = gGPURingSyncMs != 0 && fSurfaceCount != 0 && dada_gpu_rings();
	if (validated && (ret = waitProducer''')
change('''		struct gpu_buffer * b = buffer(bos[i].handle);

		if (b == NULL) {
			bos[i].handle = 0;''','''		/* waitProducer succeeded only after a complete pass under the
		 * current lock, including revalidation on every reacquisition. */
		struct gpu_buffer * b = validated ? &fBuffers[bos[i].handle - 1] : buffer(bos[i].handle);

		if (b == NULL) {
			bos[i].handle = 0;''')
change('''		const bool host = (b->flags & GPU_BUFFER_HOST) != 0;
		const uint64_t bytes''','''		if (b->surface && b->surface->splashSlot >= 0)
			splashMask |= 1u << splashIndex(b->surface);
		const bool host = (b->flags & GPU_BUFFER_HOST) != 0;
		const uint64_t bytes''')
i=s.index('\tdada_gpu_next_ring(fYields ? 1 : 0);',s.index('RedwoodGPUUserClient::submit('))
s=s[:i]+'\tif (splashMask) splashGates(splashMask, true);\n'+s[i:]
change('''	reap();
	if (fSubmits++''','''	if (splashMask) splashGates(splashMask, false);
	reap();
	if (fSubmits++''')
# The retry submits a distinct fence, which must also be used for fairness.
change('\tfLastFence = request->fence != 0 ? request->fence : fLastFence;\n','')
change('\tif (gpu_log && request->fence != 0) {','\tif (request->fence) fLastFence = request->fence;\n\tif (gpu_log && request->fence != 0) {')
build('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp')
orig=s=(base/'hakios_dada_dpu.c').read_text()
idx=s.index('bool hakios_dada_scanout_present_slot(')
pos=s.index('if (!await_scanout_flush(20000)) return false;',idx)
s=s[:pos]+s[pos:].replace('if (!await_scanout_flush(20000)) return false;','/* The presenter drained the prior latch before taking the gate. */\n\tif (sc.pending) return false;',1)
a=s.index('\tif (sc.zc_shows % 600',idx)
b=s.index('\treturn true;',a)
s=s[:a]+'''	return true;
}

void hakios_dada_scanout_report_slot(void);
void hakios_dada_scanout_report_slot(void)
{
'''+s[a:b]+s[b+len('\treturn true;\n'):]
build('bsd/DEVELOPMENT/hakios_dada_dpu.o','bsd/dev/hakios_dada_dpu.c')

orig=s=(base/'MiniIOMobileFramebuffer.cpp').read_text()
change('#include "MiniFramebufferIsland.h"','''#include "MiniFramebufferIsland.h"

IOLock *MiniIOSurfaceBeginPresent(MiniIOSurface *, uint32_t, bool *);
extern "C" void hakios_dada_scanout_report_slot(void);''')
change('\tunsigned        fSwapFirst, fSwapsWaiting;','''	unsigned        fSwapFirst, fSwapsWaiting;
	uint32_t        fEnqueuedDraw[SWAP_QUEUE][SWAP_LAYERS];
	uint32_t        fGateBusy, fSuperseded, fKickFailed;
	bool superseded(unsigned layer, MiniIOSurface *s, uint32_t now, uint32_t last);''')
change('''			MiniIOSurfaceSetKernelUse(fSwapSurfaces[slot][layer], 1);''','''			MiniIOSurfaceSetKernelUse(fSwapSurfaces[slot][layer], 1);
			fEnqueuedDraw[slot][layer] = __atomic_load_n(&fSwapSurfaces[slot][layer]->drawn, __ATOMIC_ACQUIRE);''')
change('''		fScanDeferred = NULL;
	}
	return true;''','''		fScanDeferred = NULL;
	}
	/* The first flip or a repeat can have a pending latch and no old
	 * reference. Never sleep for that latch inside the splash gate. */
	return !hakios_dada_scanout_pending() || hakios_dada_scanout_wait_latch(20000);''')
a=s.index('\t\tif (fIsland.h',s.index('IOMobileFramebuffer::scanout('))
b=s.index('\t\tMiniIOSurface * held',a)
mask=s[a:b]
s=s[:a]+s[b:]
a=s.index('\t\t/* Never publish a surface')
b=s.index('\t\t\tif (held != NULL)',a)
end=s.index('\t\tfScanCopying +=',b)
s=s[:a]+'''		/* Serialize with submit from before its doorbell to publication
		 * of its fence. Never sleep for a GPU fence or latch under this gate. */
		bool changed = false, kicked = false;
		IOLock *gate = MiniIOSurfaceBeginPresent(s, prepared, &changed);
		if (gate) {
'''+''.join('\t'+line for line in mask.splitlines(True))+'''			kicked = hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height);
			IOLockUnlock(gate);
			if (kicked) hakios_dada_scanout_report_slot();
			else ++fKickFailed;
		} else if (changed) ++fScanChangedBeforeKick;
		else ++fGateBusy;
		*defer = !kicked;
		if (!kicked) {
'''+s[b:s.index('\t\tif (__atomic_load_n(&s->drawn',b)]+s[end:]
change('fScanChangedBeforeKick, fScanChangedDuringKick;', 'fScanChangedBeforeKick;')
a=s.index('\t\tif (fScanChangedBeforeKick ||')
b=s.index('\t\tfStatPeakWait = 0;',a)
s=s[:a]+r'''		if (fScanChangedBeforeKick || fGateBusy || fSuperseded || fKickFailed) {
			redwood_tl("v79 scan changed=%u busy=%u replaced=%u failed=%u\n",
			    fScanChangedBeforeKick, fGateBusy, fSuperseded, fKickFailed);
			fScanChangedBeforeKick = fGateBusy = fSuperseded = fKickFailed = 0;
		}
'''+s[b:]
anchor='void\nIOMobileFramebuffer::show(const uint8_t * swap, MiniIOSurface ** surfaces)'
change(anchor,'''/* Fence numbers include reads. Never use their numeric order to compare
 * different surfaces. Only omit an ambiguous single-layer update if the
 * next queue entry already replaces it with a complete, distinct frame.
 * The presenter owns the head until show returns. */
bool
IOMobileFramebuffer::superseded(unsigned layer, MiniIOSurface *s, uint32_t now, uint32_t last)
{
	const uint32_t queued = fEnqueuedDraw[fSwapFirst][layer];
	if (!now || !queued || (now != last && (queued == now || queued == last))) return false;
	if (!IOLockTryLock(fSwapLock)) return false;
	bool skip = false;
	if (fSwapsWaiting > 1) {
		const unsigned n = (fSwapFirst + 1) % SWAP_QUEUE;
		const uint8_t *next = fSwap[n];
		MiniIOSurface *other = fSwapSurfaces[n][layer];
		int32_t d[4];
		memcpy(d, next + SWAP_DEST(layer), sizeof(d));
		if (other && other != s && other->splashSlot >= 0 &&
		    other->info.width == fWidth && other->info.height == fHeight &&
		    other->info.bytesPerElement == 4 && other->info.planeCount == 0 &&
		    swapWord(next, SWAP_LAYERS_SET) == (1u << layer) &&
		    swapWord(next, SWAP_LAYERS_CLEARED) == 0 &&
		    !d[0] && !d[1] && ((!d[2] && !d[3]) ||
		    ((uint32_t)d[2] == fWidth && (uint32_t)d[3] == fHeight))) {
			const uint32_t ticket = __atomic_load_n(&other->drawn, __ATOMIC_ACQUIRE);
			skip = ticket && ticket == fEnqueuedDraw[n][layer];
			for (unsigned i = 0; i < SHOWN_SLOTS; ++i)
				if (fShown[i].sid == other->sid && fShown[i].drawn == ticket) skip = false;
		}
	}
	IOLockUnlock(fSwapLock);
	return skip;
}

'''+anchor)
change('\tuint32_t observed[SWAP_LAYERS] =', '\tuint32_t previousDraw[SWAP_LAYERS] = {};\n\tuint32_t observed[SWAP_LAYERS] =')
a=s.index('\t\tif (slot == SHOWN_SLOTS) {',s.index(anchor))
b=s.index('\n\t}',a)
s=s[:a]+'''		if (slot < SHOWN_SLOTS) previousDraw[layer] = fShown[slot].drawn;'''+s[b:]
change('''				prepared = latest;
				if (latest !=''','''				prepared = latest;
				if (candidate == surfaces[singleIdx] && candidate->splashSlot >= 0 &&
				    set == (1u << singleIdx) && !cleared &&
				    superseded(singleIdx, candidate, latest, previousDraw[singleIdx])) {
					++fSuperseded;
					IOLockUnlock(fLock);
					return;
				}
				if (latest !=''')
change('''			if (defer) { IOLockUnlock(fLock); return; }''','''			if (defer) { IOLockUnlock(fLock); return; }
			if (scanned && candidate == surfaces[singleIdx]) observed[singleIdx] = prepared;''')
change('''	drawn = mach_absolute_time();
	if (recorded != NULL)''','''	/* An aborted swap must not poison the next freshness check. Only
	 * record a ticket after a successful presentation, never at enqueue. */
	for (unsigned layer = 0; layer < SWAP_LAYERS; ++layer) {
		MiniIOSurface *s = surfaces[layer];
		if (!s || s != fRetained[layer].surface) continue;
		unsigned slot = 0;
		while (slot < SHOWN_SLOTS && fShown[slot].sid != s->sid) ++slot;
		if (slot == SHOWN_SLOTS) {
			slot = fShownNext++ % SHOWN_SLOTS;
			fShown[slot].sid = s->sid;
			fShown[slot].staleStreak = 0;
		}
		fShown[slot].drawn = observed[layer];
	}
	drawn = mach_absolute_time();
	if (recorded != NULL)''')
build('iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo','iokit/Kernel/MiniIOMobileFramebuffer.cpp')

obj=v['XNU_OBJ'];libs=v['LIBS']
ls=w/'link.filelist';ls.write_text('\n'.join(files)+'\n')
out=w/'dada-v79-kernel'
for file in files:
 if Path(file).parent!=w:continue
 dump=subprocess.check_output(['llvm-objdump','--no-show-raw-insn','--mattr=+v8.5a,+pauth,+lse,+rcpc,+crypto,+fp16fml,+fullfp16','-d',file],text=True)
 (w/(Path(file).name+'.asm')).write_text(dump)
 assert not re.search(r'\b(?:fadd|fsub|fmul|fdiv|scvtf|ucvtf)\b',dump)
 if file.endswith(('bcopy.o','bzero.o')):assert not re.search(r'\b[vdq][0-9]+\b(?=[,\s])',dump)
 print('checked',Path(file).name,dump.count('<unknown>'))
flags=shlex.split((obj/'.LDFLAGS').read_text().strip('\0\n'))
subprocess.run([*flags,f'-Wl,-filelist,{ls}',str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a'),'-o',str(out)],cwd=obj,check=True)
for path in [base/'dada-v78-kernel',out]:
 text=subprocess.check_output(['llvm-nm','-n',path],text=True)
 (w/(path.name+'.nm')).write_text('\n'.join(l for l in text.splitlines() if l.split() and l.split()[-1] in ('__bcopyin','__bcopyout','_copyin','_copyout','_memcpy','_memmove','_bcopy','_ovbcopy','_secure_memset','_memset','___bzero','_bzero','_dada_gpu_done','_hakios_dada_gpu_wait_fence_irq','_dada_gpu_flush_cache_range')))
k=out.read_bytes()
assert b'v79 scan changed=' in k and b'v77 surface reuse waits=' in k
h={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files+[str(out),str(libs/'ios26-firehose.a'),str(libs/'ios26-pthread.a')]}
(w/'inputs79.json').write_text(json.dumps(h,indent=2))
print(out,len(k),h[str(out)])

