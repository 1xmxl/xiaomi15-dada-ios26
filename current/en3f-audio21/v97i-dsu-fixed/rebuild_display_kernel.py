import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory

import dada_camera
import dada_cellular
import dada_charging
import dada_haptics
from fix_copyio_vectors import repair_vectors


KERNEL_NAME = 'mach.development.bcm2837'
BASE_KERNEL_SHA = 'f23c07ed4c29f9d6739e4eeaee5c5bbebca94f7fefb4ea15922ee73c6964349b'
SOURCE_SHA = '0d85035640e1ad6d1a19f9d24a7ffbce73e2fae740b4ab2601085b65b0026329'
SOURCE = Path('bsd/dev/hakios_dada_dpu.c')
FRAMEBUFFER_SOURCE = Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')
FRAMEBUFFER_SHA = '7c4e47b5261bab4d1becd7454dd68ae76e386bef7a59c31f303be2e5177be9ac'
STATUS_BAR_LAYOUT_MARKER = b'Dada display: 1206x2622 at 460 ppi'
AUDIO_SOURCE = Path('bsd/dev/hakios_dada_audio.c')
AUDIO_SHA = '0ff984686b63137db2bb6bc0086204197f161b62fc3f175ec5c2686a5971f60d'
MODEM_SOURCE = Path('bsd/dev/hakios_nx789j_modem.c')
MODEM_SHA = '69ade84f126b293ccd79554e8db156042557800bc5fd6b33fa8338df90fc3b9f'
APFS_SOURCE = Path('bsd/miscfs/apfs/apfs_vfsops.c')
APFS_SHA = 'c01d8dd90b7ee7967976832d2a09dbbb566c9cc6cf3bd9e5d6e79228f0114c16'
TORCH_SOURCE = Path('bsd/dev/redwood_torch.c')
TORCH_SHA = 'dc6e4e3622e5e4eb16f5cc789ab5b14f69c837480731f5d17035e0668cf22517'
EXEC_SOURCE = Path('bsd/kern/kern_exec.c')
EXEC_SHA = '44e0397bd202020597988ce0509103ef1942852a695d076f1f2160a80a838ef2'
UFS_SOURCE = Path('bsd/dev/redwood_ufs.c')
UFS_SHA = '707e4bdfbd7a6a9bd2bf5c763d130017906236fb0882fb44091a037e443430d5'
UFS_PATCH = Path(__file__).resolve().parents[1] / 'dsu-data-ufs.patch'
RESTORE_LAYOUT = r'''static void
dada_restore_boot_layout(uint64_t fb, uint32_t width, uint32_t height, uint32_t stride)
{
	if (fb != SPLASH_PHYS || width != 1200 || height != 2670 || stride != width * 4 ||
	    (dpu(CTL(0) + CTL_INTF_ACTIVE) & 0x6) != 0x2 ||
	    dpu(CTL(0) + CTL_FETCH_PIPE_ACTIVE) != 0x30000) {
		say("boot framebuffer: unsupported panel routing\n");
		return;
	}
	for (unsigned pipe = 0; pipe < 2; pipe++) {
		uint32_t base = MDP + sspp[pipe].base;
		uint32_t address = dpu(base + SSPP_SRC0_ADDR);
		if (address < SPLASH_PHYS || address >= SPLASH_PHYS + SPLASH_SIZE ||
		    dpu(base + SSPP_SRC_FORMAT) != 0x000237ff || dpu(base + SSPP_UNPACK) != 0x03020001) {
			say("boot framebuffer: %s has unexpected format or address\n", sspp[pipe].name);
			return;
		}
	}

	sc.ctl = 0;
	sc.intf = 1;
	sc.panel_w = width;
	sc.panel_h = height;
	sc.pipes = 0x3;
	sc.flush = CTL_FLUSH_CTL | sspp[0].flush | sspp[1].flush;
	bool changed = false;
	for (unsigned pipe = 0; pipe < 2; pipe++) {
		uint32_t base = MDP + sspp[pipe].base;
		uint32_t size = (height << 16) | (width / 2);
		uint32_t column = pipe * (width / 2);
		const uint32_t native[] = { size, column, size, column, (uint32_t)fb, stride };
		for (unsigned reg = 0; reg < SAVED; reg++) {
			sc.saved[pipe][reg] = native[reg];
			changed |= dpu(base + saved_regs[reg]) != native[reg];
		}
	}
	if (changed) {
		pipes_to_panel();
		if (!flush_taken(50000)) {
			sc.need_start = true;
			kick();
			if (!flush_taken(50000)) {
				say("boot framebuffer: native geometry flush timed out\n");
				return;
			}
		}
	}
	sc.boot_layout_ready = true;
	say("boot framebuffer: native stride %u, source x %u/%u (%s)\n",
	    dpu(MDP + sspp[0].base + SSPP_YSTRIDE0),
	    dpu(MDP + sspp[0].base + SSPP_SRC_XY) & 0xffffu,
	    dpu(MDP + sspp[1].base + SSPP_SRC_XY) & 0xffffu,
	    changed ? "latched" : "already active");
}

'''


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f'Expected one source anchor: {before!r}')
    return source.replace(before, after, 1)


