#!/usr/bin/env python3
"""Camera Milestone 1 patch helper for fix34 (Xiaomi 15 / dada, SM8750).

Piggybacks strictly READ-ONLY sensor chip-ID readback inside existing
`dadacam_probe=1` (0 extra cmdline bytes!) after the initial read-only
pin/GCC/cmd_db probe:

1. Rear Wide `OVX9100` (sunny/ofilm, verified from dada.dtb & sensormodule):
   - I2C: CCI0 M1 bit-banged on (gpio115 SDA, gpio116 SCL), 7-bit addr 0x10
   - Rails: bobb2 -> gpio127=1 (VANA) -> ldob10 1800 mV (VIO) -> ldoi1 1200 mV (VDIG)
   - Clock: MCLK1 (gpio90 func 1, cambistmclkcc 0x401c/0x4020/0x4034)
   - Reset: gpio6 (eGPIO, high after MCLK) + 5 ms settle
   - Read-only ID: reg 0x300a == 0x5650 (plus 0x300c, 0x302a, 0x0100)
   - Zero sensor register writes; reverse power-down; leaves shared bobb2 on.

2. Front `OV32B40` (verified from dada.dtb & sensormodule):
   - I2C: QUPv3_2 SE1 bit-banged on (gpio4 SDA, gpio5 SCL), 7-bit addr 0x10
   - Rails: bobb2 -> ldom3 2800 mV (AVDD) -> ldom5 1800 mV (DOVDD) -> ldom1 1104 mV (DVDD)
     (NOTE: dada uses ldom1=1104 mV, NOT K90's 1200 mV!)
   - Clock: MCLK4 (gpio93 func 1, cambistmclkcc 0x4070/0x4074/0x4088)
   - Reset: gpio7 (eGPIO, high after MCLK) + 5 ms settle
   - Read-only ID: reg 0x300b == 0x3242 (plus 0x300a, 0x302a, 0x0100)
   - Zero sensor register writes; reverse power-down; restores saved bus pins.

Safety guards:
- Waits until 40 s post-boot (same RPMh race guard as camera_thread) unless
  overridden by dadacam_delay.
- Checks `hakios_rpmh_cmd_db_exists()` before voting every rail.
- Uses `hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_SPECTRA, ...)` for xo.lvl/mmcx.lvl.
- Tracks active state so `hakios_dada_camera_quiesce()` cleanly tears down on exit.
"""
from __future__ import annotations

import difflib
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
BASE_CAM = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i/bsd/dev/hakios_dada_camera.c'

