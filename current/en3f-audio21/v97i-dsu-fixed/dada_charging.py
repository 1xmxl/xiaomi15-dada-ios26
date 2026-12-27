ADSP_SHA = '80b91f4e0da07a3780fa15e55d42dd5241601a546bd8e79049db6695c19037bd'
GAUGE_SHA = '51124352d07eb8714faea9349482ae447a6cf8e7385a5ecca18987ca91db49d8'

CHARGE_STATUS = '''int32_t
hakios_dada_battery_status(bool external, bool current_valid, int32_t net_ma, bool full)
{
	if (!external) {
		return 2;
	}
	if (!current_valid) {
		return 0;
	}
	/* BQ27Z561 readings near zero fluctuate when the system runs on USB. */
	if (net_ma >= 50) {
		return 1;
	}
	return full && net_ma > -50 ? 4 : 3;
}
'''


def adsp_source(source, replace_once, usb_telemetry=False, usb_charge=False):
    source = replace_once(source, '#define MCA_PACK_TBAT           0x202a',
                          '#define MCA_PACK_TBAT           0x202a\n#define MCA_USB_VBUS            0x20002')
    source = replace_once(source, 'static void\nbattmgr_input(', '''extern int32_t hakios_dada_battery_status(bool external, bool current_valid, int32_t net_ma, bool full);
extern void hakios_dada_mca_report(const struct redwood_battery_state *state);

static void
battmgr_input(''')
    setup = '''		battmgr_chgr_probe_ro();
		lck_mtx_lock(&battmgr_lock);
		battmgr.event_driven = 1u;
		lck_mtx_unlock(&battmgr_lock);
		bool woken = false, battmgr_soon = false;
		int32_t prev_ext = -1, prev_status = -1;
		uint32_t prev_real_type = 0, prev_vmax = 0, prev_cmax = 0;
'''
    source = replace_once(source, setup, '')
    source = replace_once(source, '\tfor (unsigned round = 0; xiaomi_mca &&',
                          setup.replace('\t\tbattmgr_chgr_probe_ro();', '''		if (!xiaomi_mca) {
			battmgr_chgr_probe_ro();
		}''') + '\tfor (unsigned round = 0; xiaomi_mca &&')
    source = replace_once(source, '''		bool gauge = false;
		bool electrical = mca_get(MCA_PACK_VBAT, &mv) && mca_get(MCA_PACK_IBAT, &ma);
		bool temperature = mca_get(MCA_PACK_TBAT, &deg);
		bool good = electrical && temperature && deg > 0 && deg < 100 &&
		    mca_get(MCA_CHG_STATUS, &status);''', '''		bool gauge = false;
		int32_t net_ma = 0;
		bool voltage = mca_get(MCA_PACK_VBAT, &mv) && mv > 0 && mv <= 5000u;
		bool temperature = mca_get(MCA_PACK_TBAT, &deg);
		bool bus_valid = mca_get(MCA_USB_VBUS, &bus) && bus <= 50000000u;
		bool good = voltage && temperature && deg > 0 && deg < 100 && bus_valid;''')
    source = replace_once(source, '\n\t\t(void)mca_get(0x20002, &bus);\n\t\tif (good) {',
                          '\n\t\tif (good) {')
    source = replace_once(source, '''			if (status == 4) {
				percent = 10000;
			}
''', '')
    source = replace_once(source, '''				int32_t current;

				if (hakios_dada_gauge_read(&soc, &remaining, &full, &design, &cycles, &current)) {''', '''
				if (hakios_dada_gauge_read(&soc, &remaining, &full, &design, &cycles, &net_ma)) {''')
    source = replace_once(source, '\t\t\tb.current_ua = (int32_t)ma * 1000;',
                          '\t\t\tb.current_ua = net_ma * 1000;')
    source = replace_once(source, '''			b.present = true;
			b.external = bus > 4000000;
			b.status = (int32_t)status;''', '''			b.present = true;
			b.external = bus > 4000000u;
			b.status = hakios_dada_battery_status(b.external, gauge, net_ma, percent == 10000u);''')
    start = source.index('\t\t\tb.usb_voltage_uv = (int32_t)bus;')
    end = source.index('\t}\n\tfor (unsigned round = 0; !xiaomi_mca &&', start)
    tail = '''			b.usb_voltage_uv = b.external ? (int32_t)bus : 0;
			hakios_dada_mca_report(&b);
		}
		battmgr_soon = good && (b.external != prev_ext || b.status != prev_status);
		if (battmgr_soon) {
			prev_ext = b.external;
			prev_status = b.status;
		}
		bool panel_dark = (hakios_dada_panel_is_off != NULL && hakios_dada_panel_is_off());
		if (round < 3 || round % 6 == 0 || battmgr_soon || !good) {
			bool mca_current_valid = mca_get(MCA_PACK_IBAT, &ma);
			bool mca_status_valid = mca_get(MCA_CHG_STATUS, &status);
			tell("adsp: battmgr: dada battery sample=%u pack_mv=%u gauge=%u net_ma=%d temp_c=%u "
			    "vbus_uv=%u usb=%d status=%d soc=%u.%02u%% mca_current=%d/%u mca_status=%u/%u\\n",
			    (unsigned)good, mv, (unsigned)gauge, net_ma, deg, bus, b.external, b.status, percent / 100,
			    percent % 100, (int32_t)ma, (unsigned)mca_current_valid, status, (unsigned)mca_status_valid);
		}
		woken = battmgr_wait(battmgr_poll_interval_ms(good, battmgr_soon, woken, panel_dark));
'''
    source = source[:start] + tail + source[end:]
    if usb_telemetry:
        source = mca_usb_source(source, replace_once)
    if usb_charge:
        source = mca_charge_source(source, replace_once)
    return source


