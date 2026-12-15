from mod82 import *
import difflib
dts=(w/'mi-opensource/display/dsi-panel-o3-42-0d-0a-dsc-cmd.dtsi').read_text()
def prop(k):
 return int(re.search(re.escape(k)+r'\s*=\s*<(\d+)>',dts)[1])
lo,hi,boot=[prop(x) for x in ['qcom,mdss-dsi-bl-min-level','mi,mdss-fac-brightness-max-level','qcom,mdss-brightness-init-level']]
assert (lo,hi,boot)==(25,2731,307) and 'qcom,mdss-dsi-bl-inverted-dbv;' in dts
def patch(f,b,a):
 (w/(f+'.patch')).write_text(''.join(difflib.unified_diff(b.splitlines(True),a.splitlines(True),'a/'+f,'b/'+f)))
def sub(s,a,b):
 assert s.count(a)==1,a
 return s.replace(a,b)
fb0=(root/'dada-v80/MiniIOMobileFramebuffer.cpp').read_text()
fb=fb0
isle=(kk/'MiniFramebufferIsland.h').read_text()
isle=sub(isle,'H != FB_ISLAND_DISPLAY_HEIGHT)', '(H != FB_ISLAND_DISPLAY_HEIGHT && H != 2670u))')
(w/'MiniFramebufferIsland.h').write_text(isle)
patch('MiniFramebufferIsland.h',(root/'dada-v79/MiniFramebufferIsland.h').read_text(),isle)
fb=fb[:fb.index('/*\n * Xiaomi 15 resting')]+'''/* iPhone18,3 resting aperture in logical scanout coordinates, K90 35100f5 lineage. */
static TUNABLE(uint32_t, gFBIsland, "fb_island", 1);
'''+fb[fb.index('#define SWAP_QUEUE'):]
fb=fb[:fb.index('fb_island_shape_for_params(')]+'fb_island_shape_for_display(fWidth, fHeight, &shape) ||\n\t    '+fb[fb.index('!fb_island_box('):]
fb=sub(fb,'fb_island_row_zc(', 'fb_island_row(')
fb=sub(fb,'if (fIsland.h != 0 && s->pixels() != NULL &&','''if (fIsland.h != 0 && s->pixels() != NULL &&
			    s->info.height >= (uint32_t)(fIsland.y0 + fIsland.h) &&
			    s->info.width >= (uint32_t)(fIsland.x0 + fIsland.w) &&''')
dp0=(root/'dada-v79/hakios_dada_dpu.c').read_text()
dp=dp0+'''
/* INTF1 is DSI0 on dada. Match the Xiaomi O3 physical timing, never the logical canvas. */
bool dada_o3_scan_ready(void);
bool dada_o3_scan_ready(void) {
	return sc.ready && sc.intf == 1 && sc.panel_w == 1200 && sc.panel_h == 2670;
}
uint32_t dada_o3_frames(void);
uint32_t dada_o3_frames(void) {
	return dada_o3_scan_ready() ? dpu(INTF(sc.intf) + INTF_FRAME_COUNT) : 0;
}
'''
patch('hakios_dada_dpu.c',dp0,dp)
build('hakios_dada_dpu',dp)
bl0=(rm/'iokit/Kernel/MiniAppleARMBacklight.cpp').read_text()
bl=bl0.replace('nx789j_dyn_bl','dada_dyn_bl')
for k,vv in [('Min',lo),('Max',hi),('Default',boot)]:
 bl=re.sub('^#define kBLValue'+k+'.*$',f'#define kBLValue{k} {vv}u',bl,flags=re.M)
bl=bl.replace('16..3515 NX789J','25..2731 dada O3')
patch('MiniAppleARMBacklight.cpp',bl0,bl)
build('MiniAppleARMBacklight',bl,True)
d0=(kk/'MiniFramebufferDCS.inc').read_text()
d=d0.replace('annibale_tl','redwood_tl')
d=d.replace('extern uint32_t annibale_bl_trace;', 'static const uint32_t annibale_bl_trace = 0;\nstatic const uint32_t gFBIdleProbe = 0;')
for k,vv in [('DEFAULT',0),('PANEL_MIN',lo),('PANEL_MAX',hi),('TEST_LEVEL',boot)]:
 d=re.sub('^#define DCS_'+k+r'\s+.*$',f'#define DCS_{k} {vv}u',d,flags=re.M)