M1_IDPROBE_CODE = r'''
/* ---- Camera Milestone 1: read-only OVX9100 + OV32B40 chip-ID readback ---- */
#define MCLK4_CMD               0x4070u
#define MCLK4_CFG               0x4074u
#define MCLK4_CBCR              0x4088u
#define FRONT_PIN_SDA           4u
#define FRONT_PIN_SCL           5u
#define FRONT_PIN_MCLK4         93u
#define FRONT_PIN_RESET         7u
#define FRONT_SENSOR_ADDR       0x10u
#define FRONT_CHIP_ID_REG       0x300bu
#define FRONT_CHIP_ID           0x3242u

static unsigned g_m1_sda = PIN_SDA;
static unsigned g_m1_scl = PIN_SCL;
static bool g_m1_xo_voted;
static bool g_m1_mmcx_voted;
static bool g_m1_bob2_voted;
static bool g_m1_wide_vana, g_m1_wide_io, g_m1_wide_dig, g_m1_wide_rst, g_m1_wide_mclk;
static bool g_m1_front_avdd, g_m1_front_iovdd, g_m1_front_dvdd, g_m1_front_rst, g_m1_front_mclk;
static bool g_m1_mclk_saved;
static uint32_t g_m1_saved_mclk1[3];
static uint32_t g_m1_saved_mclk4[3];
static uint32_t g_m1_saved_ctrl[3];
static bool g_m1_bus_saved[2];
static uint32_t g_m1_saved_bus_cfg[2][2];
static uint32_t g_m1_saved_bus_io[2][2];
static bool g_m1_gcc_saved;
static uint32_t g_m1_saved_gcc[3];

static void
m1_line(unsigned n, bool high)
{
	vm_offset_t base = pin(n);
	if (base == 0) {
		return;
	}
	wr(base + 4, 0);
	pin_cfg(n, CFG_PULL_UP | CFG_DRIVE(2) | (high ? 0 : CFG_OUTPUT));
}

static bool
m1_level(unsigned n)
{
	vm_offset_t base = pin(n);
	return base != 0 && (rd(base + 4) & 1u) != 0;
}

static bool
m1_i2c_release_scl(void)
{
	m1_line(g_m1_scl, true);
	for (unsigned i = 0; i < 100; i++) {
		if (m1_level(g_m1_scl)) {
			half_bit();
			return true;
		}
		half_bit();
	}
	return false;
}

static bool
m1_i2c_start(void)
{
	m1_line(g_m1_sda, true);
	half_bit();
	if (!m1_i2c_release_scl() || !m1_level(g_m1_sda)) {
		return false;
	}
	m1_line(g_m1_sda, false);
	half_bit();
	m1_line(g_m1_scl, false);
	half_bit();
	return true;
}

static bool
m1_i2c_stop(void)
{
	m1_line(g_m1_scl, false);
	m1_line(g_m1_sda, false);
	half_bit();
	bool scl_hi = m1_i2c_release_scl();
	m1_line(g_m1_sda, true);
	half_bit();
	return scl_hi && m1_level(g_m1_sda);
}

static bool
m1_i2c_bit(bool out, bool *in)
{
	m1_line(g_m1_sda, out);
	half_bit();
	if (!m1_i2c_release_scl()) {
		return false;
	}
	*in = m1_level(g_m1_sda);
	m1_line(g_m1_scl, false);
	half_bit();
	return true;
}

static bool
m1_i2c_write(uint8_t byte)
{
	bool high = false;
	for (int bit = 7; bit >= 0; bit--) {
		if (!m1_i2c_bit((byte >> bit) & 1u, &high)) {
			return false;
		}
	}
	return m1_i2c_bit(true, &high) && !high;
}

static bool
m1_i2c_read(bool more, uint8_t *out)
{
	uint8_t byte = 0;
	bool high = false;
	for (unsigned bit = 0; bit < 8; bit++) {
		if (!m1_i2c_bit(true, &high)) {
			return false;
		}
		byte = (uint8_t)((byte << 1) | (high ? 1u : 0u));
	}
	if (!m1_i2c_bit(!more, &high)) {
		return false;
	}
	*out = byte;
	return true;
}

static bool
m1_i2c_recover(void)
{
	m1_line(g_m1_sda, true);
	if (!m1_i2c_release_scl()) {
		return false;
	}
	for (unsigned p = 0; p < 9 && !m1_level(g_m1_sda); p++) {
		m1_line(g_m1_scl, false);
		half_bit();
		if (!m1_i2c_release_scl()) {
			return false;
		}
	}
	return m1_i2c_stop();
}

static bool
m1_read_reg(uint8_t addr, uint16_t reg, bool word, uint16_t *value, bool verbose)
{
	const char *stage = NULL;
	uint8_t first = 0, second = 0;
	if (!m1_i2c_start()) {
		stage = "start";
	} else if (!m1_i2c_write((uint8_t)(addr << 1))) {
		stage = "addr-w";
	} else if (!m1_i2c_write((uint8_t)(reg >> 8))) {
		stage = "reg-hi";
	} else if (!m1_i2c_write((uint8_t)reg)) {
		stage = "reg-lo";
	} else if (!m1_i2c_start()) {
		stage = "rep-start";
	} else if (!m1_i2c_write((uint8_t)((addr << 1) | 1u))) {
		stage = "addr-r";
	} else if (!m1_i2c_read(word, &first)) {
		stage = "data-hi";
	} else if (word && !m1_i2c_read(false, &second)) {
		stage = "data-lo";
	}
	bool stop_ok = m1_i2c_stop();
	if (stage != NULL || !stop_ok) {
		if (verbose) {
			say("m1: i2c fail sda=%u scl=%u addr=%#04x reg=%#06x stage=%s stop=%u in=(%u,%u)\n",
			    g_m1_sda, g_m1_scl, addr, reg, stage ? stage : "stop",
			    stop_ok ? 1u : 0u, m1_level(g_m1_sda) ? 1u : 0u, m1_level(g_m1_scl) ? 1u : 0u);
		}
		return false;
	}
	*value = word ? (uint16_t)((first << 8) | second) : first;
	return true;
}

static void
m1_bus_save(unsigned slot, unsigned sda, unsigned scl)
{
	if (slot >= 2 || g_m1_bus_saved[slot]) {
		return;
	}
	vm_offset_t ps = pin(sda), pc = pin(scl);
	if (ps == 0 || pc == 0) {
		return;
	}
	g_m1_saved_bus_cfg[slot][0] = rd(ps);
	g_m1_saved_bus_io[slot][0] = rd(ps + 4);
	g_m1_saved_bus_cfg[slot][1] = rd(pc);
	g_m1_saved_bus_io[slot][1] = rd(pc + 4);
	g_m1_bus_saved[slot] = true;
}

static void
m1_bus_restore(unsigned slot, unsigned sda, unsigned scl)
{
	if (slot >= 2 || !g_m1_bus_saved[slot]) {
		return;
	}
	vm_offset_t ps = pin(sda), pc = pin(scl);
	if (ps != 0) {
		wr(ps + 4, g_m1_saved_bus_io[slot][0] & 2u);
		wr(ps, g_m1_saved_bus_cfg[slot][0]);
	}
	if (pc != 0) {
		wr(pc + 4, g_m1_saved_bus_io[slot][1] & 2u);
		wr(pc, g_m1_saved_bus_cfg[slot][1]);
	}
	g_m1_bus_saved[slot] = false;
}

static bool
m1_mclk_set(uint32_t idx, bool on)
{
	uint32_t cmd_off = (idx == 4u) ? MCLK4_CMD : MCLK1_CMD;
	uint32_t cfg_off = (idx == 4u) ? MCLK4_CFG : MCLK1_CFG;
	uint32_t cbcr_off = (idx == 4u) ? MCLK4_CBCR : MCLK1_CBCR;
	unsigned gpio = (idx == 4u) ? FRONT_PIN_MCLK4 : PIN_MCLK;
	uint32_t *saved = (idx == 4u) ? g_m1_saved_mclk4 : g_m1_saved_mclk1;
	bool *touched = (idx == 4u) ? &g_m1_front_mclk : &g_m1_wide_mclk;

	if (mclkcc == 0) {
		mclkcc = ml_io_map(MCLKCC_PHYS, 0x10000);
	}
	if (mclkcc == 0) {
		say("m1: MCLK%u map failed\n", idx);
		return false;
	}
	if (!on) {
		if (!*touched) {
			return true;
		}
		wr(mclkcc + cbcr_off, rd(mclkcc + cbcr_off) & ~1u);
		for (unsigned i = 0; i < 100 && !(rd(mclkcc + cbcr_off) & (1u << 31)); i++) {
			us(10);
		}
		pin_out(gpio, false);
		wr(mclkcc + cfg_off, saved[1]);
		wr(mclkcc + cmd_off, saved[0] | 1u);
		for (unsigned i = 0; i < 100 && (rd(mclkcc + cmd_off) & 1u); i++) {
			us(10);
		}
		*touched = false;
		if (!g_m1_wide_mclk && !g_m1_front_mclk && g_m1_mclk_saved) {
			wr(mclkcc + 0x410cu, g_m1_saved_ctrl[2]);
			wr(mclkcc + 0x4100u, g_m1_saved_ctrl[1]);
			wr(mclkcc + 0x40f8u, g_m1_saved_ctrl[0]);
			g_m1_mclk_saved = false;
		}
		return true;
	}

	if (!g_m1_mclk_saved) {
		g_m1_saved_ctrl[0] = rd(mclkcc + 0x40f8u);
		g_m1_saved_ctrl[1] = rd(mclkcc + 0x4100u);
		g_m1_saved_ctrl[2] = rd(mclkcc + 0x410cu);
		if (g_m1_saved_ctrl[0] == UINT32_MAX || g_m1_saved_ctrl[1] == UINT32_MAX ||
		    g_m1_saved_ctrl[2] == UINT32_MAX) {
			say("m1: mclkcc ctrl read all-ones\n");
			return false;
		}
		g_m1_mclk_saved = true;
	}
	saved[0] = rd(mclkcc + cmd_off);
	saved[1] = rd(mclkcc + cfg_off);
	saved[2] = rd(mclkcc + cbcr_off);
	if (saved[0] == UINT32_MAX || saved[2] == UINT32_MAX) {
		say("m1: MCLK%u read all-ones\n", idx);
		return false;
	}
	if ((saved[0] & 3u) || (saved[2] & 1u)) {
		say("m1: MCLK%u already active (cmd=%#x cbcr=%#x)\n", idx, saved[0], saved[2]);
		return false;
	}
	*touched = true;
	wr(mclkcc + 0x40f8u, rd(mclkcc + 0x40f8u) | 1u);
	wr(mclkcc + 0x4100u, 0xfu);
	wr(mclkcc + 0x410cu, 0x3u);
	wr(mclkcc + cmd_off, rd(mclkcc + cmd_off) | 2u);
	wr(mclkcc + cfg_off, 0x00100001u); /* bi_tcxo 19.2 MHz / 1 */
	wr(mclkcc + cmd_off, rd(mclkcc + cmd_off) | 1u);
	for (unsigned i = 0; i < 100 && (rd(mclkcc + cmd_off) & 1u); i++) {
		us(10);
	}
	if (rd(mclkcc + cmd_off) & 1u) {
		say("m1: MCLK%u RCG update timeout\n", idx);
		(void)m1_mclk_set(idx, false);
		return false;
	}
	wr(mclkcc + cbcr_off, rd(mclkcc + cbcr_off) | 1u);
	for (unsigned i = 0; i < 100 && (rd(mclkcc + cbcr_off) & (1u << 31)); i++) {
		us(10);
	}
	bool running = (rd(mclkcc + cbcr_off) & (1u << 31)) == 0u;
	pin_cfg(gpio, CFG_FUNC(1) | CFG_DRIVE(2));
	unsigned ones = 0;
	for (unsigned i = 0; i < 1000; i++) {
		ones += rd(pin(gpio) + 4) & 1u;
	}
	say("m1: MCLK%u gpio%u %s (cmd=%#x cfg=%#x cbcr=%#x sample=%u/1000)\n",
	    idx, gpio, running ? "ON" : "STILL_OFF",
	    rd(mclkcc + cmd_off), rd(mclkcc + cfg_off), rd(mclkcc + cbcr_off), ones);
	if (!running) {
		(void)m1_mclk_set(idx, false);
	}
	return running;
}

static bool
m1_rail_exists(const char *name)
{
	extern bool hakios_rpmh_cmd_db_exists(const char *name) __attribute__((weak));
	if (hakios_rpmh_cmd_db_exists == NULL) {
		return false;
	}
	bool present = hakios_rpmh_cmd_db_exists(name);
	if (!present) {
		say("m1: rail %s missing from cmd_db\n", name);
	}
	return present;
}

static void
m1_teardown_wide(void)
{
	m1_bus_restore(0, PIN_SDA, PIN_SCL);
	if (g_m1_wide_mclk) {
		(void)m1_mclk_set(1u, false);
		us(1000);
	}
	if (g_m1_wide_rst) {
		pin_out(PIN_RESET, false);
		g_m1_wide_rst = false;
		us(1000);
	}
	if (g_m1_wide_dig) {
		(void)hakios_rpmh_regulator("ldoi1", 0, false, 0);
		g_m1_wide_dig = false;
	}
	if (g_m1_wide_io) {
		(void)hakios_rpmh_regulator("ldob10", 0, false, 0);
		g_m1_wide_io = false;
	}
	if (g_m1_wide_vana) {
		pin_out(PIN_VANA, false);
		g_m1_wide_vana = false;
	}
}

static void
m1_teardown_front(void)
{
	m1_bus_restore(1, FRONT_PIN_SDA, FRONT_PIN_SCL);
	if (g_m1_front_mclk) {
		(void)m1_mclk_set(4u, false);
		us(1000);
	}
	if (g_m1_front_rst) {
		pin_out(FRONT_PIN_RESET, false);
		g_m1_front_rst = false;
		us(1000);
	}
	if (g_m1_front_dvdd) {
		(void)hakios_rpmh_regulator("ldom1", 0, false, 0);
		g_m1_front_dvdd = false;
	}
	if (g_m1_front_iovdd) {
		(void)hakios_rpmh_regulator("ldom5", 0, false, 0);
		g_m1_front_iovdd = false;
	}
	if (g_m1_front_avdd) {
		(void)hakios_rpmh_regulator("ldom3", 0, false, 0);
		g_m1_front_avdd = false;
	}
}

static void
m1_quiesce(void)
{
	m1_teardown_front();
	m1_teardown_wide();
	if (g_m1_mmcx_voted) {
		(void)hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_SPECTRA, "mmcx.lvl", 0);
		g_m1_mmcx_voted = false;
	}
	if (g_m1_xo_voted) {
		(void)hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_SPECTRA, "xo.lvl", 0);
		g_m1_xo_voted = false;
	}
	if (g_m1_gcc_saved) {
		vm_offset_t gcc = ml_io_map(GCC_PHYS, 0x200000);
		if (gcc != 0) {
			for (int i = 2; i >= 0; i--) {
				wr(gcc + gcc_branches[i], g_m1_saved_gcc[i]);
			}
		}
		g_m1_gcc_saved = false;
	}
	/* Shared bobb2 deliberately kept enabled (same safety policy as patch_camera.py). */
	g_m1_bob2_voted = false;
}

static bool
m1_prep_clocks(void)
{
	if (!g_m1_xo_voted) {
		g_m1_xo_voted = hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_SPECTRA, "xo.lvl", 3);
		say("m1: xo.lvl=3 %s\n", g_m1_xo_voted ? "OK" : "FAIL");
		if (!g_m1_xo_voted) {
			return false;
		}
	}
	if (!g_m1_mmcx_voted) {
		g_m1_mmcx_voted = hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_SPECTRA, "mmcx.lvl", 128);
		say("m1: mmcx.lvl=128 %s\n", g_m1_mmcx_voted ? "OK" : "FAIL");
	}
	vm_offset_t gcc = ml_io_map(GCC_PHYS, 0x200000);
	if (gcc == 0) {
		say("m1: GCC map failed\n");
		return false;
	}
	if (!g_m1_gcc_saved) {
		for (unsigned i = 0; i < 3; i++) {
			g_m1_saved_gcc[i] = rd(gcc + gcc_branches[i]);
			if (g_m1_saved_gcc[i] == UINT32_MAX) {
				say("m1: GCC %s read all-ones\n", gcc_names[i]);
				return false;
			}
		}
		g_m1_gcc_saved = true;
	}
	for (unsigned i = 0; i < 3; i++) {
		uint32_t cur = rd(gcc + gcc_branches[i]);
		wr(gcc + gcc_branches[i], (cur | 1u) & ~2u);
		for (unsigned t = 0; t < 100 && (rd(gcc + gcc_branches[i]) & (1u << 31)); t++) {
			us(10);
		}
		say("m1: GCC %-8s %#010x -> %#010x\n", gcc_names[i], cur, rd(gcc + gcc_branches[i]));
	}
	vm_offset_t camcc = ml_io_map(0x0ade0000UL, 0x20000);
	if (camcc != 0) {
		uint32_t gdscr = rd(camcc + 0x1134c);
		if (gdscr != UINT32_MAX) {
			wr(camcc + 0x1134c, gdscr & ~1u);
			for (unsigned i = 0; i < 200 && !(rd(camcc + 0x11350) & (1u << 16)); i++) {
				us(10);
			}
			say("m1: titan_top_gdsc %#010x -> %#010x cfg=%#010x (%s)\n",
			    gdscr, rd(camcc + 0x1134c), rd(camcc + 0x11350),
			    (rd(camcc + 0x11350) & (1u << 16)) ? "ON" : "OFF");
		}
	}
	return true;
}

static void
m1_probe_wide_ovx9100(void)
{
	if (cam_leaving) {
		return;
	}
	if (!m1_rail_exists("bobb2") || !m1_rail_exists("ldob10") || !m1_rail_exists("ldoi1")) {
		say("m1: wide OVX9100 skipped (cmd_db missing)\n");
		return;
	}
	say("m1: wide OVX9100 start (read-only ID check, expect 0x5650 at 0x10:0x300a)\n");
	g_m1_wide_rst = true;
	pin_out(PIN_RESET, false);
	us(1000);
	if (!g_m1_bob2_voted) {
		g_m1_bob2_voted = hakios_rpmh_regulator("bobb2", 0, true, 0);
		us(2000);
		if (!g_m1_bob2_voted) {
			say("m1: wide OVX9100 bobb2 vote failed\n");
			m1_teardown_wide();
			return;
		}
	}
	g_m1_wide_vana = true;
	pin_out(PIN_VANA, true);
	us(1000);
	g_m1_wide_io = hakios_rpmh_regulator("ldob10", 1800, true, 7);
	us(1000);
	g_m1_wide_dig = hakios_rpmh_regulator("ldoi1", 1200, true, 7);
	us(1000);
	if (!g_m1_wide_io || !g_m1_wide_dig) {
		say("m1: wide OVX9100 rail vote failed (io=%u dig=%u)\n", g_m1_wide_io, g_m1_wide_dig);
		m1_teardown_wide();
		return;
	}
	if (!m1_mclk_set(1u, true)) {
		m1_teardown_wide();
		return;
	}
	us(1000);
	pin_out(PIN_RESET, true);
	us(5000);
	g_m1_sda = PIN_SDA;
	g_m1_scl = PIN_SCL;
	m1_bus_save(0, PIN_SDA, PIN_SCL);
	m1_line(PIN_SDA, true);
	m1_line(PIN_SCL, true);
	half_bit();
	say("m1: wide bus idle sda=%u scl=%u\n", m1_level(PIN_SDA) ? 1u : 0u, m1_level(PIN_SCL) ? 1u : 0u);
	uint16_t id = 0, id_c = 0, rev = 0, st = 0;
	bool ok = m1_read_reg(SENSOR_ADDR, CHIP_ID_REG, true, &id, true);
	if (!ok && m1_i2c_recover()) {
		say("m1: wide i2c recovered, retrying\n");
		ok = m1_read_reg(SENSOR_ADDR, CHIP_ID_REG, true, &id, true);
	}
	if (ok) {
		bool gc = m1_read_reg(SENSOR_ADDR, 0x300c, false, &id_c, false);
		bool gr = m1_read_reg(SENSOR_ADDR, 0x302a, false, &rev, false);
		bool gs = m1_read_reg(SENSOR_ADDR, 0x0100, false, &st, false);
		say("m1: WIDE OVX9100 chip_id=%#06x (%s) 300c=%#x(%u) 302a=%#x(%u) 0100=%#x(%u)\n",
		    id, id == CHIP_ID ? "MATCH 0x5650" : "MISMATCH",
		    id_c, gc ? 1u : 0u, rev, gr ? 1u : 0u, st, gs ? 1u : 0u);
	} else {
		say("m1: WIDE OVX9100 chip_id READ FAILED\n");
	}
	m1_teardown_wide();
}

static void
m1_probe_front_ov32b40(void)
{
	if (cam_leaving) {
		return;
	}
	if (!m1_rail_exists("bobb2") || !m1_rail_exists("ldom3") ||
	    !m1_rail_exists("ldom5") || !m1_rail_exists("ldom1")) {
		say("m1: front OV32B40 skipped (cmd_db missing)\n");
		return;
	}
	say("m1: front OV32B40 start (read-only ID check, expect 0x3242 at 0x10:0x300b, ldom1=1104mV)\n");
	g_m1_front_rst = true;
	pin_out(FRONT_PIN_RESET, false);
	us(1000);
	if (!g_m1_bob2_voted) {
		g_m1_bob2_voted = hakios_rpmh_regulator("bobb2", 0, true, 0);
		us(2000);
		if (!g_m1_bob2_voted) {
			say("m1: front OV32B40 bobb2 vote failed\n");
			m1_teardown_front();
			return;
		}
	}
	g_m1_front_avdd = hakios_rpmh_regulator("ldom3", 2800, true, 0);
	us(1000);
	g_m1_front_iovdd = hakios_rpmh_regulator("ldom5", 1800, true, 0);
	us(1000);
	g_m1_front_dvdd = hakios_rpmh_regulator("ldom1", 1104, true, 0);
	us(1000);
	if (!g_m1_front_avdd || !g_m1_front_iovdd || !g_m1_front_dvdd) {
		say("m1: front OV32B40 rail vote failed (avdd=%u iovdd=%u dvdd=%u)\n",
		    g_m1_front_avdd, g_m1_front_iovdd, g_m1_front_dvdd);
		m1_teardown_front();
		return;
	}
	if (!m1_mclk_set(4u, true)) {
		m1_teardown_front();
		return;
	}
	us(1000);
	pin_out(FRONT_PIN_RESET, true);
	us(5000);
	g_m1_sda = FRONT_PIN_SDA;
	g_m1_scl = FRONT_PIN_SCL;
	m1_bus_save(1, FRONT_PIN_SDA, FRONT_PIN_SCL);
	m1_line(FRONT_PIN_SDA, true);
	m1_line(FRONT_PIN_SCL, true);
	half_bit();
	say("m1: front bus idle sda=%u scl=%u\n",
	    m1_level(FRONT_PIN_SDA) ? 1u : 0u, m1_level(FRONT_PIN_SCL) ? 1u : 0u);
	uint16_t id = 0, id_a = 0, rev = 0, st = 0;
	bool ok = m1_read_reg(FRONT_SENSOR_ADDR, FRONT_CHIP_ID_REG, true, &id, true);
	if (!ok && m1_i2c_recover()) {
		say("m1: front i2c recovered, retrying\n");
		ok = m1_read_reg(FRONT_SENSOR_ADDR, FRONT_CHIP_ID_REG, true, &id, true);
	}
	if (ok) {
		bool ga = m1_read_reg(FRONT_SENSOR_ADDR, 0x300a, false, &id_a, false);
		bool gr = m1_read_reg(FRONT_SENSOR_ADDR, 0x302a, false, &rev, false);
		bool gs = m1_read_reg(FRONT_SENSOR_ADDR, 0x0100, false, &st, false);
		say("m1: FRONT OV32B40 chip_id=%#06x (%s) 300a=%#x(%u) 302a=%#x(%u) 0100=%#x(%u)\n",
		    id, id == FRONT_CHIP_ID ? "MATCH 0x3242" : "MISMATCH",
		    id_a, ga ? 1u : 0u, rev, gr ? 1u : 0u, st, gs ? 1u : 0u);
	} else {
		say("m1: FRONT OV32B40 chip_id READ FAILED\n");
	}
	m1_teardown_front();
}

static void
camera_m1_idprobe_run(void)
{
	if (cam_leaving) {
		return;
	}
	/* Settle past early GPU/modem RPMh traffic (~23 s race window) before voting rails. */
	uint32_t settle_s = 35;
	delay_for_interval(settle_s * 1000u, NSEC_PER_MSEC);
	if (cam_leaving) {
		return;
	}
	__atomic_store_n(&cam_active, 1u, __ATOMIC_RELEASE);
	say("m1: idprobe begin (zero sensor writes, wide OVX9100 + front OV32B40)\n");
	if (m1_prep_clocks()) {
		m1_probe_wide_ovx9100();
		us(5000);
		m1_probe_front_ov32b40();
	}
	m1_quiesce();
	__atomic_store_n(&cam_active, 0u, __ATOMIC_RELEASE);
	say("m1: idprobe complete (all sensors powered down, shared bobb2 left on)\n");
}
'''