def mca_usb_source(source, replace_once):
    source = replace_once(source, '#define MCA_USB_VBUS            0x20002', '''#define MCA_USB_VBUS            0x20002
#define MCA_USB_IBUS            0x20004
#define MCA_USB_REAL_TYPE       0x2000c
#define MCA_USB_INPUT_LIMIT     0x2008''')
    source = replace_once(source, 'static void\nbattmgr_thread(', '''static int32_t
dada_mca_usb_type(uint32_t type)
{
	switch (type) {
	case 1: return 1;
	case 2: return 3;
	case 3: return 2;
	case 9: return 5;
	case 10: case 11: return 6;
	case 12: return 8;
	default: return 0;
	}
}

static void
battmgr_thread(''')
    return replace_once(source, '''			b.usb_voltage_uv = b.external ? (int32_t)bus : 0;
			hakios_dada_mca_report(&b);''', '''			if (b.external) {
				uint32_t type = 0, input_ua = 0, limit_ma = 0;
				bool type_valid = mca_get(MCA_USB_REAL_TYPE, &type) && type < 16u;
				bool input_valid = mca_get(MCA_USB_IBUS, &input_ua) && input_ua <= 10000000u;
				bool limit_valid = mca_get(MCA_USB_INPUT_LIMIT, &limit_ma) && limit_ma <= 10000u;
				uint32_t fresh_bus = 0;
				if (mca_get(MCA_USB_VBUS, &fresh_bus) && fresh_bus <= 50000000u) {
					bus = fresh_bus;
				}
				b.external = bus > 4000000u;
				b.status = hakios_dada_battery_status(b.external, gauge, net_ma, percent == 10000u);
				if (b.external) {
					b.usb_voltage_uv = (int32_t)bus;
					b.usb_type = type_valid ? dada_mca_usb_type(type) : 0;
					b.usb_current_ua = limit_valid ? (int32_t)limit_ma * 1000 : 0;
				}
				if (round < 3 || round % 6 == 0 || b.external != prev_ext || b.status != prev_status ||
				    (type_valid && type != prev_real_type)) {
					tell("adsp: battmgr: dada USB vbus_uv=%u type=%u/%u input_ua=%u/%u limit_ma=%u/%u net_ma=%d\\n",
					    bus, type, (unsigned)type_valid, input_ua, (unsigned)input_valid,
					    limit_ma, (unsigned)limit_valid, net_ma);
				}
				if (type_valid) {
					prev_real_type = type;
				}
			}
			hakios_dada_mca_report(&b);''')