d=sub(d,'flip_rd(FLIP_INTF(1) + DSI_INTF_FRAME_COUNT)','dada_o3_frames()')
d=re.sub(r'flip_resume_probe_locked\("dcs-\w+", (?:true|false)\)','dada_o3_scan_ready()',d)
d=d.replace('extern "C" bool annibale_backlight_load(uint32_t *panel_v_out, uint32_t *millinits_out);','')
i=d.index('\tif (gDcs >= 4) {');j=d.index('\tIOLog("MiniIOMobileFramebuffer: dcs: %s',i)
d=d[:i]+'''	/* Keep boot brightness. Do not force the donor default or write on registration. */
	if (dcs.state == DCS_READY && boot >= DCS_PANEL_MIN && boot <= DCS_PANEL_MAX) {
		__atomic_store_n(&dcs.sent, boot, __ATOMIC_RELAXED);
	}
'''+d[j:]
d=d[:d.index("/*")]+"""/* Xiaomi 15 O3, K90 command transport. fb_dcs=1 observes, 4 enables the slider.
 * Keep boot DBV on attachment. No mixer fallback or automatic brightness changes.
 */
"""+d[d.index('#define DCS_DEFAULT'):]
d=d.replace('if (gDcs == 0) {','if ((gDcs != 1 && gDcs != 4) || !dada_o3_scan_ready()) {')

d=d.replace('static void\ndcs_start(void)','static void\ndcs_start(IOService *provider)')
d=d.replace('dcs.state = DCS_START;', 'if (gDcs == 4) { provider->retain(); dcsProvider = provider; }\n\tdcs.state = DCS_START;')
d=sub(d,'\t\tdcs_test();','''		dcs_test();
		if (dcsProvider != NULL) {
			IOService *provider = dcsProvider;
			dcsProvider = NULL;
			bool ready = dcs.state == DCS_READY;
			IOLockUnlock(dcs.lock);
			if (ready) MiniAppleARMBacklightStart(provider);
			provider->release();
			return;
		}''')
d='''static IOService *dcsProvider;
extern "C" vm_offset_t ml_io_map(vm_offset_t, vm_size_t);
extern "C" bool dada_o3_scan_ready(void);
extern "C" uint32_t dada_o3_frames(void);
void MiniAppleARMBacklightStart(IOService *);
'''+d+'''
/* K90 queues nonzero levels, while display power stays owned by dada. */
extern "C" uint32_t hakios_dada_panel_get_brightness(void) {
	return __atomic_load_n(&dcs.sent, __ATOMIC_RELAXED);
}
extern "C" bool hakios_dada_panel_set_brightness(uint32_t dbv) {
	return dada_o3_scan_ready() && MiniIOMobileFramebufferDCS(dbv);
}
extern "C" bool hakios_dada_panel_blank_dbv(void) {
	return MiniIOMobileFramebufferDCS(0);
}
extern "C" bool hakios_dada_panel_is_off(void) {
	return !dada_o3_scan_ready() || dcs.state == DCS_FAILED || dcs.state == DCS_OFF;
}
'''
(w/'MiniFramebufferDCS.inc').write_text(d)
patch('MiniFramebufferDCS.inc',d0,d)

idx=fb.index('static void\nsetNumber(')
fb=fb[:idx]+'#include "MiniFramebufferDCS.inc"\n\n'+fb[idx:]
fb=sub(fb,'\t\tpublishAccelerator(provider);','''		publishAccelerator(provider);
		dcs_start(provider);''')
patch('MiniIOMobileFramebuffer.cpp',fb0,fb)
build('MiniIOMobileFramebuffer',fb,True)
