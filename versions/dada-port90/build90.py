from pathlib import Path
prev=Path('../dada-port89')
s=(prev/'build89.py').read_text()
exec(s[:s.index('cpu0=')].replace('89-kernel','90-kernel').replace("root/'dada-port88/","root/'dada-port89/"))
for n in ['MiniFramebufferIsland.h','MiniFramebufferDCS.inc']:Path(n).write_bytes((prev/n).read_bytes())
name='MiniIOMobileFramebuffer.cpp'
f0=f=(prev/name).read_text()
a=Path('../dada-port88/donor-fb.cpp').read_text()
def lines(i,j):return ''.join(a.splitlines(True)[i-1:j])
def sub(x,y):
 global f
 assert f.count(x)==1,x
 f=f.replace(x,y)
def part(txt,x,y):
 i=txt.index(x)
 return txt[i:txt.index(y,i)]
def before(x,y):sub(x,y+x)
before('struct RowJob;', 'struct fb_comp_layer;\n')
before('static inline bool\nfb_should_wait_stale_w33',lines(493,530)+lines(537,545))
before('\tvoid drawLayer(',lines(657,664)+lines(687,688).replace('void showLayers','bool showLayers')+lines(690,690))
before('\tfDiff = gDiff',lines(1033,1036)+'\tif (fCompRow == NULL || fColumn == NULL || fColumnWeight == NULL) return false;\n')
sub('struct RowJob {','''struct RowJob {
	uint8_t scanout_mode;
	const struct fb_comp_layer *comp_layers;
	uint32_t comp_count;''')
sub('\tRowJob job;', '\tRowJob job = {};')
body=part(f,'\t\t/* share index + 1','\t\tIOLockLock(fb->fHelperLock);')
sub(body,'''		if (job->scanout_mode == 3u) {
			fb->compositeRows(job, index + 1u, fb->fThreads, fb->fHelperCompRow[index]);
		} else {
'''+''.join('\t'+l for l in body.splitlines(True))+'\t\t}\n')
surface=Path('donor-MiniIOSurface.cpp').read_text()
flush=part(surface,'static void\nsurfaceMemoryWriteBack(const void * from, vm_size_t bytes)\n{','static void\nsurfaceMemoryZeroAndWriteBack').replace('\nvoid\nMiniIOSurfaceFlushPixels','\nstatic void\nMiniIOSurfaceFlushPixels')
before('static inline uint32_t\nfb_stale_wait_budget_ms',flush+lines(2313,2324)+'\n')
y0=y=Path('donor-MiniFramebufferYuv.inc').read_text()
y=y.replace('void\nIOMobileFramebuffer::showLayers','bool\nIOMobileFramebuffer::showLayers')
y=y.replace('\t\treturn;\n\t}\n\n\t/* Fast path:', '\t\treturn (set & 0xfu) && fGraphics;\n\t}\n\n\t/* Fast path:')
y=y.replace('*recordedOut = s;\n\t\treturn;','*recordedOut = s;\n\t\treturn true;')
y=y.replace('if (ncomp == 0 || fCompRow == NULL) {\n\t\treturn;', 'if (ncomp != activeCount || fCompRow == NULL) {\n\t\treturn false;')
y=y.replace('\n}\n\n#endif /* !MINI_FB_YUV_HOST_TEST */','\n\treturn true;\n}\n\n#endif /* !MINI_FB_YUV_HOST_TEST */')
y=y.replace('(int64_t) (dx + dw)', '((int64_t) dx + dw)').replace('(int64_t) (dy + dh)', '((int64_t) dy + dh)')
y=y.replace('struct fb_comp_layer * L = &comp[ncomp];','''if (px1 <= 0 || py1 <= 0 || px0 >= (int32_t)fPanelWidth || py0 >= (int32_t)fPanelHeight) {
			--activeCount; /* fully clipped during a transition */
			continue;
		}
		struct fb_comp_layer * L = &comp[ncomp];''').replace('if (ncomp != activeCount ||','if (ncomp == 0 || ncomp != activeCount ||')
y=y.replace('if (activeCount == 1u && singleIdx >= 0 && surfaces[singleIdx] != NULL &&','''if (activeCount == 1u && singleIdx >= 0 && surfaces[singleIdx] != NULL &&
	    surfaces[singleIdx]->kpixels != NULL &&''')