def mca_charge_source(source, replace_once):
    # The Xiaomi response carries result, sequence and a property-specific
    # payload. Never let a truncated MCA answer fall into the Qualcomm path.
    source = replace_once(source, '#define MCA_READ                1', '''#define MCA_READ                1
#define MCA_WRITE               2
#define MCA_CHG_ENABLE          0x2003u
#define MCA_INPUT_SUSPEND       0x2019u
#define MCA_PDOS                0x21011u''')
    anchor = 'static void\nbattmgr_input(const uint8_t *data, uint32_t length)'
    source = replace_once(source, anchor, '''static bool
mca_read_value(uint32_t property, const uint8_t *payload, uint32_t length, uint32_t *out)
{
	if (property == MCA_CHG_ENABLE || property == MCA_INPUT_SUSPEND) {
		if (length < 1 || payload[0] > 1U) return false;
		*out = payload[0];
		return true;
	}
	if (property == MCA_PDOS) {
		/* First fixed 5 V PDO is min mV, max mV, max mA. */
		uint32_t pdo[3];
		if (length < sizeof(pdo)) return false;
		memcpy(pdo, payload, sizeof(pdo));
		if (pdo[0] != 5000U || pdo[1] != 5000U || !pdo[2] || pdo[2] > 5000U) return false;
		*out = pdo[2];
		return true;
	}
	if (length < sizeof(*out)) return false;
	memcpy(out, payload, sizeof(*out));
	return true;
}

''' + anchor)
    # Xiaomi puts the sequence, not an error, in words[2]. Do not print
    # a raw packet for each successful read on the periodic charging path.
    source = replace_once(source, '''		if (m.words[2] != 0u) {
			uint32_t w[10] = { 0 };''', '''		bool mca_reply = dada && (m.opcode == MCA_READ || m.opcode == MCA_WRITE);
		if (mca_reply ? m.words[1] != 0u : m.words[2] != 0u) {
			uint32_t w[10] = { 0 };''')
    source = replace_once(source, 'm.opcode == MCA_READ && length >= 0x18 + 4) {',
                          '''(m.opcode == MCA_READ || m.opcode == MCA_WRITE)) {
		if (m.type != BATTMGR_REQUEST || length < 24U) return;''')
    source = replace_once(source, 'memcpy(&battmgr.value, data + 0x18, 4);',
                          '''battmgr.value = 0;
		if (m.opcode == MCA_READ && !battmgr.result &&
		    !mca_read_value(battmgr.property, data + 24, length - 24U, &battmgr.value)) {
			battmgr.result = 1U;
		}''')
    source = replace_once(source, 'mca_get(uint32_t property, uint32_t *value)\n{',
                          'dada_mca_request(uint32_t op, uint32_t property, uint32_t *value)\n{')
    source = replace_once(source, 'q.opcode = MCA_READ;', '''q.opcode = op;
	if (op == MCA_WRITE) {
		if (property == MCA_CHG_ENABLE) q.data[0] = (uint8_t)*value;
		else memcpy(q.data, value, sizeof(*value));
	}''')
    source = replace_once(source, 'battmgr.opcode == MCA_READ && battmgr.property == property',
                          'battmgr.opcode == op && battmgr.property == property')
    source = replace_once(source, '''				*value = battmgr.value;
				bool ok = (battmgr.result == 0);''', '''				bool ok = (battmgr.result == 0);
				if (ok && op == MCA_READ) *value = battmgr.value;''')
    anchor = '/* One property asked for and its answer waited for (event-driven, a second at most); battmgr_thread alone calls it. */'
    source = replace_once(source, anchor, '''static bool
mca_get(uint32_t property, uint32_t *value)
{
	return dada_mca_request(MCA_READ, property, value);
}

extern bool hakios_dada_gauge_temperature(int32_t *deci_c);
#include "dada_mca_charge.h"

''' + anchor)
    anchor = '\tfor (unsigned round = 0; xiaomi_mca &&'
    source = replace_once(source, anchor, '''	struct dada_supply supply = { .band = -1 };
	unsigned reconnect_polls = 0;
''' + anchor)
    source = replace_once(source, '\t\tbool good = voltage && temperature && deg > 0 && deg < 100 && bus_valid;',
                          '''		bool good = voltage && temperature && (int32_t)deg >= -20 && (int32_t)deg <= 80 && bus_valid;
		bool status_ok = mca_get(MCA_CHG_STATUS, &status) && status <= DADA_DISABLED;
		bool sample_again = false;
		if (!good || bus <= 4000000U) {
			dada_supply_lost(&supply, bus_valid && bus <= 4000000U);
		}''')
    source = replace_once(source, 'return valid && deg > 0u && deg < 100u ?',
                          'return valid && (int32_t)deg >= -20 && (int32_t)deg <= 80 ?')
    source = replace_once(source, '\t\t\tbool mca_status_valid = mca_get(MCA_CHG_STATUS, &status);',
                          '''			bool mca_status_valid = status_ok;
			uint64_t sample_ns;
			absolutetime_to_nanoseconds(mach_absolute_time(), &sample_ns);''')
    source = replace_once(source, 'net_ma=%d temp_c=%u ', 'net_ma=%d temp_c=%d ')
    source = replace_once(source, '(unsigned)gauge, net_ma, deg, bus,', '(unsigned)gauge, net_ma, (int32_t)deg, bus,')
    source = replace_once(source, 'mca_status=%u/%u\\n',
                          'mca_status=%u/%u remaining_mah=%d up_ms=%llu panel_dark=%u\\n')
    source = replace_once(source, 'status, (unsigned)mca_status_valid);',
                          '''status, (unsigned)mca_status_valid,
			    gauge ? b.charge_uah / 1000 : -1, (unsigned long long)(sample_ns / 1000000U), (unsigned)panel_dark);''')
    # Use live temperature on both paths. The second thermometer is independent
    # of MCA and has finer resolution. Use the more restrictive of the two.
    start = source.index('\n\t\t\t{\n\t\t\t\t/*\n\t\t\t\t * The temperature told to iOS',
                         source.index('struct dada_supply supply'))
    end = source.index('\n\t\t\tb.present = true;', start)
    source = source[:start] + source[end:]
    start = source.index('\t\t\t\tuint32_t fresh_bus = 0;', source.index('struct dada_supply supply'))
    end = source.index('\t\t\t\tif (round < 3 || round % 6 == 0 || b.external != prev_ext', start)
    source = source[:start] + '''				int32_t gauge_deci = 0;
				int32_t temp = b.temperature_hundredths;
				bool have_temp = gauge && hakios_dada_gauge_temperature(&gauge_deci);
				int32_t gauge_temp = gauge_deci * 10 - 5;
				bool thermal_ok = have_temp && dada_charge_temperature(b.temperature_hundredths, gauge_temp, &temp);
				if (have_temp) b.temperature_hundredths = temp;
				if (round < 3 || round % 6 == 0 || !thermal_ok) {
					tell("D118 MCA thermal pack_c=%d bq_centi=%d valid=%u selected=%d allowed=%u state=%u/%u\\n",
					    (int32_t)deg, gauge_temp, (unsigned)have_temp, temp, (unsigned)thermal_ok,
					    status, (unsigned)status_ok);
				}
				sample_again = dada_supply_update(&supply, type_valid ? type : 0U, bus,
				    temp, mv, thermal_ok, status_ok ? status : 8U, limit_valid, limit_ma);
				/* A write can race an unplug. Re-sample the active state and limit
				 * before publishing. Never report a requested current as measured. */
				status_ok = mca_get(MCA_CHG_STATUS, &status) && status <= DADA_DISABLED;
				limit_valid = mca_get(MCA_USB_INPUT_LIMIT, &limit_ma) && limit_ma <= 10000U;
				bus_valid = mca_get(MCA_USB_VBUS, &bus) && bus <= 50000000U;
				b.external = bus_valid && bus > 4000000U;
				if (!b.external || !status_ok || !limit_valid) {
					dada_supply_lost(&supply, bus_valid && !b.external);
					sample_again = true;
				}
				b.status = dada_report_status(b.external, status_ok ? status : 8U, gauge,
				    net_ma, percent == 10000U);
				if (b.external) {
					b.usb_voltage_uv = (int32_t)bus;
					b.usb_type = type_valid ? dada_mca_usb_type(type) : 0;
					b.usb_current_ua = limit_valid ? (int32_t)limit_ma * 1000 : 0;
				}
''' + source[end:]
    source = replace_once(source, '\t\t\t\tif (round < 3 || round % 6 == 0 || b.external != prev_ext',
                          '\t\t\t\tif (sample_again || round < 3 || round % 6 == 0 || b.external != prev_ext')
    source = replace_once(source, 'battmgr_soon = good && (b.external != prev_ext || b.status != prev_status);',
                          'battmgr_soon = sample_again || (good && (b.external != prev_ext || b.status != prev_status));')
    # Keep thermal supervision live with the display off, including failed stops.
    anchor = '\t}\n\tfor (unsigned round = 0; !xiaomi_mca &&'
    source = replace_once(source, '''		woken = battmgr_wait(battmgr_poll_interval_ms(good, battmgr_soon, woken, panel_dark));
''' + anchor, '''		uint32_t interval = battmgr_poll_interval_ms(good, battmgr_soon, woken, panel_dark);
		if (supply.applied || b.external) interval = MIN(interval, BATTMGR_IDLE_MS);
		/* Catch a computer-to-wall replug even if the panel is off and the
		 * vendor notification is throttled for 30 seconds. */
		if (b.external) reconnect_polls = 15;
		else if (reconnect_polls) {
			--reconnect_polls;
			interval = BATTMGR_SOON_MS;
		}
		if (supply.pending_stop || !good) interval = BATTMGR_SOON_MS;
		woken = battmgr_wait(interval);
	}
	if (xiaomi_mca && glink.up && glink.channel[CHANNEL_PMIC].open) {
		dada_supply_lost(&supply, true);
	}
	for (unsigned round = 0; !xiaomi_mca &&''')
    return source


