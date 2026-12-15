from pathlib import Path as P
exec('\n'.join(P('../dada-port92/build92.py').read_text().splitlines()[:9]).replace('92-kernel','93-kernel').replace("prev=root/'dada-port90'","prev=root/'dada-port92'"))
def change(s,a,b,n=1):
 assert s.count(a)==n,(a,s.count(a))
 return s.replace(a,b)
d0=P('../dada-port85/hakios_dada_dpu.c').read_text()
donor=(rm/'added/bsd/dev/hakios_dada_dpu.c').read_text()
selector=donor[donor.index('static inline int\ndada_dpu_zc_select_slot'):donor.index('/* ---- End pure 3-slot')]
d=change(d0,'uint32_t boot_fb_pa, zc_slots, zc_claimed;','''uint32_t boot_fb_pa, zc_slots, zc_claimed;
	uint32_t display_owned, after_latch; /* display thread, pending flips retired before reuse */
	int copy_next;''')
pos=d.index('/* A timeout never')
d=d[:pos]+selector+'''
/* A single ownership word serializes IOSurface claims with display reservations.
 * A bit is removed only by its owner, never on a timeout. */
#define DADA_BOOT_BIT (1u << 2)
static bool
dada_hold_display(uint32_t bit)
{
	if ((sc.display_owned & bit) != 0u) return true;
	uint32_t cur = __atomic_load_n(&sc.zc_claimed, __ATOMIC_ACQUIRE);
	while ((cur & bit) == 0u) {
		if (__atomic_compare_exchange_n(&sc.zc_claimed, &cur, cur | bit, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
			sc.display_owned |= bit;
			return true;
		}
	}
	return false;
}
static void
dada_drop_display_except(uint32_t keep)
{
	uint32_t drop = sc.display_owned & ~keep;
	sc.display_owned &= keep;
	if (drop) __atomic_fetch_and(&sc.zc_claimed, ~drop, __ATOMIC_RELEASE);
}
bool hakios_dada_scanout_hold_panel(void);
bool
hakios_dada_scanout_hold_panel(void)
{
	return sc.zc_slots < 3u || dada_hold_display(DADA_BOOT_BIT);
}
''' +d[pos:]
d=change(d,'sc.pending = false;', '''dada_drop_display_except(sc.after_latch);
	__atomic_store_n(&sc.pending, false, __ATOMIC_RELEASE);''')
d=d.replace('if (!sc.pending)', 'if (!__atomic_load_n(&sc.pending, __ATOMIC_ACQUIRE))').replace('return sc.ready && sc.pending;', 'return sc.ready && __atomic_load_n(&sc.pending, __ATOMIC_ACQUIRE);')
d=d.replace('sc.on_panel = true;', '__atomic_store_n(&sc.on_panel, true, __ATOMIC_RELEASE);').replace('sc.on_panel = false;', '__atomic_store_n(&sc.on_panel, false, __ATOMIC_RELEASE);')
d=change(d,'sc.ready = true;', '''sc.copy_next = -1;
	if (sc.zc_slots == 3u && !hakios_dada_scanout_hold_panel()) return -1;
	sc.after_latch = sc.display_owned;
	sc.ready = true;''')
i=d.index('\tint next = sc.shown');j=d.index('\n}',i)
d=d[:i]+'''	if (!sc.ready || !bytes || bytes > sc.buffer_bytes || !await_scanout_flush(40000)) return NULL;
	int next = sc.shown == 0 ? 1 : 0;
	if (!dada_hold_display(1u << next)) {
		next ^= 1;
		if (next == sc.shown || !dada_hold_display(1u << next)) return NULL;
	}
	sc.copy_next = next;
	return sc.buffer[next];'''+d[j:]