assert 'return;' not in y[y.index('IOMobileFramebuffer::showLayers'):]
Path('MiniFramebufferYuv.inc').write_text(y)
diff('MiniFramebufferYuv.inc',y0,y)
piece=part(f0,'\tint singleIdx = -1;\n\tunsigned activeCount', '\tdrawn = mach_absolute_time();')
sub(piece,'''	uint32_t ids[SWAP_LAYERS];
	bool has[SWAP_LAYERS];
	for (unsigned l = 0; l < SWAP_LAYERS; ++l) {
		ids[l] = swapWord(swap, SWAP_SURFACE(l));
		has[l] = surfaces[l] != NULL;
		if (ids[l] != 0 && !has[l]) {
			IOLockUnlock(fLock);
			return;
		}
	}
	const int singleIdx = fb_find_single_active_layer_w33(ids, has);
	bool scanned = false;
	if (fScan && singleIdx >= 0) {
		MiniIOSurface *s = surfaces[singleIdx];
		int32_t src[4], dst[4];
		memcpy(src, swap + SWAP_SOURCE(singleIdx), sizeof(src));
		memcpy(dst, swap + SWAP_DEST(singleIdx), sizeof(dst));
		if (fb_rect_is_fullscreen_w33(src, dst, s->info.width, s->info.height, fWidth, fHeight)) {
			scanned = scanout(s, src, dst, swapWord(swap, SWAP_ID), pending);
		}
	}
	if (scanned) {
		layers = 1u << singleIdx;
		recorded = surfaces[singleIdx];
		bzero(fFlushed, sizeof(fFlushed));
	} else {
		if (fScan && (!drainScanRetire() || !hakios_dada_scanout_wait_latch(12000))) {
			IOLockUnlock(fLock);
			return;
		}
		if (fScan && fb_log_cpu_copy_w29(fScanCopied++, gFBTrace)) {
			IOLog("MiniIOMobileFramebuffer: swap %u is copied by the CPU (surfaces %u %u %u %u)\\n",
			    swapWord(swap, SWAP_ID), ids[0], ids[1], ids[2], ids[3]);
		}
		/* Each referenced surface passed MiniIOSurfaceDrawn above. */
		fLayerDrawnOkMask = 0u;
		for (unsigned l = 0; l < SWAP_LAYERS; ++l) if (has[l]) fLayerDrawnOkMask |= 1u << l;
		if (!showLayers(swap, surfaces, set | cleared, report, &layers, &recorded)) {
			IOLockUnlock(fLock);
			return;
		}
		if (fScan) {
			__asm__ volatile ("dsb sy" ::: "memory");
			if (!hakios_dada_scanout_panel()) {
				IOLockUnlock(fLock);
				return;
			}
			if (fScanLiveSurface != NULL) {
				MiniIOSurfaceSetKernelUse(fScanLiveSurface, -1);
				MiniIOSurfaceDrop(fScanLiveSurface);
				fScanLiveSurface = NULL;
			}
		}
	}
''')
# Match the same logical mask to both physical scanout targets.
sub('struct fb_island_mask fIsland;', 'struct fb_island_mask fIsland, fPanelIsland;')
before('\tbzero(&fIsland, sizeof(fIsland));','\tbzero(&fPanelIsland, sizeof(fPanelIsland));\n')
before('\tIOLog("MiniIOMobileFramebuffer: resting Dynamic Island', '''	if (fb_island_box(&shape, fWidth, fHeight, fPanelWidth, fPanelHeight, &x0, &y0, &w, &h)) {
		uint64_t *panelStore = IONew(uint64_t, (fb_island_bytes(w, h) + 7u) / 8u);
		if (panelStore != NULL) {
			fb_island_build(&fPanelIsland, &shape, fWidth, fHeight, fPanelWidth, fPanelHeight,
			    x0, y0, w, h, (uint8_t *)(void *)panelStore);
		}
	}
''')
before('\t\tif (fScan) {\n\t\t\t__asm__ volatile ("dsb sy"', '''		if (fPanelIsland.h > 0 && fRowBytes >= fPanelWidth * 4u) {
			for (int32_t y = fPanelIsland.y0; y < fPanelIsland.y0 + fPanelIsland.h; ++y) {
				fb_island_row_zc(&fPanelIsland, y, (uint32_t *)(void *)(fBase + (size_t)y * fRowBytes), false);
			}
		}
''')
exec(Path('more90.py').read_text())
exec(Path('pipeline90.py').read_text())
diff(name,f0,f)
fb=unit(name,f)
link('merged',[fb,surf])