def display_source(source):
    source = replace_once(source, '\tbool ready, on_panel, need_start;',
                          '\tbool ready, on_panel, need_start, boot_layout_ready;')
    source = replace_once(source, 'return sc.ready && sc.intf == 1 && sc.panel_w == 1200 && sc.panel_h == 2670;',
                          'return (sc.ready || sc.boot_layout_ready) && sc.intf == 1 &&\n'
                          '\t    sc.panel_w == 1200 && sc.panel_h == 2670;')
    source = replace_once(source, 'int hakios_dada_scanout_init(', RESTORE_LAYOUT + 'int hakios_dada_scanout_init(')
    return replace_once(source, '\tlook(fb);\n\tif (mode == 2) {',
                        '\tlook(fb);\n\tdada_restore_boot_layout(fb, panel_w, panel_h, row_bytes);\n'
                        '\tif (mode == 2) {')


def status_bar_layout_source(source):
    source = replace_once(source, '\tMiniIOSurface * fDefaultSurface;',
                          '\tbool fDadaStatusBarLayout;\n\tMiniIOSurface * fDefaultSurface;')
    source = replace_once(source, '\tfColumn = IONewZero(uint32_t, fPanelWidth);', r'''	fDadaStatusBarLayout = fPanelWidth == 1200 && fPanelHeight == 2670 &&
	    fWidth == 1206 && fHeight == 2622;
	if (fDadaStatusBarLayout) {
		IOLog("MiniIOMobileFramebuffer: Dada display: 1206x2622 at 460 ppi\n");
	}
	fColumn = IONewZero(uint32_t, fPanelWidth);''')
    source = replace_once(source, '\tif (fScan && singleIdx >= 0) {',
                          '\tif (fScan && singleIdx >= 0 && !fDadaStatusBarLayout) {')
    return replace_once(source, '\t\tout[0] = kFBDotsPerInch * fOwner->fWidth / kFBDefaultWidth;',
                        '\t\tout[0] = fOwner->fDadaStatusBarLayout ? 460 : kFBDotsPerInch * fOwner->fWidth / kFBDefaultWidth;')