i=d.index('\t\tuint32_t limit = sc.zc_slots');j=d.index('\t\tif (slot < 0)',i)
d=d[:i]+'''		int slot = dada_dpu_zc_select_slot(cur, sc.zc_slots, __atomic_load_n(&sc.on_panel, __ATOMIC_ACQUIRE));
'''+d[j:]
d=change(d,'sc.shows++; sc.zc_shows++; sc.pending = true;', '''sc.shows++; sc.zc_shows++;
	sc.after_latch = 0; /* IOSurface lifetime holds the slot through the flip. */
	__atomic_store_n(&sc.pending, true, __ATOMIC_RELEASE);''')
d=change(d,'int next = sc.shown == 0 ? 1 : 0;\n\n\tif (!sc.ready || cx < 0 || !await_scanout_flush(20000)) {','''int next = sc.copy_next;
	sc.copy_next = -1;
	if (next < 0 || next >= BUFFERS_COPY) return false;
	if (!sc.ready || cx < 0 || !await_scanout_flush(20000)) {
		dada_drop_display_except(sc.after_latch);''')
d=change(d,'sc.pending = true;\n\tif (!scan_async)', '''sc.after_latch = 1u << next;
	__atomic_store_n(&sc.pending, true, __ATOMIC_RELEASE);
	if (!scan_async)''')
d=change(d,'if (!sc.on_panel) {\n\t\tpipes_to_panel();','''if (!sc.on_panel) {
		if (!hakios_dada_scanout_hold_panel()) return false;
		pipes_to_panel();''')
d=change(d,'sc.pending = true;','''sc.after_latch = DADA_BOOT_BIT;
		__atomic_store_n(&sc.pending, true, __ATOMIC_RELEASE);''')
d=change(d,'\t{\n\t\tint32_t cx = ((int32_t)sc.w','''	if (sc.buffer_pa[sc.shown] == sc.boot_fb_pa || !hakios_dada_scanout_hold_panel()) {
		say("boot framebuffer belongs to a live surface, keeping latched frame\\n");
		return;
	}
	{
		int32_t cx = ((int32_t)sc.w''')
d=change(d,'sc.buffer_bytes = (frame_bytes + 0xfffff) & ~0xfffffu;', '''if (!frame_bytes || frame_bytes > SPLASH_SIZE || fb < SPLASH_PHYS || fb >= SPLASH_PHYS + SPLASH_SIZE ||
	    (uint64_t)row_bytes * panel_h > SPLASH_PHYS + SPLASH_SIZE - fb) return -1;
	sc.buffer_bytes = (frame_bytes + 0xfffff) & ~0xfffffu;''')
d=change(d,'at + BUFFERS_COPY * sc.buffer_bytes >','(uint64_t)at + BUFFERS_COPY * sc.buffer_bytes >')
d=d.replace('off += 0x100000','off += PAGE_SIZE')
f0=(prev/'MiniIOMobileFramebuffer.cpp').read_text()
f=change(f0,'bool hakios_dada_scanout_panel(void);','bool hakios_dada_scanout_panel(void);\nbool hakios_dada_scanout_hold_panel(void);')
f=change(f,'if (fScan && fb_log_cpu_copy_w29', '''if (fScan && !hakios_dada_scanout_hold_panel()) {
			/* Never compose over a live IOSurface. Single-plane mode normally submits a full frame. */
			if (++fPanelBusy == 1u || (fPanelBusy & 127u) == 0u)
				IOLog("D93 panel_busy=%u keeping previous frame\\n", fPanelBusy);
			fStatLost++;
			IOLockUnlock(fLock);
			return;
		}
		if (fScan && fb_log_cpu_copy_w29''')
