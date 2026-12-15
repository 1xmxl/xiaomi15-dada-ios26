from pathlib import Path
s=Path('../dada-port85/build85.py').read_text()
exec(s[:s.index('hdr=')])
exec(s[s.index('def link('):s.index("link('display'")].replace("target=='cell'","target=='joined'").replace("+'85-kernel'","+'92-kernel'").replace("if f.name not in names","if f.name.removeprefix('port85-') not in names"))
prev=root/'dada-port90'
rm=root/'dada-port86/rm/patches/xnu-12377'
base=list(map(Path,(prev/'joined.filelist').read_text().splitlines()))
old=json.loads((prev/'joined.json').read_bytes())
for f in base:assert hashlib.sha256(f.read_bytes()).hexdigest()==old[str(f)],f
d=(prev/'donor-ufs.c').read_text().splitlines(True)
u0=(prev/'redwood_ufs.c').read_text()
point='static volatile struct loader_block *ufs_page;'
u=u0.replace(point,''.join(d[67:75])+point)
before='ufs_page->ask.request = seq;\n\t__asm__ volatile ("dmb sy" ::: "memory");'
assert u.count(before)==1
u=u.replace(before,r'''ufs_page->ask.request = seq;
	__asm__ volatile ("dsb sy\nsev" ::: "memory");
	if (redwood_ufs_core0_is_suspended()) {
		ufs_signal_core0_sgi2();
	}''').replace('if (++waited_ms > UFS_TIMEOUT_MS) {','''if (++waited_ms == 5 && core0_has_idle_mailbox() &&
		    ufs_page->loader_native.core0_idle_mode != 0u && ufs_page->answer.answered != seq) {
			ufs_signal_core0_sgi2();
		}
		if (waited_ms > UFS_TIMEOUT_MS) {''')
assert u.count('ufs_signal_core0_sgi2();')==2
diff('redwood_ufs.c',u0,u)
ufs=Path(cc(('bsd/DEVELOPMENT/redwood_ufs.o','bsd/dev/redwood_ufs.c',u,[]))[1])
for name in ['MiniFramebufferIsland.h','MiniFramebufferDCS.inc','MiniFramebufferYuv.inc']:
 Path(name).write_bytes((prev/name).read_bytes())
name='MiniIOMobileFramebuffer.cpp'
f0=f=(prev/name).read_text()
def sub(x,y):
 global f
 assert f.count(x)==1,x
 f=f.replace(x,y)
sub('static TUNABLE(uint32_t, gParallelScanout,','static TUNABLE(uint32_t, gScanOverlapInv, "fb_scan_overlap_inv", 1);\nstatic TUNABLE(uint32_t, gParallelScanout,')
# RedMagic W34 overlaps the next source invalidate with the prior latch. Use existing Xiaomi row workers.
sub('if (job->scanout != NULL) {','if (job->scanout != NULL || job->scanout_mode == 1u) {')
i=f.index('\t\t/* Scanout slices start')
j=f.index('\t\tif (ScanoutRowHistory *history',i)
sub(f[i:j],'\t\tif (job->scanout_mode != 2u) {\n'+''.join('\t'+line for line in f[i:j].splitlines(True))+'\t\t}\n\t\tif (job->scanout_mode == 1u) return;\n')
sub('if (!drainScanRetire()) return -1;\n\tif ((buffer =', '''bool preInvalidated = false;
	if (s->kpixels == NULL || s->info.bytesPerRow < fWidth * 4u ||
	    (uint64_t)s->info.offset + (uint64_t)s->info.bytesPerRow * s->info.height > s->info.allocSize) return 0;
	if (gScanOverlapInv && gParallelScanout && fThreads > 1 &&
	    !(s->info.bytesPerRow & 63) && !((uintptr_t)s->pixels() & 63) && hakios_dada_scanout_pending()) {
		RowJob inv = {};
		inv.scanout_mode = 1u;
		inv.pixels = s->pixels();
		inv.stride = s->info.bytesPerRow;
		inv.py1 = (int32_t)s->info.height;
		runRows(inv);
		preInvalidated = true;
	}
	if (!drainScanRetire()) return -1;
	if ((buffer =''')
sub('job.scanout = buffer;', 'job.scanout = buffer;\n\t\tjob.scanout_mode = preInvalidated ? 2u : 0u;')
# A buffer may be loaned to a zero-copy IOSurface. Never use its previous row hashes after a slot flip.
sub('fScanZcShown++;','for (auto &slot : gScanoutRows) slot.height = 0;\n\t\tfScanZcShown++;')
sub('if (!hakios_dada_scanout_show(s->info.bytesPerRow, s->info.width, s->info.height)) {','''if (fIsland.h > 0) {
		for (int32_t y = fIsland.y0; y < fIsland.y0 + fIsland.h; ++y) {
			fb_island_row_zc(&fIsland, y, (uint32_t *)(void *)(buffer + (size_t)y * s->info.bytesPerRow),
			    s->info.pixelFormat == 0x6c313072u);
		}
		__asm__ volatile ("dsb sy" ::: "memory");
	}
	if (!hakios_dada_scanout_show(s->info.bytesPerRow, s->info.width, s->info.height)) {''')
# Recopy masked rows for repeat frames so their antialiasing is never multiplied twice.
sub('if (!job->scanoutRowsKnown', 'if ((row >= fIsland.y0 && row < fIsland.y0 + fIsland.h) || !job->scanoutRowsKnown')
diff(name,f0,f)
fb=unit(name,f)
link('joined',[ufs,fb])