def charge_gauge_source(source, replace_once):
    source = replace_once(source, '\tbool ok = read_word(CMD_TEMPERATURE, &raw);', '''	bool ok = read_word(CMD_TEMPERATURE, &raw);
	if (!ok || raw == 0xffffu) ok = read_word(CMD_TEMPERATURE, &raw);''')
    # The fallback worker publishes only plausible, unmodified gauge values.
    source = replace_once(source, 'if (ok && s <= 100) {\n\t\t*soc = s;',
                          '''if (ok && s <= 100 && f > 0 && f <= 10000 && r <= 10000 && d > 0 && d <= 10000) {
		*soc = s;''')
    source = replace_once(source, '\t\tif (ok && s <= 100) {\n\t\t\tstruct redwood_battery_state',
                          '''		if (ok && s <= 100 && mv >= 2500u && mv <= 5000u && tk >= 2331u && tk <= 3582u &&
		    full > 0 && full <= 10000 && rem <= 10000 && des > 0 && des <= 10000) {
			struct redwood_battery_state''')
    start = source.index('\t\t\tint32_t temp_c_hundredths =')
    end = source.index('\t\t\tb.percent_hundredths =', start)
    return source[:start] + '''			int32_t temp_c_hundredths = (int32_t)tk * 10 - 27315;
			int spmi_ext = spmi_charger_online();
''' + source[end:]