f=change(f,'uint8_t *       fBase;', 'uint32_t        fPanelBusy;\n\tuint8_t *       fBase;')
f=change(f,'fBase = (uint8_t *) vinfo.v_baseaddr;', 'fPanelBusy = 0u;\n\tfBase = (uint8_t *) vinfo.v_baseaddr;')
# A failed composition must not strand a provisional display reservation.
f=change(f,'bool hakios_dada_scanout_hold_panel(void);','bool hakios_dada_scanout_hold_panel(void);\nvoid hakios_dada_scanout_cancel_panel(void);')
f=change(f,'&layers, &recorded)) {','&layers, &recorded)) {\n\t\t\tif (fScan) hakios_dada_scanout_cancel_panel();')
d=change(d,'/* A timeout never','''void hakios_dada_scanout_cancel_panel(void);
void hakios_dada_scanout_cancel_panel(void)
{
	dada_drop_display_except(sc.after_latch);
}

/* A timeout never''')
cpu0=P('../dada-port90/hakios_dada_cpu.c').read_text()
cpu=change(cpu0,'uint32_t wake_grace_ticks = 0u, gov_log_emits = 0u;', '''uint32_t wake_grace_ticks = 0u, gov_log_emits = 0u;
	uint32_t ddr_failed = 0, ddr_pairs = 0, sample_ms = 0;''')
for tabs,value in [(4,'target_ib'),(5,'next_ib')]:
 t='\t'*tabs
 before='(void)hakios_rpmh_write("MC0", v);\n'+t+'(void)hakios_rpmh_write("SH0", v);\n'+t+'cur_ddr_ib = '+value+';'
 cpu=change(cpu,before,('bool mc_ok = hakios_rpmh_write("MC0", v);\n'+t+'bool sh_ok = hakios_rpmh_write("SH0", v);\n'+t+'ddr_pairs++;\n'+t+'if (!mc_ok || !sh_ok) ddr_failed++;\n'+t+'cur_ddr_ib = '+value+';'))
cpu=change(cpu,'\t\tg_stat_ddr_ib = cur_ddr_ib;',r'''		g_stat_ddr_ib = cur_ddr_ib;
		if (!short_sample && !panel_dark) {
			sample_ms += window_ms;
			if (sample_ms >= 2000u) {
				sample_ms = 0;
				say("D93 p=%d cpu=%u prime=%u gpu=%u cap=%u busy=%u bridge=%u ib=%x pairs=%u fail=%u\n",
				    g_cpu_profile, g_stat_perf_khz, g_stat_prime_khz, g_stat_gpu_mhz, g_stat_gpu_cap_mhz,
				    g_stat_gpu_busy, g_stat_gpu_bridge, cur_ddr_ib, ddr_pairs, ddr_failed);
			}
		}''')
r0=P('../dada-port86-gpu/RedwoodGPU.cpp').read_text()
r=change(r0,'fClosed = false;\n\t\tproc_name(fPid, name, sizeof(name));','''fClosed = false;
		proc_name(fPid, name, sizeof(name));
		fProbe = !strcmp(name,"backboardd") ? 1u : !strncmp(name,"redwood-metal-p",15) ? 2u : 0u;''')
r=change(r,'uint32_t                fLastFence;', 'uint32_t                fProbe;\n\tuint32_t                fLastFence;')
r=change(r,'if (gpu_log && request->fence != 0) {','''if (fProbe && request->fence != 0) {
		redwood_tl("D93 gpu_client=%u first_fence=%u\\n", fProbe, request->fence);
		fProbe = 0u;
	}
	if (gpu_log && request->fence != 0) {''')
for name,a,b in [('hakios_dada_cpu.c',cpu0,cpu),('hakios_dada_dpu.c',d0,d),('MiniIOMobileFramebuffer.cpp',f0,f),('RedwoodGPU.cpp',r0,r)]:
 diff(name,a,b)
 P(name).write_text(b)
flags=['-Xclang','-target-feature','-Xclang','+tlb-rmi']
def compile93(target,name,text,extra=[]):
 return P(cc((target,name,text,flags+extra))[1])
cp=compile93('bsd/DEVELOPMENT/hakios_dada_cpu.o','bsd/dev/hakios_dada_cpu.c',cpu,['-I',str(rm/'added/bsd')])
rw=compile93('iokit/DEVELOPMENT/RedwoodGPU.cpo','iokit/Kernel/RedwoodGPU.cpp',r)
fb=unit('MiniIOMobileFramebuffer.cpp',f)
dp=unit('hakios_dada_dpu.c',d)
link('joined',[cp,rw,fb,dp])

