from pathlib import Path
import sys,os,json,re,struct,runpy
w=Path('F:/dada-v78-work');p=w.parent/'dada-v75-work';v=w.parent/'dada-v76-work';old=w.parent/'dada-v74-work';L=next(v.glob('logs-v76-*'));out=w.parent/'dada-v77-out'
sys.path.insert(0,str(p))
b77=w.parent/'dada-v77-work'

s=(w/'baseline/v78a-kernel78.py').read_text()
a=s.index('	if (line >= end) return;')
b=s.index('		__asm__ volatile ("dc civac, %0" :',a)
u=s[s.index('		__asm__ volatile ("dc civac, %0\\\\n',a):s.index('	}\n	for (; count;',a)]
s=s[:a]+'''	/* Keep the small-range loop short. Advance by a full batch only
	 * when the entire 256 bytes are within the original line span. */
	if (size >= 256 && line < end) {
		do {
'''+''.join('	'+q+'\n' for q in u.splitlines())+'''			line += 256;
		} while (end - line >= 256);
	}
	for (; line < end; line += 64) {
'''+s[b:]
i=s.index("s=orig=(base/'MiniIOMobileFramebuffer.cpp')")
s=s[:i]+"""s=orig=(base/'RedwoodGPU.cpp').read_text()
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
"""+s[i:]
(w/'kernel78.py').write_text(s)