def _replace_once(src: str, before: str, after: str) -> str:
    n = src.count(before)
    if n != 1:
        raise ValueError(f'Expected 1 match (got {n}) for: {before[:100]!r}')
    return src.replace(before, after, 1)


def patch_camera_fix34(src: str) -> str:
    """Apply Camera Milestone 1 read-only ID probe on top of f26.patch_camera_fix26 output."""
    if 'camera_m1_idprobe_run' in src:
        return src
    src = _replace_once(
        src,
        'static void\ncamera_readonly_probe(uint32_t try_i2c)',
        M1_IDPROBE_CODE + '\nstatic void\ncamera_readonly_probe(uint32_t try_i2c)',
    )
    src = _replace_once(
        src,
        '\tif (!try_i2c) {\n\t\tsay("probe: i2c skipped (pass dadacam_probe_i2c=1 to attempt read-only ID read when rails are already live)\\n");\n\t\treturn;\n\t}',
        '\tcamera_m1_idprobe_run();\n'
        '\tif (!try_i2c) {\n'
        '\t\tsay("probe: i2c skipped (pass dadacam_probe_i2c=1 to attempt read-only ID read when rails are already live)\\n");\n'
        '\t\treturn;\n\t}',
    )
    src = _replace_once(
        src,
        'void\nhakios_dada_camera_quiesce(void)\n{\n\tif (__atomic_load_n(&cam_active, __ATOMIC_ACQUIRE) == 0u) {\n\t\treturn;\n\t}\n\tcam_leaving = true;\n\tpower_down();\n}',
        'void\nhakios_dada_camera_quiesce(void)\n{\n\tif (__atomic_load_n(&cam_active, __ATOMIC_ACQUIRE) == 0u) {\n\t\treturn;\n\t}\n\tcam_leaving = true;\n\tm1_quiesce();\n\tpower_down();\n}',
    )
    return src