def recording_source(source):
    # Keep the WCD9395 analog input on Dada. As in K90's annibale_mic.c,
    # each capture starts with an empty ring and a stalled DMA is torn down.
    source = replace_once(source, 'static volatile uint32_t mic_ios_wants;', '''static uint32_t mic_ios_wants, mic_session, mic_ready;

static bool
mic_session_active(uint32_t session)
{
	return __atomic_load_n(&mic_ios_wants, __ATOMIC_ACQUIRE) &&
	    __atomic_load_n(&mic_session, __ATOMIC_ACQUIRE) == session;
}''')
    source = replace_once(source, '''	uint64_t written = __atomic_load_n(&mring_written, __ATOMIC_ACQUIRE), avail, want;''',
                          '''	uint32_t session = __atomic_load_n(&mic_ready, __ATOMIC_ACQUIRE);
	if (!session || !mic_session_active(session)) return 0;
	uint64_t written = __atomic_load_n(&mring_written, __ATOMIC_ACQUIRE), avail, want;''')
    source = replace_once(source, '''	mic_ios_wants = 1;
	wakeup(&mic_ios_wants);''', '''	__atomic_add_fetch(&mic_session, 1U, __ATOMIC_ACQ_REL);
	__atomic_store_n(&mic_ios_wants, 1U, __ATOMIC_RELEASE);
	thread_wakeup((event_t)&mic_ios_wants);''')
    source = replace_once(source, '\tmic_ios_wants = 0;', '''	__atomic_store_n(&mic_ios_wants, 0U, __ATOMIC_RELEASE);
	__atomic_store_n(&mic_ready, 0U, __ATOMIC_RELEASE);
	wakeup(&mic_event);''')
    source = replace_once(source, '''		while (!mic_ios_wants) {
			(void)tsleep(&mic_ios_wants, PZERO, "micwait", MAX(1, (int)(200 * hz / 1000)));
		}
		recordings++;''', '''		while (!__atomic_load_n(&mic_ios_wants, __ATOMIC_ACQUIRE)) {
			assert_wait((event_t)&mic_ios_wants, THREAD_UNINT);
			if (__atomic_load_n(&mic_ios_wants, __ATOMIC_ACQUIRE))
				clear_wait(current_thread(), THREAD_AWAKENED);
			else
				(void)thread_block(THREAD_CONTINUE_NULL);
		}
		uint32_t session = __atomic_load_n(&mic_session, __ATOMIC_ACQUIRE);
		recordings++;''')
    source = replace_once(source, '''		if (!mic_graphs_start(1, 4)) {
			say("mic: iOS records (%u), but the DSP's graphs did not start\\n", recordings);''',
                          '''		if (!mic_session_active(session)) continue;
		if (!mic_graphs_start(1, 4)) {
			mic_graphs_stop();
			say("mic: iOS records (%u), but the DSP's graphs did not start\\n", recordings);''')
    start = source.index('\t\twhile (asked < MIC_SLOTS)', source.index('static void\nmic_ios_thread('))
    end = source.index('\t\tmic_graphs_stop();', start)
    source = source[:start] + '''		bool failed = false;
		while (asked < MIC_SLOTS && mic_session_active(session)) {
			if (!mic_read(asked)) {
				failed = true;
				break;
			}
			asked++;
		}
		if (asked == MIC_SLOTS) __atomic_store_n(&mic_ready, session, __ATOMIC_RELEASE);
		uint64_t last_done = mach_absolute_time(), stall_limit;
		nanoseconds_to_absolutetime(625 * NSEC_PER_MSEC, &stall_limit);
		while (!failed && mic_session_active(session)) {
			if (seen == mic_done) {
				(void)tsleep(&mic_event, PZERO, "micios", MAX(1, (int)(100 * hz / 1000)));
				if (seen == mic_done && mach_absolute_time() - last_done >= stall_limit) failed = true;
			}
			while (!failed && seen < mic_done && mic_session_active(session)) {
				if (seen >= asked || mic_status_last) {
					failed = true;
					break;
				}
				last_done = mach_absolute_time();
				uint32_t slot = seen++ % MIC_SLOTS;
				const volatile int16_t *x = (const volatile int16_t *)(buffer + MIC_OFFSET + slot * MIC_PERIOD);
				uint64_t at = __atomic_load_n(&mring_written, __ATOMIC_RELAXED);
				for (uint32_t i = 0; i < PERIOD_FRAMES; i++) {
					int32_t sample = x[i];
					peak = MAX(peak, (uint32_t)(sample < 0 ? -sample : sample));
					mring[(at + i) % MRING_FRAMES] = (int16_t)sample;
				}
				__atomic_store_n(&mring_written, at + PERIOD_FRAMES, __ATOMIC_RELEASE);
				frames += PERIOD_FRAMES;
				if (mic_read(slot)) asked++;
				else failed = true;
			}
		}
		__atomic_store_n(&mic_ready, 0U, __ATOMIC_RELEASE);
		if (failed) say("D122 mic DMA restart queued=%u done=%u status=%u bytes=%u\\n",
		    asked, mic_done, mic_status_last, mic_bytes_last);
		for (unsigned i = 0; i < 6 && mic_done < asked; i++) {
			(void)tsleep(&mic_event, PZERO, "micios", MAX(1, (int)(50 * hz / 1000)));
		}
''' + source[end:]
    return replace_once(source, '''		mic_graphs_stop();
		absolutetime_to_nanoseconds''', '''		mic_graphs_stop();
		if (failed && mic_session_active(session)) delay_for_interval(500, NSEC_PER_MSEC);
		absolutetime_to_nanoseconds''')


