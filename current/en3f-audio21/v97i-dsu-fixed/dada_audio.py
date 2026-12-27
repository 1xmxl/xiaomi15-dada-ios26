"""Dada-specific playback changes to the pinned v97i kernel sources."""
from pathlib import Path

from rebuild_display_kernel import playback_source, replace_once


HAL = Path(__file__).resolve().parents[1] / 'userland'


def prepare(work):
    header = 'dada_audio_route.h'
    (work / header).write_bytes((HAL / header).read_bytes())


def clock(source):
    # At 19.2 MHz the old integer divisor produced invalid microseconds
    # in the last 200000 ticks of every second.
    return replace_once(source, '(uint32_t)(abstime / rtclock_usec_divisor)',
                        '(uint32_t)((abstime * USEC_PER_SEC) / rtclock_sec_divisor)')


def amplifier(source):
    anchor = 'void hakios_dada_amp_power(bool on);'
    source = replace_once(source, anchor, r'''static bool receiver_only;
bool hakios_dada_amp_route(bool receiver);

/* Only the feeder selects the output, with both amplifiers powered off. */
bool
hakios_dada_amp_route(bool receiver)
{
	uint32_t gain = receiver ? 6u : CS35_GAIN_DB;
	uint32_t value;
	const uint8_t top = amps[1].address;
	if (receiver && !(amps_ready & 2u)) return false;
	for (unsigned i = 0; i < 2; i++) {
		if ((amps_ready & (1u << i)) &&
		    (!amp_read(amps[i].address, CS35_GLOBAL_ENABLES, &value) || (value & 1u))) return false;
	}
	if (amps_ready & 2u) {
		if (!amp_update(top, CS35_AMP_GAIN, 0x3e0u, gain << 5) ||
		    !amp_read(top, CS35_AMP_GAIN, &value) || (value & 0x3e0u) != (gain << 5)) return false;
	}
	hakios_dada_gpio_out(67, receiver);
	delay_for_interval(2, NSEC_PER_MSEC);
	receiver_only = receiver;
	say("D128 route receiver=%d gain=%u bottom=%d\n", receiver, gain, !receiver);
	return true;
}

''' + anchor)
    anchor = '\t\tif (on) {\n\t\t\t(void)(amp_update(a, CS35_ASP_ENABLES1,'
    return replace_once(source, anchor, '\t\tif (on && receiver_only && i == 0) continue;\n' + anchor)


def output(source):
    anchor = 'static int\naudio_open('
    source = replace_once(source, anchor, '''#include "dada_audio_route.h"
extern void hakios_dada_audio_route(uint32_t route, bool reset);

''' + anchor)
    close = 'audio_close(__unused dev_t dev, __unused int flags, __unused int devtype, __unused struct proc *p)\n{'
    source = replace_once(source, close, close + '\n\thakios_dada_audio_route(DADA_AUDIO_IDLE, true);')
    anchor = '\tif (command == REDWOOD_AUDIO_PATCH_SWIFT_CLOCK) {'
    return replace_once(source, anchor, '''	if (command == DADA_AUDIO_SET_ROUTE) {
		uint32_t route = *(const uint32_t *)data;
		if (route > DADA_AUDIO_IDLE) return EINVAL;
		hakios_dada_audio_route(route, false);
		return 0;
	}
''' + anchor)


