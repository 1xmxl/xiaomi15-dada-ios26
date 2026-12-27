from dada_ovx9100 import camera_header


CAMERA_SHA = 'eecfbdd8b71f9686bf79668b5eb7c4dd1d1812cf9bd691cd5743d83ffdc35b45'

BUS_OPERATIONS = r'''static bool
i2c_release_clock(void)
{
	line(PIN_SCL, true);
	for (unsigned attempt = 0; attempt < 100; attempt++) {
		if (level(PIN_SCL)) {
			half_bit();
			return true;
		}
		half_bit();
	}
	return false;
}

static bool
i2c_start(void)
{
	line(PIN_SDA, true);
	half_bit();
	if (!i2c_release_clock() || !level(PIN_SDA)) {
		return false;
	}
	line(PIN_SDA, false);
	half_bit();
	line(PIN_SCL, false);
	half_bit();
	return true;
}

static bool
i2c_stop(void)
{
	line(PIN_SCL, false);
	line(PIN_SDA, false);
	half_bit();
	bool clock_high = i2c_release_clock();
	line(PIN_SDA, true);
	half_bit();
	return clock_high && level(PIN_SDA);
}

static bool
i2c_bit(bool out, bool *in)
{
	line(PIN_SDA, out);
	half_bit();
	if (!i2c_release_clock()) {
		return false;
	}
	*in = level(PIN_SDA);
	line(PIN_SCL, false);
	half_bit();
	return true;
}

static bool
i2c_write(uint8_t byte)
{
	bool high;
	for (int bit = 7; bit >= 0; bit--) {
		if (!i2c_bit((byte >> bit) & 1, &high)) {
			return false;
		}
	}
	return i2c_bit(true, &high) && !high;
}

static bool
i2c_read(bool more, uint8_t *value)
{
	uint8_t byte = 0;
	bool high;
	for (unsigned bit = 0; bit < 8; bit++) {
		if (!i2c_bit(true, &high)) {
			return false;
		}
		byte = (uint8_t)(byte << 1 | high);
	}
	if (!i2c_bit(!more, &high)) {
		return false;
	}
	*value = byte;
	return true;
}

static bool
i2c_recover(void)
{
	line(PIN_SDA, true);
	if (!i2c_release_clock()) {
		return false;
	}
	for (unsigned pulse = 0; pulse < 9 && !level(PIN_SDA); pulse++) {
		line(PIN_SCL, false);
		half_bit();
		if (!i2c_release_clock()) {
			return false;
		}
	}
	return i2c_stop();
}

static bool
sensor_read(uint8_t addr, uint16_t reg, bool word, uint16_t *value)
{
	uint8_t first, second = 0;
	bool ok = i2c_start() && i2c_write((uint8_t)(addr << 1)) &&
	    i2c_write((uint8_t)(reg >> 8)) && i2c_write((uint8_t)reg) &&
	    i2c_start() && i2c_write((uint8_t)(addr << 1 | 1)) &&
	    i2c_read(word, &first) && (!word || i2c_read(false, &second));
	if (!i2c_stop() || !ok) {
		return false;
	}
	*value = word ? (uint16_t)(first << 8 | second) : first;
	return true;
}

'''