def playback_source(source):
    source = recording_source(source)
    source = replace_once(source, '#include <kern/thread.h>', '#include <kern/sched_prim.h>\n#include <kern/thread.h>')
    position = 'static uint32_t ring_head, ring_tail;'
    source = replace_once(source, position, '''#define RING_TARGET (2 * PERIOD_FRAMES)  /* 40 ms kept in the ring while playing */
#define MAX_STRETCH 6                    /* at most 6% of a period stretched, to follow the writer */
#define RING_FLOOR  (PERIOD_FRAMES * (100 - MAX_STRETCH) / 100)
static uint64_t ring_gap_frames, ring_overflow_frames, ring_underflows, ring_stretched;
static bool ring_waiting;
''' + position)
    source = replace_once(source, '\tlck_spin_unlock(&ring_lock);\n\treturn taken;',
                          '\tring_overflow_frames += count - taken;\n'
                          '\tbool wake = ring_waiting && taken;\n'
                          '\tlck_spin_unlock(&ring_lock);\n'
                          '\tif (wake) thread_wakeup((event_t)&ring_head);\n\treturn taken;')
    start = source.index('static bool\nfill_period(uint32_t slot)')
    end = source.index('/* a quiet tone:', start)
    source = source[:start] + '''/* As on K90, drain a short final buffer when the DSP catches up. After
 * the amplifier shuts down, wait for the writer instead of sending silence
 * indefinitely. Arm the wait under the same lock used by the writer. */
static void
wait_for_playback(void)
{
\tlck_spin_lock(&ring_lock);
\tif (ring_head == ring_tail) {
\t\tring_waiting = true;
\t\tassert_wait((event_t)&ring_head, THREAD_UNINT);
\t\tlck_spin_unlock(&ring_lock);
\t\t(void)thread_block(THREAD_CONTINUE_NULL);
\t\tlck_spin_lock(&ring_lock);
\t\tring_waiting = false;
\t}
\tlck_spin_unlock(&ring_lock);
}

static bool
playback_ready(uint32_t pending, bool warm)
{
\tlck_spin_lock(&ring_lock);
\tuint32_t available = ring_head - ring_tail;
\tlck_spin_unlock(&ring_lock);
\tif (available) return available >= RING_FLOOR || pending == 0;
\treturn warm && pending < 2;
}

static bool
fill_period(uint32_t slot)
{
\tvolatile int16_t *out = (volatile int16_t *)(buffer + slot * PERIOD_BYTES);
\tbool loud = false;
\tuint32_t available, consume = 0, base = 0;
\tbool stretched = false;

\tlck_spin_lock(&ring_lock);
\tavailable = ring_head - ring_tail;
\tif (available >= RING_TARGET) {
\t\tconsume = PERIOD_FRAMES;
\t} else if (available >= RING_FLOOR) {
\t\t/* the writer is a little behind: take fewer frames and stretch them over the period */
\t\tuint32_t cut = (RING_TARGET - available) / 16 + 1;
\t\tuint32_t most = PERIOD_FRAMES * MAX_STRETCH / 100;
\t\tuint32_t take;

\t\tif (cut > most) {
\t\t\tcut = most;
\t\t}
\t\ttake = PERIOD_FRAMES - cut;
\t\tif (take > available) {
\t\t\ttake = available;
\t\t}
\t\tconsume = take;
\t\tstretched = consume < PERIOD_FRAMES;
\t} else {
\t\tconsume = available;
\t}
\tif (consume > 0) {
\t\tbase = ring_tail;
\t\tring_tail += consume;
\t} else {
\t\tring_underflows++;
\t}
\tif (stretched) {
\t\tring_stretched += PERIOD_FRAMES - consume;
\t}
\tring_gap_frames += PERIOD_FRAMES - consume;
\tfor (uint32_t i = 0; i < PERIOD_FRAMES; i++) {
\t\tint16_t l = 0, r = 0;

\t\tif (!stretched && i < consume) {
\t\t\tuint32_t at = (base + i) % RING_FRAMES;

\t\t\tl = ring[2 * at];
\t\t\tr = ring[2 * at + 1];
\t\t} else if (stretched) {
\t\t\tuint32_t pos = (uint32_t)(((uint64_t)i * (consume - 1) * 65536u) / (PERIOD_FRAMES - 1));
\t\t\tuint32_t j = pos >> 16, f = pos & 0xffffu;
\t\t\tuint32_t at = (base + j) % RING_FRAMES;
\t\t\tuint32_t next = (base + (j + 1 < consume ? j + 1 : j)) % RING_FRAMES;
\t\t\tint32_t a = ring[2 * at], b = ring[2 * next];

\t\t\tl = (int16_t)(a + (((b - a) * (int64_t)f) >> 16));
\t\t\ta = ring[2 * at + 1];
\t\t\tb = ring[2 * next + 1];
\t\t\tr = (int16_t)(a + (((b - a) * (int64_t)f) >> 16));
\t\t}
\t\tout[2 * i] = l;
\t\tout[2 * i + 1] = r;
\t\tloud |= (l > 8 || l < -8 || r > 8 || r < -8);
\t}
\tlck_spin_unlock(&ring_lock);
\treturn loud;
}

''' + source[end:]
    source = replace_once(source, '\t\t\tbool loud = fill_period(next % SLOTS);', '''\t\t\tif (!playback_ready(sent_count - done_count, amps_on && quiet < QUIET_PERIODS)) break;
\t\t\tbool loud = fill_period(next % SLOTS);''')
    source = replace_once(source, 'if (amps_on && quiet >= QUIET_PERIODS) {',
                          'if (amps_on && quiet >= QUIET_PERIODS && sent_count == done_count) {')
    source = replace_once(source, '\t\twait_done(100);\n\t\tnow = mach_absolute_time();', '''\t\tif (!amps_on && sent_count == done_count) {
\t\t\twait_for_playback();
\t\t} else if (sent_count != done_count) {
\t\t\twait_done(100);
\t\t}
\t\tnow = mach_absolute_time();''')
    source = replace_once(source, '''\t\t\tsay("%u periods played (%u refused, last status %#x)\\n", done_count, done_bad, last_bad_status);''',
                        '''\t\t\tlck_spin_lock(&ring_lock);
\t\t\tuint32_t queued = ring_head - ring_tail, written = ring_head, taken = ring_tail;
\t\t\tuint64_t gaps = ring_gap_frames, overflow = ring_overflow_frames, underflows = ring_underflows, stretched = ring_stretched;
\t\t\tlck_spin_unlock(&ring_lock);
\t\t\tsay("%u periods played (%u refused, last status %#x); queue %u, written %u, taken %u, short %llu, overflow %llu, underflows %llu, stretched %llu\\n",
\t\t\t    done_count, done_bad, last_bad_status, queued, written, taken, gaps, overflow, underflows, stretched);''')
    return source

