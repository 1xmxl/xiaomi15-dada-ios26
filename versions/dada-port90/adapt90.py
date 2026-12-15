from pathlib import Path
p=Path('build90.py')
s=p.read_text()
i=s.index('assert \'return;')
s=s[:i]+r"""y=y.replace('struct fb_comp_layer * L = &comp[ncomp];','''if (px1 <= 0 || py1 <= 0 || px0 >= (int32_t)fPanelWidth || py0 >= (int32_t)fPanelHeight) {
			--activeCount; /* fully clipped during a transition */
			continue;
		}
		struct fb_comp_layer * L = &comp[ncomp];''').replace('if (ncomp != activeCount ||','if (ncomp == 0 || ncomp != activeCount ||')
y=y.replace('if (activeCount == 1u && singleIdx >= 0 && surfaces[singleIdx] != NULL &&','''if (activeCount == 1u && singleIdx >= 0 && surfaces[singleIdx] != NULL &&
	    surfaces[singleIdx]->kpixels != NULL &&''')
""" +s[i:]
i=s.index('diff(name,f0,f)')
s=s[:i]+r"""# Match the same logical mask to both physical scanout targets.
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
""" +s[i:]
p.write_text(s)