def gauge_source(source, replace_once):
    source = replace_once(source, 'volatile uint32_t hakios_dada_battmgr_reports = 0;\n', '')
    source = replace_once(source, '#include <mach/mach_types.h>',
                          '#include <mach/mach_time.h>\n#include <mach/mach_types.h>')
    source = replace_once(source, 'static LCK_MTX_DECLARE(gauge_lock, &gauge_group);', '''static LCK_MTX_DECLARE(gauge_lock, &gauge_group);
static LCK_MTX_DECLARE(gauge_report_lock, &gauge_group);
static uint64_t mca_report_expires;

int32_t hakios_dada_battery_status(bool external, bool current_valid, int32_t net_ma, bool full);
void hakios_dada_mca_report(const struct redwood_battery_state *state);

''' + CHARGE_STATUS + '''
void
hakios_dada_mca_report(const struct redwood_battery_state *state)
{
	lck_mtx_lock(&gauge_report_lock);
	clock_interval_to_deadline(45000u, NSEC_PER_MSEC, &mca_report_expires);
	redwood_battery_report(state);
	lck_mtx_unlock(&gauge_report_lock);
}''')
    source = replace_once(source, '''	/* Give ADSP battmgr 14 s to come up and own battery/USB reporting first. */
	delay_for_interval(14000, NSEC_PER_MSEC);
	bool announced = false;
	for (;;) {
		if (__atomic_load_n(&hakios_dada_battmgr_reports, __ATOMIC_ACQUIRE) != 0u) {
			/* ADSP battmgr is live and reporting; stop fallback thread cleanly. */
			thread_terminate(current_thread());
		}''', '''	uint64_t deadline;
	clock_interval_to_deadline(14000u, NSEC_PER_MSEC, &deadline);
	bool announced = false;
	for (;;) {
		lck_mtx_lock(&gauge_report_lock);
		while (mach_absolute_time() < MAX(deadline, mca_report_expires)) {
			(void)lck_mtx_sleep_deadline(&gauge_report_lock, LCK_SLEEP_DEFAULT,
			    (event_t)&mca_report_expires, THREAD_UNINT, MAX(deadline, mca_report_expires));
		}
		lck_mtx_unlock(&gauge_report_lock);''')
    source = replace_once(source, '\t\t\tb.status = b.external ? (s >= 100 ? 4 : 1) : 2;',
                          '\t\t\tb.status = hakios_dada_battery_status(b.external, true, ma, s == 100u);')
    source = replace_once(source, '''			if (b.external) {
				b.usb_type = 1;
				b.usb_voltage_uv = 5000000;
				b.usb_current_ua = 1500000;
			}
			redwood_battery_report(&b);
			if (!announced) {''', '''			lck_mtx_lock(&gauge_report_lock);
			bool publish = mach_absolute_time() >= mca_report_expires;
			if (publish) {
				redwood_battery_report(&b);
			}
			lck_mtx_unlock(&gauge_report_lock);
			if (publish && !announced) {''')
    return replace_once(source, '\t\tdelay_for_interval(10000, NSEC_PER_MSEC);',
                        '\t\tclock_interval_to_deadline(10000u, NSEC_PER_MSEC, &deadline);')