def modem_source(source):
    source = replace_once(source, '#define IPCC_REG_SEND               0x0CU\n',
                          '#define IPCC_REG_SEND               0x0CU\n'
                          '#define IPCC_REG_RECEIVED           0x10U\n')
    start = source.index('static bool\nmpss_pas_load_stream_ex(')
    end = source.index('static bool\nmpss_pas_load_stream(', start)
    loader = source[start:end]
    loader = replace_once(loader, '\tint err;\n', '\tint err;\n\tbool relocatable = false;\n')
    loader = replace_once(loader, '\t\t\tuint64_t e = s + (uint64_t)ph.p_memsz;\n',
                          '\t\t\tuint64_t e = s + (uint64_t)ph.p_memsz;\n\n'
                          '\t\t\trelocatable |= MDT_IS_RELOC(ph.p_flags);\n')
    invocation = ('\tans = ~0ULL;\n'
                  '\trc = scm_raw(SCM_PAS_MEM_SETUP, SCM_THREE_VALUES, pas_id, region_base, setup, 0, &ans);')
    loader = replace_once(loader, invocation, r'''	const char *board = hakios_soc_device();
	uint64_t pas_window = setup;
	bool dada_carveout = (pas_id == MPSS_PAS_CORE && region_base == MPSS_REGION_BASE && region_size == MPSS_REGION_SIZE) ||
	    (pas_id == MPSS_PAS_DTB && region_base == MPSS_DTB_BASE && region_size == MPSS_DTB_SIZE);
	if (relocatable && dada_carveout && board != NULL && strcmp(board, "dada") == 0) {
		pas_window = region_size;
		say("mpss-l2:   %s PAS window %#llx (image span %#llx)\n",
		    base_name, (unsigned long long)pas_window, (unsigned long long)span);
	}
	ans = ~0ULL;
	rc = scm_raw(SCM_PAS_MEM_SETUP, SCM_THREE_VALUES, pas_id, region_base, pas_window, 0, &ans);''')
    loader = replace_once(loader, '(unsigned long long)setup,\n\t\t    rc,',
                          '(unsigned long long)pas_window,\n\t\t    rc,')
    loader = replace_once(loader, '*setup_sz_out = setup;', '*setup_sz_out = pas_window;')
    source = source[:start] + loader + source[end:]
    source = replace_once(source, '\t\td96h_directory((const volatile uint8_t *)smem_va, smem_sz, "pre-auth");',
                          '''		d96h_directory((const volatile uint8_t *)smem_va, smem_sz, "pre-auth");
		say("Dada MPSS IPCC before authentication: head=0x%08x\\n", rd32(ipcc_va + IPCC_REG_RECEIVED));''')
    source = replace_once(source, '\t\tuint64_t diag_next = 0ULL;\n\t\tsay("D96g handshake',
                          '''		uint64_t diag_next = 0ULL;
		uint32_t ipcc_head = rd32(ipcc_va + IPCC_REG_RECEIVED);
		unsigned ipcc_changes = 0;
		say("Dada MPSS IPCC after authentication: head=0x%08x\\n", ipcc_head);
		say("D96g handshake''')
    source = replace_once(source, '\t\t\t++polls97;\n', '''			++polls97;
			uint32_t received = rd32(ipcc_va + IPCC_REG_RECEIVED);
			if (received != ipcc_head) {
				if (ipcc_changes < 8) {
					say("Dada MPSS IPCC +%llu ms: head=0x%08x\\n", (unsigned long long)elapsed, received);
				}
				ipcc_changes++;
				ipcc_head = received;
			}
''')
    return source