def main() -> int:
    sys.path.insert(0, str(HERE))
    import build_fix26_kernel as f26  # noqa: E402

    base = BASE_CAM.read_text(encoding='utf-8')
    after_f26 = f26.patch_camera_fix26(base)
    after_f34 = patch_camera_fix34(after_f26)
    assert patch_camera_fix34(after_f34) == after_f34, 'patch_camera_fix34 is not idempotent'
    diff_lines = list(difflib.unified_diff(
        after_f26.splitlines(True),
        after_f34.splitlines(True),
        fromfile='hakios_dada_camera.c (fix26)',
        tofile='hakios_dada_camera.c (fix34 M1)',
        n=2,
    ))
    added = sum(1 for ln in diff_lines if ln.startswith('+') and not ln.startswith('+++'))
    removed = sum(1 for ln in diff_lines if ln.startswith('-') and not ln.startswith('---'))
    print(f'OK: patch_camera_fix34 verified & idempotent (+{added}/-{removed} lines)')
    for m in ('WIDE OVX9100 chip_id=', 'FRONT OV32B40 chip_id=', 'ldom1', '1104', 'MCLK4_CMD', '0x300bu', 'm1_quiesce'):
        assert m in after_f34, f'missing marker {m}'
    print('OK: all 7 Camera M1 markers present')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