def playback(source):
    source = playback_source(source)
    source = replace_once(source, '#define IN_FLIGHT               4               /* 80 ms ahead of the DSP */',
                          '#define IN_FLIGHT               2               /* at most 40 ms before a route change */')
    anchor = 'static uint32_t\nsink(const int16_t *frames, uint32_t count)'
    source = replace_once(source, anchor, r'''#include "dada_audio_route.h"
extern bool hakios_dada_amp_route(bool receiver);
static bool requested_receiver;
static uint32_t requested_output = DADA_AUDIO_IDLE;
void hakios_dada_audio_route(uint32_t route, bool reset);

void
hakios_dada_audio_route(uint32_t route, bool reset)
{
	bool receiver = route == DADA_AUDIO_RECEIVER;
	__atomic_store_n(&requested_output, route, __ATOMIC_RELEASE);
	lck_spin_lock(&ring_lock);
	if (reset || requested_receiver != receiver) {
		ring_tail = ring_head;
		requested_receiver = receiver;
	}
	bool wake = ring_waiting;
	lck_spin_unlock(&ring_lock);
	if (wake) thread_wakeup((event_t)&ring_head);
	say("D128 output receiver=%d reset=%d\n", receiver, reset);
}

''' + anchor)
    source = replace_once(source, 'if (ring_head == ring_tail) {',
                          'if (ring_head == ring_tail && requested_receiver == receiver) {')
    source = replace_once(source, 'wait_for_playback(void)', 'wait_for_playback(bool receiver)')
    source = replace_once(source, 'wait_for_playback();', 'wait_for_playback(receiver);')
    source = replace_once(source, 'return warm && pending < 2;', 'return warm && pending == 0;')
    source = replace_once(source, 'fill_period(uint32_t slot)', 'fill_period(uint32_t slot, bool receiver)')
    source = replace_once(source, '\tavailable = ring_head - ring_tail;',
                          '\tavailable = requested_receiver == receiver ? ring_head - ring_tail : 0;')
    source = replace_once(source, '\t\tout[2 * i] = l;', '''		if (receiver) {
			/* Right I2S slot only. Limit the mono mix by another 12 dB. */
			r = (int16_t)(((int32_t)l + r) / 8);
			l = 0;
		}
		out[2 * i] = l;''')
    source = replace_once(source, 'bool amps_on = false;', 'bool amps_on = false, receiver = false;')
    anchor = '\t\t\tif (!playback_ready(sent_count - done_count, amps_on && quiet < QUIET_PERIODS)) break;'
    source = replace_once(source, anchor, r'''			lck_spin_lock(&ring_lock);
			bool requested = requested_receiver;
			lck_spin_unlock(&ring_lock);
			if (requested != receiver) {
				if (amps_on) {
					hakios_dada_amp_power(false);
					amps_on = false;
				}
				if (sent_count != done_count) break;
				if (!hakios_dada_amp_route(requested)) {
					say("D128 route failed, output muted\n");
					(void)tsleep(&ring_head, PZERO, "ampwait", MAX(1, hz / 4));
					continue;
				}
				receiver = requested;
				quiet = QUIET_PERIODS;
			}
''' + anchor)
    source = replace_once(source, 'fill_period(next % SLOTS);', 'fill_period(next % SLOTS, receiver);')
    anchor = 'static vm_offset_t swrm, txm;'
    source = replace_once(source, anchor, anchor + r'''
static uint32_t mic_normal_db, mic_current_db;

/* Update the TX decimator before any 16-bit samples can clip. Only the
 * capture thread touches TX registers and only after SoundWire is up. */
static void
mic_update_gain(void)
{
	uint32_t output = __atomic_load_n(&requested_output, __ATOMIC_ACQUIRE);
	uint32_t db = output == DADA_AUDIO_SPEAKER && (int32_t)mic_normal_db > 0 ? 0 : mic_normal_db;
	if (mic_current_db == db) return;
	wr(txm + 0x040c, db);
	mic_current_db = db;
	say("D132 TX mic output=%u decimator=%d dB read=%#x\n", output, (int32_t)db, rd(txm + 0x040c));
}''')
    source = replace_once(source, '\twr(txm + 0x040c, vol);',
                          '\tmic_normal_db = mic_current_db = vol;\n\twr(txm + 0x040c, vol);')
    anchor = '\t\tif (!mic_session_active(session)) continue;'
    source = replace_once(source, anchor, anchor + '\n\t\tmic_update_gain();')
    anchor = '\t\twhile (!failed && mic_session_active(session)) {'
    return replace_once(source, anchor, anchor + '\n\t\t\tmic_update_gain();')


REPLACEMENTS = (
    (Path('bsd/dev/hakios_dada_amp.c'), 'b8244742665750582d22fc195dba8b71ff4585b2ece9b3650749c30c9be07081', amplifier),
    (Path('osfmk/arm/rtclock.c'), 'b6da8a474428cab75ca8ff1f4295ae84b4c5eb5d96e2a5d2749a59cc6cc5febf', clock),
)