def deferred_bridge_source(source):
    body_start = source.index('\tif (bb_bridge) {\n\t\tif (!hakios_bb_bridge_start()) {')
    body_end = source.index('\n\tif (ipa_en) {\n\t\thakios_ipa_set_tx_wake_cb', body_start)
    old = source[body_start:body_end]
    block = old.removeprefix('\tif (bb_bridge) {\n').removesuffix('\n\t}')
    bridge_body = '\n'.join(line.removeprefix('\t') for line in block.splitlines())
    bridge_body = replace_once(bridge_body, '\t\tgoto final_cleanup;', '\t\treturn false;')
    run_start = source.index('static __attribute__((noinline)) void\nmpss_m1_run(')
    function = '''static bool
mpss_bind_commcenter(struct mpss_m1_ctx *ctx, bool ipa_en)
{
''' + bridge_body + '\n\treturn true;\n}\n\n'
    source = source[:run_start] + function + source[run_start:]
    source = replace_once(source, '\tbool bb_bridge = hakios_bb_bridge_enabled();',
                          '''	bool bb_bridge = hakios_bb_bridge_enabled();
	uint32_t late_bridge = 0;
	(void)PE_parse_boot_argn("bblate", &late_bridge, sizeof(late_bridge));''')
    source = replace_once(source, old, '''	if (bb_bridge && !late_bridge && !mpss_bind_commcenter(ctx, ipa_en)) {
		goto final_cleanup;
	}''')
    source = replace_once(source, '\t\t/* Establish GLINK ("IPCRTR") channel */', '''		if (bb_bridge && late_bridge) {
			if (!mpss_bind_commcenter(ctx, ipa_en)) {
				goto attempt_teardown;
			}
			say("Dada CommCenter bridge bound after MPSS READY\\n");
		}

		/* Establish GLINK ("IPCRTR") channel */''')
    return replace_once(source, '\t\tif (hakios_bb_bridge_enabled() && !hakios_bb_bridge_start()) {',
                        '''		uint32_t late_bridge = 0;
		(void)PE_parse_boot_argn("bblate", &late_bridge, sizeof(late_bridge));
		if (!late_bridge && hakios_bb_bridge_enabled() && !hakios_bb_bridge_start()) {''')


def preboot_source(source):
    source = replace_once(source, '/* Called once on the unpublished System volume, after the four stock jobs. */\n', '')
    source = replace_once(source, '    !am->am_synth || am->am_nsynth != D96_CC_COUNT || am->am_nsynth >= APFS_SYNTH_MAX)',
                          '    am->am_nsynth >= APFS_SYNTH_MAX)')
    source = replace_once(source, '\tstruct apfs_synth *sy = &am->am_synth[am->am_nsynth];\n\tsy->parent = pre;',
                          '''\tif (am->am_synth == NULL) {
		am->am_synth = kalloc_data(APFS_SYNTH_MAX * sizeof(*am->am_synth), Z_WAITOK | Z_ZERO);
		if (am->am_synth == NULL) {
			return;
		}
	}
	struct apfs_synth *sy = &am->am_synth[am->am_nsynth];
	sy->parent = pre;''')
    return replace_once(source, '\tapfs_lock(am);\n\td96_system_jobs(am);\n\tapfs_unlock(am);', '''\tapfs_lock(am);
	uint32_t commcenter = 0, dada = 0;
	if (container == 0 && redwood_ufs_dev(vnode_specrdev(devvp)) &&
	    strcmp(am->am_vol.name, "LuckG23G90.V53OS") == 0 &&
	    PE_parse_boot_argn("dada", &dada, sizeof(dada)) && dada == 1 &&
	    PE_parse_boot_argn("dada_cc", &commcenter, sizeof(commcenter)) && commcenter == 1) {
		d97c_preboot(am);
	} else {
		d96_system_jobs(am);
	}
	apfs_unlock(am);''')


def compile_replacement(xnu, objects, work, relative, digest, transform, environment):
    original = (xnu / relative).read_bytes()
    if sha256(original).hexdigest() != digest:
        raise ValueError(f'Unexpected revision of {relative}')
    suffix = '.cpo' if relative.suffix == '.cpp' else '.o'
    object_path = objects / relative.parts[0] / 'DEVELOPMENT' / relative.with_suffix(suffix).name
    record = json.loads(object_path.with_suffix(suffix + '.json').read_text().strip().removesuffix(','))
    source = work / relative.name
    source.write_text(transform(original.decode('utf-8')), encoding='utf-8')
    obj = work / object_path.name
    arguments = record['arguments']
    arguments[arguments.index(record['file'])] = str(source)
    arguments[arguments.index('-o') + 1] = str(obj)
    arguments.extend(('-iquote', str((xnu / relative).parent)))
    subprocess.run(arguments, cwd=record['directory'], env=environment, check=True)
    return str(object_path), str(obj)


def gauge_source(source, charging, torch):
    if charging:
        source = dada_charging.gauge_source(source, replace_once)
    if torch:
        source = replace_once(source, 'extern void redwood_spmi_lock(void);', '''bool hakios_dada_gauge_temperature(int32_t *deci_c);

bool
hakios_dada_gauge_temperature(int32_t *deci_c)
{
	uint16_t raw;
	if (!ready) {
		return false;
	}
	lck_mtx_lock(&gauge_lock);
	bool ok = read_word(CMD_TEMPERATURE, &raw);
	lck_mtx_unlock(&gauge_lock);
	if (!ok || raw < 2531u || raw > 3531u) {
		return false;
	}
	*deci_c = (int32_t)raw - 2731;
	return true;
}

extern void redwood_spmi_lock(void);''')
    return source