SENSOR_OPERATIONS = r'''static bool
sensor_write8(uint16_t address, uint8_t value)
{
	bool ok = i2c_start() && i2c_write(SENSOR_ADDR << 1) &&
	    i2c_write((uint8_t)(address >> 8)) && i2c_write((uint8_t)address) && i2c_write(value);
	return i2c_stop() && ok;
}

static bool
sensor_program(const struct ovx9100_write *table, size_t count)
{
	for (size_t index = 0; index < count; index++) {
		const struct ovx9100_write *entry = &table[index];
		if (!sensor_write8(entry->address, entry->value)) {
			say("OVX9100 programming failed at write %zu (register %#06x)\n", index, entry->address);
			return false;
		}
		uint32_t wait_us = entry->delay_us;
		if (entry->address == 0x0103 && wait_us < 5000) {
			wait_us = 5000;
		}
		if (wait_us) {
			us(wait_us);
		}
	}
	return true;
}

static bool
sensor_configure_preview(bool ofilm)
{
	const struct ovx9100_write *initial = ofilm ? ovx9100_ofilm_init : ovx9100_sunny_init;
	size_t count = ofilm ? sizeof(ovx9100_ofilm_init) / sizeof(*initial) : sizeof(ovx9100_sunny_init) / sizeof(*initial);
	bool programmed = sensor_program(initial, count) &&
	    sensor_program(ovx9100_mode24, sizeof(ovx9100_mode24) / sizeof(*initial));
	bool stopped = sensor_program(ovx9100_stop, sizeof(ovx9100_stop) / sizeof(*initial));
	uint16_t width = 0, height = 0, stream = 0;
	if (!programmed || !stopped || !sensor_read(SENSOR_ADDR, 0x0100, false, &stream) || (stream & 1) ||
	    !sensor_read(SENSOR_ADDR, 0x3808, true, &width) || !sensor_read(SENSOR_ADDR, 0x380a, true, &height)) {
		say("OVX9100 %s preview initialization failed\n", ofilm ? "OFilm" : "Sunny");
		return false;
	}
	bool verified = width == 2560 && height == 1920;
	say("OVX9100 %s standby preview: %u x %u (%s)\n", ofilm ? "OFilm" : "Sunny", width, height,
	    verified ? "readback OK" : "readback mismatch");
	return verified;
}

static bool
sensor_stream_state(bool enabled)
{
	uint16_t stream = 0;
	return sensor_read(SENSOR_ADDR, 0x0100, false, &stream) && (stream & 1u) == (uint16_t)enabled;
}

static void
sensor_probe_stream(void)
{
	bool started = sensor_program(ovx9100_start, sizeof(ovx9100_start) / sizeof(*ovx9100_start)) &&
	    sensor_stream_state(true);
	if (started) {
		uint64_t deadline;
		clock_interval_to_deadline(120, NSEC_PER_MSEC, &deadline);
		if (assert_wait_deadline((event_t)&pin_page, THREAD_UNINT, deadline) == THREAD_WAITING) {
			thread_block(THREAD_CONTINUE_NULL);
		}
	}
	bool stopped = sensor_program(ovx9100_stop, sizeof(ovx9100_stop) / sizeof(*ovx9100_stop)) &&
	    sensor_stream_state(false);
	if (!stopped && i2c_recover()) {
		stopped = sensor_write8(0x0100, 0) && sensor_stream_state(false);
	}
	say("OVX9100 stream control: start=%s stop=%s\n", started ? "readback OK" : "failed",
	    stopped ? "readback OK" : "failed; powering down");
}

'''


