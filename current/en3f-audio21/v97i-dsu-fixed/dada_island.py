"""Apply the Dada aperture to each finished row before it reaches the live display."""
from hashlib import sha256
from pathlib import Path

from rebuild_display_kernel import replace_once


HERE = Path(__file__).resolve().parent
YUV_SHA = '210f61b4a3d915d214848b6283d43d045b5fc457d7ad28576df79d8be02f28bd'


def composite(source):
    # Multi-layer, video and single-covering-layer optimizations all converge
    # here. Only the rows touching the island need the cached compositor.
    for function in ('fbCompositeLayersRange', 'fbCompositeLayersStripe', 'fbCompositeLayersFrame'):
        start = source.index(function + '(')
        end = source.index(')\n{', start)
        source = source[:end] + ', const struct fb_island_mask *island' + source[end:]
    for limits in ('y0, y1', '0u, dstH'):
        anchor = f'fbCompositeLayersRange(dstBase, dstW, {limits}, dstRowBytes, rowBuf, layers, count);'
        source = replace_once(source, anchor, anchor[:-2] + ', island);')
    source = replace_once(source, 'fRowBytes, fCompRow, comp, ncomp);',
                          'fRowBytes, fCompRow, comp, ncomp, &fPanelIsland);')
    anchor = '\t\tunsigned activeOnRow = 0u;'
    return replace_once(source, anchor, '''		if ((uint32_t)(yi - island->y0) < (uint32_t)island->h) {
			fbCompositeRow(rowBuf, dstW, yi, layers, count);
			fb_island_row_zc(island, yi, rowBuf, false);
			fbStreamRowToPanel(dstBase + (size_t)y * dstRowBytes, rowBuf, dstW);
			continue;
		}
''' + anchor)


def framebuffer(source, folder, work):
    geometry = 'dada_display_geometry.h'
    (work / geometry).write_bytes((HERE / geometry).read_bytes())
    header = 'MiniFramebufferIsland.h'
    (work / header).write_text(replace_once(
        (folder / header).read_text(), '#define FB_ISLAND_TOP                   42      /* 14 pt */',
        f'#include "{geometry}"\n#define FB_ISLAND_TOP (DADA_SENSOR_TOP_PT * DADA_DISPLAY_SCALE)'))
    yuv = 'MiniFramebufferYuv.inc'
    data = (folder / yuv).read_bytes()
    if sha256(data).hexdigest() != YUV_SHA:
        raise ValueError('Unexpected framebuffer compositor revision')
    (work / yuv).write_text(composite(data.decode()))
    source = replace_once(source, 'job->comp_count, stripeIdx, stripeCount);',
                          'job->comp_count, stripeIdx, stripeCount, &fPanelIsland);')
    # Use each worker's existing composition scratch row for the single-layer
    # scaler. The panel can scan fBase while another worker is still drawing.
    for prefix in ('void drawRows', 'IOMobileFramebuffer::drawRows'):
        start = source.index(prefix + '(')
        end = source.index(')', start)
        source = source[:end] + ', uint32_t *maskedRow' + source[end:]
    source = replace_once(source, 'fb->drawRows(job, y0, y1, blend);',
                          'fb->drawRows(job, y0, y1, blend, fb->fHelperCompRow[index]);')
    source = source.replace(', fBlendRow);', ', fBlendRow, fCompRow);')
    anchor = '\tif (fThreads <= 1 || fDiff) {'
    source = replace_once(source, anchor, '''	if (fPanelIsland.h && job.scanout_mode == 0u) {
		for (unsigned i = 0; i + 1 < fThreads; ++i) {
			if (fHelperCompRow[i] == NULL) {
				drawRows(&job, py0, py1, fBlendRow, fCompRow);
				return false;
			}
		}
	}
''' + anchor)
    anchor = '\t\tto = (uint32_t *) (fBase + (size_t) y * fRowBytes);'
    source = replace_once(source, anchor, '''		uint32_t *panel = (uint32_t *)(void *)(fBase + (size_t)y * fRowBytes);
		bool masked = (uint32_t)(y - fPanelIsland.y0) < (uint32_t)fPanelIsland.h;
		to = masked ? maskedRow : panel;
		if (cx1 <= cx0) continue;
		auto finishRow = [&]() {
			if (!masked) return;
			fb_island_row_zc(&fPanelIsland, y, maskedRow, false);
			memcpy(panel + cx0, maskedRow + cx0, (size_t)(cx1 - cx0) * sizeof(uint32_t));
		};''')
    anchor = '(size_t) sx * 4, (size_t) sw * 4);'
    source = replace_once(source, anchor, anchor + '\n\t\t\tfinishRow();')
    source = replace_once(source, 'if (to[x] != value) {', 'if (panel[x] != value) {')
    anchor = '\t\t\t\tto[x] = from[fColumn[x]];\n\t\t\t}\n\t\t}'
    source = replace_once(source, anchor, anchor + '\n\t\tfinishRow();')
    start = source.index('\t\tif (fPanelIsland.h > 0 && fRowBytes >= fPanelWidth * 4u) {')
    end = source.index('\t\tif (fScan) {', start)
    return source[:start] + source[end:]
