"""Connect CoreBrightness blanking to the Dada O3 display and idle paths."""

from hashlib import sha256


DCS_SHA = 'ef5b6374cc36b5d98545ca4de271daa0d26c2feec5e629bf2da888bbf931ddb9'


def framebuffer_source(source, dcs_path, work, replace_once):
    raw = dcs_path.read_bytes()
    if sha256(raw).hexdigest() != DCS_SHA:
        raise ValueError(f'Unexpected Dada DCS source: {dcs_path}')
    dcs = raw.decode('utf-8')
    # Zero is an explicit blank. Until the first request, retain the level
    # established by the loader, even if it could not be read at startup.
    dcs = replace_once(dcs, '#define DCS_PANEL_MIN 25u', '''#define DCS_NO_REQUEST (~0u)
#define DCS_PANEL_MIN 25u
static bool dada_blanked;
extern "C" void hakios_fb_panel_wake(void);
extern "C" void hakios_dada_cpu_panel_wake(void);
extern "C" void redwood_adsp_panel_wake(void);
extern "C" void mpss_m1_panel_wake(void);''')
    dcs = replace_once(dcs, 'dcs.state = DCS_START;', '''__atomic_store_n(&dcs.want, DCS_NO_REQUEST, __ATOMIC_RELEASE);
	dcs.state = DCS_START;''')
    dcs = replace_once(dcs, 'value = value < DCS_PANEL_MIN ?',
                       'value = value != 0 && value < DCS_PANEL_MIN ?')
    dcs = replace_once(dcs, 'uint64_t now, next, settle;', '''uint64_t now, next, settle;
	bool wake = false;''')
    dcs = replace_once(dcs, 'want != 0 && want != dcs.sent',
                       'want != DCS_NO_REQUEST && (want != dcs.sent || (want == 0 && !dcs.writes))')
    dcs = replace_once(dcs, '''			if (dcs_write(want, dcs.writes < DCS_LOGGED_WRITES || dcs.writes % 256 == 0) && dcs.canRead &&
			    dcs.checks < DCS_CHECKS) {''', r'''			bool sent = dcs_write(want, dcs.writes < DCS_LOGGED_WRITES || dcs.writes % 256 == 0);
			if (sent) {
				bool dark = dcs.sent == 0;
				bool previous = __atomic_exchange_n(&dada_blanked, dark, __ATOMIC_ACQ_REL);
				wake = previous && !dark;
				if (previous != dark) {
					redwood_tl("D123 panel dark=%u dbv=%u\n", (unsigned)dark, dcs.sent);
				}
			}
			if (sent && dcs.canRead && dcs.checks < DCS_CHECKS) {''')
    # Never acquire display client locks under the DSI sender lock. A wake
    # must also interrupt the long dark waits in the existing worker threads.
    dcs = replace_once(dcs, '''	IOLockUnlock(dcs.lock);
}

/* DCS_SETTLE_MS''', '''	IOLockUnlock(dcs.lock);
	if (wake) {
		hakios_dada_cpu_panel_wake();
		redwood_adsp_panel_wake();
		mpss_m1_panel_wake();
		hakios_fb_panel_wake();
	}
}

/* DCS_SETTLE_MS''')
    dcs = replace_once(dcs, 'return !dada_o3_scan_ready() || dcs.state == DCS_FAILED || dcs.state == DCS_OFF;',
                       '''return __atomic_load_n(&dada_blanked, __ATOMIC_ACQUIRE) ||
	    !dada_o3_scan_ready() || dcs.state == DCS_FAILED || dcs.state == DCS_OFF;''')
    dcs = replace_once(dcs, 'return __atomic_load_n(&dcs.want, __ATOMIC_ACQUIRE);',
                       '''uint32_t want = __atomic_load_n(&dcs.want, __ATOMIC_ACQUIRE);
	return want == DCS_NO_REQUEST ? 0 : want;''')
    (work / dcs_path.name).write_text(dcs, encoding='utf-8')
    # Keep startup and DCS errors out of the 0.5 Hz path.
    return replace_once(source, 'uint64_t period_ns = fb_vsync_period_ns(false, refreshHz());',
                        '''bool blanked = __atomic_load_n(&dada_blanked, __ATOMIC_ACQUIRE);
	uint64_t period_ns = fb_vsync_period_ns(blanked, refreshHz());''')