def camera_source(source, replace_once):
    source = replace_once(source, '#include <kern/thread.h>', '#include <kern/sched_prim.h>\n#include <kern/thread.h>')
    start = source.index('static void\ni2c_start(void)')
    end = source.index('/* ---- the sensor\'s power', start)
    source = source[:start] + BUS_OPERATIONS + camera_header() + '\n' + SENSOR_OPERATIONS + source[end:]
    source = replace_once(source, 'static vm_offset_t mclkcc;', '''static vm_offset_t mclkcc;
static const unsigned camera_bus_pins[] = { PIN_SDA, PIN_SCL };
static uint32_t saved_bus_config[sizeof(camera_bus_pins) / sizeof(camera_bus_pins[0])];
static uint32_t saved_bus_output[sizeof(camera_bus_pins) / sizeof(camera_bus_pins[0])];
static const uint32_t mclk_offsets[] = { MCLK1_CMD, MCLK1_CFG, MCLK1_CBCR, 0x40f8, 0x4100, 0x410c };
static uint32_t saved_mclk[sizeof(mclk_offsets) / sizeof(mclk_offsets[0])];
static bool mclk_owned, bob2_touched;''')
    start = source.index('\t{\n\t\t/* (a test: MCLK0')
    end = source.index('\tsay("MCLK1: cmd', start)
    source = source[:start] + source[end:]
    start = source.index('\t{\n\t\tuint32_t wait_s = 40;')
    end = source.index('\tsay("the wide sensor (OVX9100)', start)
    source = source[:start] + r'''	uint32_t cellular = 0;
	(void)PE_parse_boot_argn("bdata", &cellular, sizeof(cellular));
	uint32_t wait_s = cellular ? 90 : 40;
	(void)PE_parse_boot_argn("dadacam_delay", &wait_s, sizeof(wait_s));
	if (wait_s > 120) {
		wait_s = 120;
	}
	if (wait_s) {
		delay_for_interval(wait_s * 1000, NSEC_PER_MSEC);
	}
	say("Dada wide probe starting after %u s\n", wait_s);
''' + source[end:]
    start = source.index('static void\ngcc_camera_branches(void)')
    end = source.index('static bool\nmclk(bool on)', start)
    source = source[:start] + r'''static bool
gcc_camera_branches(void)
{
	static const uint32_t ahb_branches[] = { 0xa0004, 0x26004 };
	const uint32_t xo_branch = 0x26034;
	vm_offset_t gcc = ml_io_map(GCC_PHYS, 0x200000);
	if (!gcc) {
		return false;
	}
	for (unsigned index = 0; index < sizeof(ahb_branches) / sizeof(ahb_branches[0]); index++) {
		vm_offset_t branch = gcc + ahb_branches[index];
		uint32_t before = rd(branch);
		if (before == UINT32_MAX) {
			return false;
		}
		wr(branch, (before | 1u) & ~(hwctl_off ? 2u : 0u));
		uint32_t after = rd(branch);
		say("GCC AHB vote %#x: %#x -> %#x\n", ahb_branches[index], before, after);
		if (after == UINT32_MAX || !(after & 1u)) {
			return false;
		}
	}
	vm_offset_t branch = gcc + xo_branch;
	uint32_t before = rd(branch);
	if (before == UINT32_MAX) {
		return false;
	}
	wr(branch, (before | 1u) & ~(hwctl_off ? 2u : 0u));
	for (unsigned attempt = 0; attempt < 100 && (rd(branch) & (1u << 31)); attempt++) {
		us(10);
	}
	uint32_t after = rd(branch);
	say("GCC XO vote %#x: %#x -> %#x\n", xo_branch, before, after);
	return after != UINT32_MAX && (after & ((1u << 31) | 1u)) == 1u;
}

''' + source[end:]
    source = replace_once(source, '''	if (!on) {
		wr(mclkcc + MCLK1_CBCR, rd(mclkcc + MCLK1_CBCR) & ~1u);
		wr(mclkcc + MCLK1_CMD, rd(mclkcc + MCLK1_CMD) & ~2u);
		pin_out(PIN_MCLK, false);
		return true;
	}''', '''	if (!mclkcc) {
		return false;
	}
	if (!on) {
		if (!mclk_owned) {
			return true;
		}
		wr(mclkcc + MCLK1_CBCR, rd(mclkcc + MCLK1_CBCR) & ~1u);
		pin_out(PIN_MCLK, false);
		wr(mclkcc + MCLK1_CFG, saved_mclk[1]);
		wr(mclkcc + MCLK1_CMD, saved_mclk[0] | 1u);
		for (unsigned attempt = 0; attempt < 100 && (rd(mclkcc + MCLK1_CMD) & 1u); attempt++) {
			us(10);
		}
		if (rd(mclkcc + MCLK1_CMD) & 1u) {
			say("MCLK1 restore timed out\\n");
			return false;
		}
		for (unsigned index = 2; index < sizeof(mclk_offsets) / sizeof(mclk_offsets[0]); index++) {
			wr(mclkcc + mclk_offsets[index], saved_mclk[index]);
		}
		mclk_owned = false;
		return true;
	}
	for (unsigned index = 0; index < sizeof(mclk_offsets) / sizeof(mclk_offsets[0]); index++) {
		saved_mclk[index] = rd(mclkcc + mclk_offsets[index]);
		if (saved_mclk[index] == UINT32_MAX) {
			return false;
		}
	}
	if ((saved_mclk[0] & 3u) || (saved_mclk[2] & 1u)) {
		say("MCLK1 already in use\\n");
		return false;
	}
	mclk_owned = true;''')
    source = replace_once(source, '\twr(mclkcc + MCLK1_CBCR, rd(mclkcc + MCLK1_CBCR) | 1);',
                          '''	if (rd(mclkcc + MCLK1_CMD) & 1) {
		say("MCLK1 update timed out\\n");
		return false;
	}
	wr(mclkcc + MCLK1_CBCR, rd(mclkcc + MCLK1_CBCR) | 1);''')
    source = replace_once(source, 'power_down(void)\n{\n\t(void)mclk(false);',
                          '''power_down(bool mclk_touched, bool digital, bool io)
{
	bool released = !mclk_touched || mclk(false);''')
    source = replace_once(source, '''	(void)hakios_rpmh_regulator("ldoi1", 0, false, 0);
	(void)hakios_rpmh_regulator("ldob10", 0, false, 0);''', '''	if (digital) {
		released = hakios_rpmh_regulator("ldoi1", 0, false, 0) && released;
	}
	if (io) {
		released = hakios_rpmh_regulator("ldob10", 0, false, 0) && released;
	}''')
    source = replace_once(source, '\tsay("the wide sensor powered down\\n");', '''	if (bob2_touched) {
		released = hakios_rpmh_regulator("bobb2", 0, false, 0) && released;
		us(2000);
	}
	say("OVX9100 resource release: %s\\n", released ? "complete" : "incomplete");''')
    source = replace_once(source, 'camera_thread(void *arg __unused, wait_result_t w __unused)',
                          'camera_thread(void *arg, wait_result_t w __unused)')
    source = replace_once(source, '\tbool ok;\n\n\t(void)PE_parse_boot_argn("dadacam_keep"',
                          '''	bool ok, io = false, digital = false;
	uint32_t mode = (uint32_t)(uintptr_t)arg;
	static const unsigned pins[] = { PIN_SDA, PIN_SCL, PIN_MCLK, PIN_RESET, PIN_VANA };

	(void)PE_parse_boot_argn("dadacam_keep"''')
    source = replace_once(source, '\tsay("Dada wide probe starting after %u s\\n", wait_s);\n',
                          '''	say("Dada wide probe starting after %u s\\n", wait_s);
	for (unsigned index = 0; index < sizeof(pins) / sizeof(pins[0]); index++) {
		if (!pin(pins[index])) {
			say("GPIO %u could not be mapped\\n", pins[index]);
			return;
		}
	}
''')
    source = replace_once(source, '\tgcc_camera_branches();', '''	if (!gcc_camera_branches()) {
		say("Camera GCC clock could not start\\n");
		power_down(false, digital, io);
		return;
	}''')
    source = replace_once(source, '''	ok = hakios_rpmh_regulator("ldob10", 1800, true, 7) && ok;
	us(1000);
	ok = hakios_rpmh_regulator("ldoi1", 1200, true, 7) && ok;
	us(1000);
	say("supplies: %s\\n", ok ? "BOB2, VANA, VIO, VDIG on" : "NOT ALL VOTED");
''', '''	if (ok) {
		io = true;
		ok = hakios_rpmh_regulator("ldob10", 1800, true, 7);
		us(1000);
	}
	if (ok) {
		digital = true;
		ok = hakios_rpmh_regulator("ldoi1", 1200, true, 7);
		us(1000);
	}
	if (!ok) {
		say("Sensor rail vote failed\\n");
		power_down(false, digital, io);
		return;
	}
''')
    source = replace_once(source, '\tok = (skip & 1) ? true : hakios_rpmh_regulator("bobb2", 0, true, 0);',
                          '''	bob2_touched = !(skip & 1);
	ok = !bob2_touched || hakios_rpmh_regulator("bobb2", 0, true, 0);''')
    source = replace_once(source, '\t\t\tuint32_t before = rd(camcc + 0x1134c);',
                          '''			if (!camcc) {
				say("Camera clock controller could not be mapped\\n");
				power_down(false, digital, io);
				return;
			}
			uint32_t before = rd(camcc + 0x1134c);''')
    source = replace_once(source, '\tok = mclk(true) && ok;\n', '''	if (!mclk(true)) {
		say("MCLK1 could not start\\n");
		power_down(true, digital, io);
		return;
	}
''')
    source = replace_once(source, '\tif (sensor_read16(SENSOR_ADDR, CHIP_ID_REG, &id)) {', r'''	bool identified = sensor_read(SENSOR_ADDR, CHIP_ID_REG, true, &id);
	if (!identified) {
		bool recovered = i2c_recover();
		say("OVX9100 camera bus recovery: %s\n", recovered ? "retrying once" : "bus still held low");
		identified = recovered && sensor_read(SENSOR_ADDR, CHIP_ID_REG, true, &id);
	}
	if (identified) {''')
    source = replace_once(source, '''	line(PIN_SDA, true);
	line(PIN_SCL, true);
	half_bit();
	say("the bus at rest:''', '''	for (unsigned index = 0; index < sizeof(camera_bus_pins) / sizeof(camera_bus_pins[0]); index++) {
		vm_offset_t base = pin(camera_bus_pins[index]);
		saved_bus_config[index] = rd(base);
		saved_bus_output[index] = rd(base + 4);
	}
	line(PIN_SDA, true);
	line(PIN_SCL, true);
	half_bit();
	say("the bus at rest:''')
    source = replace_once(source, '''	/* the bus's pins back to CCI's function */
	pin_cfg(PIN_SDA, CFG_FUNC(1) | CFG_DRIVE(2));
	pin_cfg(PIN_SCL, CFG_FUNC(1) | CFG_DRIVE(2));''', '''	if (identified && id == CHIP_ID && mode > 1) {
		bool configured = sensor_configure_preview(mode == 2 || mode == 4);
		if (configured && mode >= 4) {
			sensor_probe_stream();
		}
	}
	for (unsigned index = 0; index < sizeof(camera_bus_pins) / sizeof(camera_bus_pins[0]); index++) {
		vm_offset_t base = pin(camera_bus_pins[index]);
		wr(base + 4, saved_bus_output[index] & 2u);
		wr(base, saved_bus_config[index]);
	}''')
    source = replace_once(source, '\tif (!keep) {\n\t\tpower_down();',
                          '\tif (!keep || !identified || id != CHIP_ID || mode > 1) {\n\t\tpower_down(true, digital, io);')
    source = replace_once(source, 'kernel_thread_start(camera_thread, NULL, &thread)',
                          'kernel_thread_start(camera_thread, (void *)(uintptr_t)level, &thread)')
    return replace_once(source, '''	if (!PE_parse_boot_argn("dadacam", &level, sizeof(level)) || level == 0) {''',
                        '''	if (!PE_parse_boot_argn("dadacam", &level, sizeof(level))) {
		(void)PE_parse_boot_argn("dcam", &level, sizeof(level));
	}
	if (level == 0 || level > 5) {''')