def rebuild(cache, output, playback=False, modem_carveout=False, dsu_preboot=False, charging=False, torch=False,
            warsaw=False, haptics=False, dsu_data=False, defer_bridge=False, cellular_data=False, *, status_bar_layout=False,
            qtee_preflight=False):
    if cellular_data and (modem_carveout or defer_bridge or dsu_preboot):
        raise ValueError('Standalone cellular data requires the original Dada modem bring-up')
    if qtee_preflight and not cellular_data:
        raise ValueError('The read-only QTEE preflight requires the Dada cellular build')
    xnu = cache / 'xnu-dada-v97i'
    objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
    if sha256((objects / KERNEL_NAME).read_bytes()).hexdigest() != BASE_KERNEL_SHA:
        raise ValueError('The original V97i build cache does not match')
    tools = cache / 'kernel-build/xnu-deps/host/bin'
    environment = os.environ.copy()
    environment['DADA_XNU_HOST_TOOLS'] = str(tools)
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent, prefix='v97i-display-') as temp:
        work = Path(temp)
        replacements = [(SOURCE, SOURCE_SHA, display_source)]
        if status_bar_layout:
            replacements.append((FRAMEBUFFER_SOURCE, FRAMEBUFFER_SHA, status_bar_layout_source))
        if playback:
            replacements.append((AUDIO_SOURCE, AUDIO_SHA, playback_source))
        if modem_carveout:
            replacements.append((MODEM_SOURCE, MODEM_SHA, lambda source: deferred_bridge_source(modem_source(source))))
        elif defer_bridge:
            replacements.append((MODEM_SOURCE, MODEM_SHA, deferred_bridge_source))
        elif cellular_data:
            def cellular_source(source):
                source = dada_cellular.modem_source(source, replace_once)
                if qtee_preflight:
                    source = dada_cellular.qtee_preflight_source(source, replace_once)
                return source

            replacements.extend((
                (MODEM_SOURCE, MODEM_SHA, cellular_source),
                (EXEC_SOURCE, EXEC_SHA, lambda source: replace_once(source, 'static char exec_inject_conf[512];',
                                                                  'static char exec_inject_conf[4096];')),
            ))
        if dsu_preboot:
            replacements.append((APFS_SOURCE, APFS_SHA, preboot_source))
        if charging or cellular_data:
            def adsp_source(source):
                if charging:
                    source = dada_charging.adsp_source(source, replace_once, usb_telemetry=warsaw)
                if cellular_data:
                    source = dada_cellular.rpmh_source(source, replace_once)
                return source

            replacements.append((Path('bsd/dev/redwood_adsp.c'), dada_charging.ADSP_SHA, adsp_source))
        if charging or torch:
            replacements.append((Path('bsd/dev/hakios_dada_gauge.c'), dada_charging.GAUGE_SHA,
                                 lambda source: gauge_source(source, charging, torch)))
        if torch:
            def torch_source(_):
                source = Path(__file__).with_name('dada_torch.c').read_text()
                if warsaw or cellular_data:
                    source = '#define DADA_TORCH_DEFAULT_MODE 3u\n' + source
                return source

            replacements.extend((
                (TORCH_SOURCE, TORCH_SHA, torch_source),
            ))
            if not cellular_data:
                replacements.append((EXEC_SOURCE, EXEC_SHA, lambda source: replace_once(
                    source, 'static char exec_inject_conf[512];', 'static char exec_inject_conf[4096];')))
        if warsaw:
            if not charging or not torch:
                raise ValueError('The Dada Warsaw build requires the charging and flashlight baseline')
            replacements.append((Path('bsd/dev/hakios_dada_camera.c'), dada_camera.CAMERA_SHA,
                                 lambda source: dada_camera.camera_source(source, replace_once)))
        if haptics:
            replacements.extend((
                (Path('bsd/dev/redwood_haptic.c'), dada_haptics.DRIVER_SHA,
                 lambda source: dada_haptics.driver_source(source, replace_once)),
                (Path('iokit/Kernel/MiniIONetworkStack.cpp'), dada_haptics.NOTIFIER_SHA,
                 lambda source: dada_haptics.notifier_source(source, replace_once)),
            ))
        if dsu_data:
            staging = work / 'dsu-data'
            patched = staging / UFS_SOURCE
            patched.parent.mkdir(parents=True)
            patched.write_bytes((xnu / UFS_SOURCE).read_bytes())
            subprocess.run(['git', 'apply', '--recount', '--unidiff-zero', UFS_PATCH], cwd=staging, check=True)
            replacements.append((UFS_SOURCE, UFS_SHA, lambda source: patched.read_text(encoding='utf-8')))
        entries = (objects / 'link.filelist').read_text().splitlines()
        for relative, digest, transform in replacements:
            old, new = compile_replacement(xnu, objects, work, relative, digest, transform, environment)
            if entries.count(old) != 1:
                raise ValueError(f'Unexpected linker file list for {old}')
            entries[entries.index(old)] = new
        link_list = work / 'link.filelist'
        link_list.write_text('\n'.join(entries) + '\n')
        linker = shlex.split((objects / '.LDFLAGS').read_text().rstrip('\0\n '))
        archives = shlex.split((objects / f'{KERNEL_NAME}.link/{KERNEL_NAME}.linkarchives').read_text())
        auxiliary = ('lastkerneldataconst.o', 'lastkernelconstructor.o', 'nonlto.o', 'version.o')
        linked = work / 'xnu-display.unstripped'
        subprocess.run([*linker, '-filelist', link_list, *auxiliary, '-o', linked, *archives], cwd=objects,
                       env=environment, check=True)
        stripped = work / 'xnu-display.macho'
        subprocess.run([tools / 'strip', '-S', linked, '-o', stripped], cwd=objects, env=environment, check=True)
        assembly = objects / 'osfmk/DEVELOPMENT/machine_routines_asm.o'
        data = repair_vectors(stripped.read_bytes(), assembly.read_bytes())
        if b'boot framebuffer: native stride' not in data or (playback and b'playback queue %u frames' not in data):
            raise ValueError('The compiled XNU is missing the requested repairs')
        if status_bar_layout and STATUS_BAR_LAYOUT_MARKER not in data:
            raise ValueError('The compiled XNU is missing the Dada status bar display profile')
        if modem_carveout and not all(marker in data for marker in (
                b'PAS window %#llx (image span %#llx)', b'Dada MPSS IPCC after authentication:',
                b'Dada CommCenter bridge bound after MPSS READY')):
            raise ValueError('The compiled XNU is missing the Dada modem carveout or handshake diagnostics')
        if defer_bridge and b'Dada CommCenter bridge bound after MPSS READY' not in data:
            raise ValueError('The compiled XNU is missing deferred CommCenter publication')
        if cellular_data and b'Dada cellular: registered and IPA ready; starting IPv4 data' not in data:
            raise ValueError('The compiled XNU is missing standalone Dada cellular data')
        if cellular_data and dada_cellular.XO_BOOT_MARKER not in data:
            raise ValueError('The compiled XNU is missing the Dada modem boot clock vote')
        if qtee_preflight and b'Dada QTEE preflight: shared-memory bridge=' not in data:
            raise ValueError('The compiled XNU is missing the read-only QTEE preflight')
        if dsu_preboot and b'LuckG23G90.V53OS\x00' not in data:
            raise ValueError('The compiled XNU is missing the DSU Preboot volume check')
        if charging and b'dada battery sample=%u' not in data:
            raise ValueError('The compiled XNU is missing the Dada battery reporting changes')
        if torch and b'torch: dada ready mask=' not in data:
            raise ValueError('The compiled XNU is missing the Dada flashlight driver')
        if warsaw and not all(marker in data for marker in (
            b'OVX9100 camera bus recovery:', b'OVX9100 %s standby preview:', b'dada USB vbus_uv=',
        )):
            raise ValueError('The compiled XNU is missing the camera or charging adaptation')
        if haptics and b'AHSFirmwareReadyNotifier: withdrawn after haptic driver exit' not in data:
            raise ValueError('The compiled XNU is missing the haptic service lifecycle')
        if dsu_data and b'ufs_dsu_data_ready\0' not in data:
            raise ValueError('The compiled XNU is missing the DSU data block device')
        with output.open('xb') as stream:
            stream.write(data)
    print(f'{output} SHA-256 {sha256(data).hexdigest()}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('cache', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--playback', action='store_true')
    parser.add_argument('--modem-carveout', action='store_true')
    parser.add_argument('--dsu-preboot', action='store_true')
    parser.add_argument('--charging', action='store_true')
    parser.add_argument('--torch', action='store_true')
    parser.add_argument('--warsaw', action='store_true')
    parser.add_argument('--haptics', action='store_true')
    parser.add_argument('--dsu-data', action='store_true')
    parser.add_argument('--defer-bridge', action='store_true')
    parser.add_argument('--cellular-data', action='store_true')
    parser.add_argument('--qtee-preflight', action='store_true')
    parser.add_argument('--status-bar-layout', action='store_true')
    args = parser.parse_args()
    rebuild(args.cache.resolve(), args.output.resolve(), args.playback, args.modem_carveout, args.dsu_preboot,
            args.charging, args.torch, args.warsaw, args.haptics, args.dsu_data, args.defer_bridge, args.cellular_data,
            status_bar_layout=args.status_bar_layout, qtee_preflight=args.qtee_preflight)
