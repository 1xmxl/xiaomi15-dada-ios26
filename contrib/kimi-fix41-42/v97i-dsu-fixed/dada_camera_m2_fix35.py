#!/usr/bin/env python3
"""Camera Milestone 2 (fix35) kernel + userland patch builder for Xiaomi 15 (dada, SM8750).

Supersedes the stale draft `dada_camera_k90.py` with hardware facts verified against
`dada-camera-stock/dada.dtb`, `com.qti.sensormodule.dada_*`, and fix34 real-silicon M1 logs:
  - Rear Wide OVX9100: chip_id=0x5650 @ CCI0 M1 (gpio115/116, 0x10:0x300a), MCLK1 (gpio90),
    RST=gpio6, VANA=gpio127, ldob10=1800 mV, ldoi1=1200 mV, VAF=ldob2 3304 mV (NOT K90 ldob8!),
    csiphy3 (ldog3 1200 mV + ldof1 880 mV). Mode 24 (2560x1920 RAW10, C-PHY 3-trio, vc=1).
  - Front OV32B40: chip_id=0x3242 @ QUP2_SE1 (0x00884000, gpio4/5, 0x10:0x300b), MCLK4 (gpio93,
    0x4070/74/88), RST=gpio7, ldom3=2800 mV, ldom5=1800 mV, ldom1=1104 mV (NOT K90 1200 mV!),
    csiphy4 (ldog3 1200 mV + ldoi3 880 mV). Mode 5 (3264x1836 RAW10, D-PHY 4-lane, vc=1).

Adds missing shims against current k90-kernel / k90-userland scratch repos:
  - `annibale_busy` / `ANNIBALE_BUSY_CAMERA` (`annibale_rest.h`)
  - `annibale_gcc_vote1_update` (`annibale_gcc_vote_private.h`)
  - `annibale_rpmh_multimedia` / `ANNIBALE_RPMH_CLIENT_CAMERA` (`annibale_rpmh.h`)
  - `annibale_boot_args.h` (userland)
  - `media_video_caps.inc` + `camera_pool_policy.h` (userland; obsolete `inject_media_mg.inc` dropped)

Usage:
  python3 dada_camera_m2_fix35.py --dry-run
  python3 dada_camera_m2_fix35.py --dry-run --stage-dir /tmp/m2-stage
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dada_ovx9100  # noqa: E402

DEFAULT_K90_KERNEL = Path(
    '${HOME}/.gemini/antigravity/brain/93f8da31-5906-4f7b-bf46-dd9a6ca0fce0/scratch/k90-kernel'
)
DEFAULT_K90_USERLAND = Path(
    '${HOME}/.gemini/antigravity/brain/93f8da31-5906-4f7b-bf46-dd9a6ca0fce0/scratch/k90-userland'
)

K90_KERNEL_ROOT = Path(os.environ.get('DADA_K90_KERNEL', str(DEFAULT_K90_KERNEL)))
K90_USERLAND_ROOT = Path(os.environ.get('DADA_K90_USERLAND', str(DEFAULT_K90_USERLAND)))
K90_CAM_KERN = K90_KERNEL_ROOT / 'xnu/files/bsd/dev/annibale'
K90_CAM_HDR = K90_KERNEL_ROOT / 'xnu/files/bsd/sys/annibale_camera.h'
K90_USER = K90_USERLAND_ROOT / 'userland/src'
DADA_STOCK = HERE / 'dada-camera-stock'

LOADER_RETURN_PATH = Path('osfmk/arm64/loader_return.c')
LOADER_RETURN_SHA = '663b7f13ee0863170a3327c0f1a2fe9fff58d476eb0e356ae2bd2034c5eb99ab'

CAMERA_DEVICE = '/dev/dada-camera'
TORCH_DEVICE = '/dev/redwood-torch'

OFILM_WIDE_TAB = 'camera-ovx9100-ofilm-mode24.tab'
SUNNY_WIDE_TAB = 'camera-ovx9100-sunny-mode24.tab'
FRONT_TAB = 'camera-ov32b40-front-mode5.tab'

BACK_PROFILE_BYTES = 20696
FRONT_PROFILE_BYTES = 9656

# Rear Wide OVX9100 mode 24 (verified against com.qti.sensormodule.dada_{ofilm,sunny}_ovx9100_wide_*.bin)
OVX9100_WIDTH = 2560
OVX9100_HEIGHT = 1920
OVX9100_STRIDE = 3200
OVX9100_BAYER = 1  # GRBG (driver[152] = 1)
OVX9100_LANE_ASSIGN = 0
OVX9100_LANE_COUNT = 3  # CPHY 3-trio
OVX9100_SETTLE_COUNT = 20
OVX9100_VC = 1
OVX9100_DT = 0x2b
OVX9100_OUTPUT_PCLK = 2264502857
OVX9100_LINE_LENGTH = 900
OVX9100_FRAME_LENGTH = 2774
OVX9100_FPS_MILLI = 30067
OVX9100_LINE_NS = 11990  # round(1e9 / (30.06658 * 2774))

# Front OV32B40 mode 5 (verified against com.qti.sensormodule.dada_{ofilm,sunny}_ov32b40_front_*.bin)
# Both vendors are byte-identical across init/on/off/mode0..7.
OV32B40_MODULES = {
    'ofilm': ('dada_ofilm_ov32b40_front_ii', 'a3960cfd385eb882faf3d35ef0ab19cfbde167e23941f2df3441ae6463c4ccf5'),
    'sunny': ('dada_sunny_ov32b40_front_i', '8d368c5da2b4f9d72c3f589632a4f3c963b220a8dcdc606b7d36fc8c40c73aca'),
}
OV32B40_RES_TAG = 0x3b
OV32B40_MODE = 5
OV32B40_POWER_UP = ((14, 3296000, 2), (1, 1, 1), (3, 1, 1), (2, 1, 1), (0, 19200000, 1), (8, 1, 5))
OV32B40_POWER_DOWN = ((8, 0, 0), (0, 0, 1), (2, 0, 0), (3, 0, 0), (1, 0, 0), (14, 0, 2))
OV32B40_WIDTH = 3264
OV32B40_HEIGHT = 1836
OV32B40_STRIDE = 4080  # 3264 * 5 / 4; frame = 7,490,880 B (< 8 MiB CAMERA_SLOT_SIZE)
OV32B40_BAYER = 1  # GRBG (driver[152] = 1)
OV32B40_LANE_ASSIGN = 0
OV32B40_LANE_COUNT = 4  # DPHY 4-lane
OV32B40_SETTLE_COUNT = 30
OV32B40_VC = 1
OV32B40_DT = 0x2b
OV32B40_OUTPUT_PCLK = 673920000
OV32B40_LINE_LENGTH = 720
OV32B40_FRAME_LENGTH = 2662
OV32B40_FRAME_MARGIN = 54  # 2662 - 0x0a30 (2608) initial exposure in mode 5
OV32B40_FPS_MILLI = 60000
OV32B40_LINE_NS = 6261  # round(1e9 / (60.0 * 2662))

MARKERS = (
    b'/dev/dada-camera',
    b'hakios_dada_camera_quiesce',
    b'OVX9100',
    b'OV32B40',
    b'ldob2',
)

KERN_INC_FILES = (
    'annibale_camera_clock.inc',
    'annibale_camera_diag.inc',
    'annibale_camera_exposure.inc',
    'annibale_camera_hw.inc',
    'annibale_camera_native.inc',
    'annibale_camera_pdaf.inc',
    'annibale_camera_phy.inc',
    'annibale_camera_profile.inc',
    'annibale_camera_smmu.inc',
)

# NOTE: obsolete inject_media_mg.inc dropped in newer k90-userland; replaced by media_video_caps.inc.
USER_INJECT_FILES = (
    'inject_media.c',
    'media_video_caps.inc',
    'vcphevc_register.inc',
)

USER_SERVICE_FILES = (
    'annibale_camera.h',
    'camera_device.c',
    'camera_device_focus.inc',
    'camera_device_native.inc',
    'camera_device_orient.inc',
    'camera_device_stream.inc',
    'camera_device_worker.inc',
    'camera_formats_ios26.inc',
    'camera_isp.c',
    'camera_isp.h',
    'camera_isp_demosaic.inc',
    'camera_isp_tuning.inc',
    'camera_pdaf.inc',
    'camera_pool_policy.h',
)

RPMH_SHIM = r'''#ifndef _DADA_ANNIBALE_RPMH_SHIM_H_
#define _DADA_ANNIBALE_RPMH_SHIM_H_

#include <sys/hakios_rpmh.h>

extern bool hakios_rpmh_cmd_db_exists(const char *name) __attribute__((weak));

#define ANNIBALE_RPMH_MODE_NONE 0u
#define ANNIBALE_RPMH_MODE_LPM  4u
#define ANNIBALE_RPMH_MODE_AUTO 6u
#define ANNIBALE_RPMH_MODE_HPM  7u

#define ANNIBALE_RPMPD_LEVEL_OFF        HAKIOS_RPMPD_LEVEL_OFF
#define ANNIBALE_RPMPD_LEVEL_RETENTION  HAKIOS_RPMPD_LEVEL_RETENTION
#define ANNIBALE_RPMPD_LEVEL_LOW_SVS    HAKIOS_RPMPD_LEVEL_LOW_SVS
#define ANNIBALE_RPMPD_LEVEL_SVS        HAKIOS_RPMPD_LEVEL_SVS
#define ANNIBALE_RPMPD_LEVEL_NOM        HAKIOS_RPMPD_LEVEL_NOM
#define ANNIBALE_RPMPD_LEVEL_NOM_L1     HAKIOS_RPMPD_LEVEL_NOM_L1
#define ANNIBALE_RPMPD_LEVEL_TURBO      HAKIOS_RPMPD_LEVEL_TURBO

#define ANNIBALE_RPMH_CLIENT_LEGACY     HAKIOS_RPMH_CLIENT_LEGACY
#define ANNIBALE_RPMH_CLIENT_MODEM      HAKIOS_RPMH_CLIENT_MODEM
#define ANNIBALE_RPMH_CLIENT_UFS        HAKIOS_RPMH_CLIENT_UFS
#define ANNIBALE_RPMH_CLIENT_SPECTRA    HAKIOS_RPMH_CLIENT_SPECTRA
#define ANNIBALE_RPMH_CLIENT_CAMERA     HAKIOS_RPMH_CLIENT_SPECTRA

static inline bool
dada_rpmh_has(const char *name)
{
	return hakios_rpmh_cmd_db_exists == NULL || hakios_rpmh_cmd_db_exists(name);
}

static inline bool
annibale_rpmh_regulator(const char *name, uint32_t mv, bool enable, uint32_t mode)
{
	return hakios_rpmh_regulator(name, mv, enable, mode);
}

static inline bool
annibale_rpmh_write(const char *name, uint32_t value)
{
	return hakios_rpmh_write(name, value);
}

static inline bool
annibale_rpmh_arc_request(uint32_t client, const char *name, uint32_t min_level)
{
	return hakios_rpmh_arc_request(client, name, min_level);
}

static inline bool
annibale_rpmh_bcm_request(uint32_t client, const char *name, uint32_t vote_x, uint32_t vote_y, bool keepalive)
{
	return hakios_rpmh_bcm_request(client, name, vote_x, vote_y, keepalive);
}

static inline uint32_t
annibale_rpmh_bcm_kbps(const char *name, uint64_t kbps, uint32_t divisor)
{
	return hakios_rpmh_bcm_kbps(name, kbps, divisor);
}

static inline bool
annibale_rpmh_arc_vote(const char *name, uint32_t min_level)
{
	return hakios_rpmh_arc_request(HAKIOS_RPMH_CLIENT_SPECTRA, name, min_level);
}

static inline bool
annibale_rpmh_bcm_vote(const char *name, uint64_t bw_bytes_per_sec, uint32_t raw_vote)
{
	(void)bw_bytes_per_sec;
	return hakios_rpmh_bcm_request(HAKIOS_RPMH_CLIENT_SPECTRA, name, raw_vote, raw_vote, false);
}

/*
 * Mirror k90 annibale_rpmh_multimedia() using dada's per-client ARC/BCM API,
 * guarded by hakios_rpmh_cmd_db_exists() so missing optional BCM/ARC names do not
 * abort camera power-up.
 */
static inline bool
annibale_rpmh_multimedia(uint32_t client, uint64_t kbps, bool hf)
{
	static const struct {
		const char *bcm;
		uint32_t mask;
		uint32_t buswidth, channels;
	} path[] = {
		{ "MC0", 0, 4, 4 }, { "SH0", 0, 16, 4 }, { "ACV", 0x8, 0, 0 },
		{ "SH1", 0x1, 0, 0 }, { "MM1", 0x1, 0, 0 }, { "MM0", 0, 32, 2 },
	};
	unsigned count = (unsigned)(sizeof(path) / sizeof(path[0])) - (hf ? 0u : 1u);
	uint32_t level = kbps != 0 ? ANNIBALE_RPMPD_LEVEL_NOM : 0u;
	uint64_t peak = kbps + kbps / 4u;
	bool ok = true;

	if (kbps != 0) {
		if (dada_rpmh_has("mmcx.lvl")) {
			ok = hakios_rpmh_arc_request(client, "mmcx.lvl", level) && ok;
		}
		if (dada_rpmh_has("mxc.lvl")) {
			ok = hakios_rpmh_arc_request(client, "mxc.lvl", level) && ok;
		} else if (dada_rpmh_has("mx.lvl")) {
			ok = hakios_rpmh_arc_request(client, "mx.lvl", level) && ok;
		}
	}
	for (unsigned i = 0; i < count; i++) {
		if (!dada_rpmh_has(path[i].bcm)) {
			continue;
		}
		uint32_t x = 0, y = kbps != 0 ? path[i].mask : 0u;
		if (path[i].mask == 0) {
			x = hakios_rpmh_bcm_kbps(path[i].bcm, kbps, path[i].buswidth * path[i].channels);
			y = hakios_rpmh_bcm_kbps(path[i].bcm, peak, path[i].buswidth);
		}
		ok = hakios_rpmh_bcm_request(client, path[i].bcm, x, y, i < 2u) && ok;
	}
	if (kbps == 0) {
		if (dada_rpmh_has("mxc.lvl")) {
			ok = hakios_rpmh_arc_request(client, "mxc.lvl", 0u) && ok;
		} else if (dada_rpmh_has("mx.lvl")) {
			ok = hakios_rpmh_arc_request(client, "mx.lvl", 0u) && ok;
		}
		if (dada_rpmh_has("mmcx.lvl")) {
			ok = hakios_rpmh_arc_request(client, "mmcx.lvl", 0u) && ok;
		}
	}
	return ok;
}

#endif
'''

REST_SHIM = r'''#ifndef _DADA_ANNIBALE_REST_SHIM_H_
#define _DADA_ANNIBALE_REST_SHIM_H_

#include <stdbool.h>

enum annibale_busy {
	ANNIBALE_BUSY_CAMERA = 0,
};

static inline void
annibale_busy(enum annibale_busy who, bool busy)
{
	(void)who;
	(void)busy;
}

#endif
'''

GCC_VOTE_SHIM = r'''#ifndef _DADA_ANNIBALE_GCC_VOTE_PRIVATE_H_
#define _DADA_ANNIBALE_GCC_VOTE_PRIVATE_H_

#include <stdbool.h>
#include <stdint.h>

#ifdef KERNEL
extern boolean_t ml_set_interrupts_enabled(boolean_t enable);
#endif

static inline uint32_t
annibale_gcc_vote1_update(uintptr_t vote_reg, uint32_t set_mask, uint32_t clear_mask)
{
	if (vote_reg == 0) {
		return 0;
	}
#ifdef KERNEL
	boolean_t istate = ml_set_interrupts_enabled(FALSE);
#endif
	__builtin_arm_dsb(0xf);
	uint32_t val = *(volatile const uint32_t *)vote_reg;
	val = (val & ~clear_mask) | set_mask;
	*(volatile uint32_t *)vote_reg = val;
	__builtin_arm_dsb(0xf);
#ifdef KERNEL
	(void)ml_set_interrupts_enabled(istate);
#endif
	return val;
}

#endif
'''

SMMU_SHIM = r'''#ifndef _DADA_ANNIBALE_APPS_SMMU_PRIVATE_H_
#define _DADA_ANNIBALE_APPS_SMMU_PRIVATE_H_

#include <kern/locks.h>
#include <stdbool.h>
#include <stdint.h>

extern lck_mtx_t redwood_smmu_lock;

static inline void
annibale_apps_smmu_lock(void)
{
	lck_mtx_lock(&redwood_smmu_lock);
}

static inline void
annibale_apps_smmu_unlock(void)
{
	lck_mtx_unlock(&redwood_smmu_lock);
}

bool annibale_camera_smmu_bank_retained(uint32_t bank);

#endif
'''

AUDIO_SHIM = r'''#ifndef _DADA_ANNIBALE_AUDIO_SHIM_H_
#define _DADA_ANNIBALE_AUDIO_SHIM_H_

#include <stdbool.h>

extern void redwood_spmi_lock(void);
extern void redwood_spmi_unlock(void);

static inline void
annibale_spmi_lock(void)
{
	redwood_spmi_lock();
}

static inline void
annibale_spmi_unlock(void)
{
	redwood_spmi_unlock();
}

static inline bool
annibale_platform_is_annibale(void)
{
	return true;
}

#endif
'''

INPUT_SHIM = r'''#ifndef _DADA_ANNIBALE_INPUT_SHIM_H_
#define _DADA_ANNIBALE_INPUT_SHIM_H_

extern void redwood_tl(const char *format, ...) __printflike(1, 2);
#define annibale_tl redwood_tl

#endif
'''


def replace_once(text: str, old: str, new: str) -> str:
    count = text.count(old)
    if count != 1:
        raise ValueError(f'Expected 1 occurrence (got {count}) for anchor: {old[:110]!r}')
    return text.replace(old, new, 1)


def _pack_wide_profile(vendor: str) -> tuple[bytes, bytes]:
    tables = dada_ovx9100.profile(vendor, directory=DADA_STOCK)
    _, source_hex = dada_ovx9100.MODULES[vendor]
    power_up = dada_ovx9100.POWER_UP
    power_dn = dada_ovx9100.POWER_DOWN
    reg_entries = tables['init'] + tables['mode'] + tables['on'] + tables['off']
    total = 128 + (len(power_up) + len(power_dn)) * 12 + len(reg_entries) * 12
    if total != BACK_PROFILE_BYTES:
        raise ValueError(f'Unexpected wide RWCTAB03 size for {vendor}: {total} != {BACK_PROFILE_BYTES}')
    header = struct.pack(
        '<8s22I32s',
        b'RWCTAB03',
        total, 1, 24,
        OVX9100_WIDTH, OVX9100_HEIGHT, OVX9100_STRIDE, OVX9100_BAYER,
        OVX9100_LANE_ASSIGN, OVX9100_LANE_COUNT, OVX9100_SETTLE_COUNT,
        OVX9100_VC, OVX9100_DT,
        OVX9100_OUTPUT_PCLK, OVX9100_LINE_LENGTH, OVX9100_FRAME_LENGTH, OVX9100_FPS_MILLI,
        len(tables['init']), len(tables['mode']), len(tables['on']), len(tables['off']),
        len(power_up), len(power_dn),
        bytes.fromhex(source_hex),
    )
    body = bytearray(header)
    for ptype, value, delay_ms in power_up + power_dn:
        body.extend(struct.pack('<3I', ptype, value, delay_ms))
    for addr, value, delay_us in reg_entries:
        body.extend(struct.pack('<HH4BI', addr, value, 2, 1, 0, 0, delay_us))
    data = bytes(body)
    if len(data) != BACK_PROFILE_BYTES:
        raise ValueError(f'Packed wide profile length mismatch for {vendor}: {len(data)}')
    return data, sha256(data).digest()


def _extract_ov32b40_mode5(vendor: str = 'ofilm') -> dict[str, list[tuple[int, int, int]]]:
    name, digest = OV32B40_MODULES[vendor]
    blob = (DADA_STOCK / f'com.qti.sensormodule.{name}.bin').read_bytes()
    if sha256(blob).hexdigest() != digest:
        raise ValueError(f'Unexpected SHA-256 for {name}')
    module = dada_ovx9100.Chromatix(blob)
    driver = module.driver
    if (bytes(module.data(driver[4])).rstrip(b'\0') != name.encode('ascii') or
            driver[16:22] != (0x20, 2, 2, 0x300b, 0x3242, 0xffffffff)):
        raise ValueError(f'Sensor module does not match OV32B40 front camera: {name}')
    for count, tag, expected in ((driver[27], driver[28], OV32B40_POWER_UP),
                                 (driver[29], driver[30], OV32B40_POWER_DOWN)):
        if count != len(expected) or tuple(struct.Struct('<III').iter_unpack(module.data(tag))) != expected:
            raise ValueError(f'Unexpected OV32B40 power sequence in {name}')
    mode = struct.unpack_from('<100I', module.data(OV32B40_RES_TAG), OV32B40_MODE * 400)
    stream = module.data(mode[8])
    vc, _, dt, _, _, w, h, bits, _ = struct.unpack_from('<9I', stream)
    if (vc, dt, w, h, bits, mode[24], mode[31]) != (
        OV32B40_VC, OV32B40_DT, OV32B40_WIDTH, OV32B40_HEIGHT, 10,
        OV32B40_LANE_COUNT, OV32B40_SETTLE_COUNT,
    ):
        raise ValueError(f'OV32B40 mode {OV32B40_MODE} geometry mismatch in {name}')
    _, _, _, init_count, init_tag = struct.unpack_from('<5I', module.data(driver[142]))
    tables = {
        'init': module.writes(init_tag, init_count),
        'mode': module.writes(mode[36], mode[35]),
        'on': module.writes(driver[124], len(module.data(driver[124])) // dada_ovx9100.REGISTERS.size),
        'off': module.writes(driver[126], len(module.data(driver[126])) // dada_ovx9100.REGISTERS.size),
    }
    timing = {r: v for r, v, _ in tables['mode']}
    if ([timing.get(r) for r in range(0x3808, 0x380c)] != [w >> 8, w & 255, h >> 8, h & 255] or
            tables['init'][0][:2] != (0x0103, 1) or
            [v for r, v, _ in tables['on'] if r == 0x0100] != [1] or
            [v for r, v, _ in tables['off'] if r == 0x0100] != [0]):
        raise ValueError(f'Unexpected OV32B40 output window/stream control in {name}')
    return tables


def _pack_front_profile() -> tuple[bytes, bytes]:
    ofilm = _extract_ov32b40_mode5('ofilm')
    sunny = _extract_ov32b40_mode5('sunny')
    if ofilm != sunny:
        raise ValueError('OV32B40 ofilm and sunny mode 5 tables differ unexpectedly')
    _, source_hex = OV32B40_MODULES['ofilm']
    reg_entries = ofilm['init'] + ofilm['mode'] + ofilm['on'] + ofilm['off']
    total = 128 + (len(OV32B40_POWER_UP) + len(OV32B40_POWER_DOWN)) * 12 + len(reg_entries) * 12
    if total != FRONT_PROFILE_BYTES:
        raise ValueError(f'Unexpected front RWCTAB03 size: {total} != {FRONT_PROFILE_BYTES}')
    header = struct.pack(
        '<8s22I32s',
        b'RWCTAB03',
        total, 2, OV32B40_MODE,
        OV32B40_WIDTH, OV32B40_HEIGHT, OV32B40_STRIDE, OV32B40_BAYER,
        OV32B40_LANE_ASSIGN, OV32B40_LANE_COUNT, OV32B40_SETTLE_COUNT,
        OV32B40_VC, OV32B40_DT,
        OV32B40_OUTPUT_PCLK, OV32B40_LINE_LENGTH, OV32B40_FRAME_LENGTH, OV32B40_FPS_MILLI,
        len(ofilm['init']), len(ofilm['mode']), len(ofilm['on']), len(ofilm['off']),
        len(OV32B40_POWER_UP), len(OV32B40_POWER_DOWN),
        bytes.fromhex(source_hex),
    )
    body = bytearray(header)
    for ptype, value, delay_ms in OV32B40_POWER_UP + OV32B40_POWER_DOWN:
        body.extend(struct.pack('<3I', ptype, value, delay_ms))
    for addr, value, delay_us in reg_entries:
        body.extend(struct.pack('<HH4BI', addr, value, 2, 1, 0, 0, delay_us))
    data = bytes(body)
    if len(data) != FRONT_PROFILE_BYTES:
        raise ValueError(f'Packed front profile length mismatch: {len(data)}')
    return data, sha256(data).digest()


def build_profiles() -> dict[str, tuple[bytes, bytes]]:
    """Return RWCTAB03 profiles: wide_ofilm, wide_sunny, front_ov32b40."""
    return {
        'wide_ofilm': _pack_wide_profile('ofilm'),
        'wide_sunny': _pack_wide_profile('sunny'),
        'front_ov32b40': _pack_front_profile(),
    }


def _c_digest(digest: bytes) -> str:
    rows = []
    for i in range(0, len(digest), 8):
        rows.append('\t\t' + ', '.join(f'0x{b:02x}' for b in digest[i:i + 8]) + ',')
    return '\n'.join(rows)


def _adapt_kernel_header(text: str) -> str:
    text = text.replace('"/dev/annibale-camera"', f'"{CAMERA_DEVICE}"')
    text = replace_once(
        text,
        '#define ANNIBALE_CAMERA_FRONT_PROFILE_BYTES 6440u',
        f'#define ANNIBALE_CAMERA_FRONT_PROFILE_BYTES {FRONT_PROFILE_BYTES}u',
    )
    text = replace_once(
        text,
        '#define ANNIBALE_CAMERA_BACK_PROFILE_BYTES 16136u',
        f'#define ANNIBALE_CAMERA_BACK_PROFILE_BYTES {BACK_PROFILE_BYTES}u',
    )
    text = text.replace('OVX8000 chip ID (0x5650)', 'OVX9100 chip ID (0x5650)')
    text = text.replace('OV20B40 chip ID (0x2042)', 'OV32B40 chip ID (0x3242)')
    text = text.replace('QUPv3 SE9 I2C', 'QUP2 SE1 I2C (0x00884000)')
    return text


def _adapt_profile_inc(text: str, digests: dict[str, bytes]) -> str:
    start = text.index('\tstatic const uint8_t expected[SHA256_DIGEST_LENGTH] = {')
    end = text.index('\tconst struct annibale_camera_profile *profile = data;', start)
    replacement = (
        '\tstatic const uint8_t expected_front[SHA256_DIGEST_LENGTH] = {\n'
        f'{_c_digest(digests["front_ov32b40"])}\n'
        '\t};\n'
        '\tstatic const uint8_t expected_ofilm[SHA256_DIGEST_LENGTH] = {\n'
        f'{_c_digest(digests["wide_ofilm"])}\n'
        '\t};\n'
        '\tstatic const uint8_t expected_sunny[SHA256_DIGEST_LENGTH] = {\n'
        f'{_c_digest(digests["wide_sunny"])}\n'
        '\t};\n'
    )
    text = text[:start] + replacement + text[end:]
    text = replace_once(
        text,
        '\tconst uint8_t *selected = profile->sensor == 1u ? expected_back : expected;\n'
        '\treturn memcmp(digest, selected, sizeof(digest)) == 0 ? 0 : EINVAL;',
        '\tif (profile->sensor == 1u) {\n'
        '\t\treturn (memcmp(digest, expected_ofilm, sizeof(digest)) == 0 ||\n'
        '\t\t    memcmp(digest, expected_sunny, sizeof(digest)) == 0) ? 0 : EINVAL;\n'
        '\t}\n'
        '\tif (profile->sensor == 2u) {\n'
        '\t\treturn memcmp(digest, expected_front, sizeof(digest)) == 0 ? 0 : EINVAL;\n'
        '\t}\n'
        '\treturn EINVAL;',
    )
    return text


def _adapt_exposure_inc(text: str) -> str:
    text = replace_once(text, '#define OV20B_M4_FLL_MIN        3333u',
                        f'#define OV20B_M4_FLL_MIN        {OV32B40_FRAME_LENGTH}u')
    text = replace_once(text, '#define OV20B_M4_FLL_MAX        6666u',
                        f'#define OV20B_M4_FLL_MAX        {OV32B40_FRAME_LENGTH * 2}u')
    text = replace_once(text, '#define OV20B_M4_MARGIN         4u',
                        f'#define OV20B_M4_MARGIN         {OV32B40_FRAME_MARGIN}u')
    text = replace_once(text, '#define OV20B_M4_LINE_NS        10000u',
                        f'#define OV20B_M4_LINE_NS        {OV32B40_LINE_NS}u')
    text = replace_once(text, '#define OVX8000_M24_FLL_MIN     6250u',
                        f'#define OVX8000_M24_FLL_MIN     {OVX9100_FRAME_LENGTH}u')
    text = replace_once(text, '#define OVX8000_M24_FLL_MAX     12500u',
                        f'#define OVX8000_M24_FLL_MAX     {OVX9100_FRAME_LENGTH * 2}u')
    text = replace_once(text, '#define OVX8000_M24_LINE_NS     5333u',
                        f'#define OVX8000_M24_LINE_NS     {OVX9100_LINE_NS}u')
    text = replace_once(
        text,
        '\treturn p != NULL && p->sensor == 2u && p->mode == 4u &&\n'
        '\t       p->width == 2592u && p->height == 1458u;',
        f'\treturn p != NULL && p->sensor == 2u && p->mode == {OV32B40_MODE}u &&\n'
        f'\t       p->width == {OV32B40_WIDTH}u && p->height == {OV32B40_HEIGHT}u;',
    )
    return text


def _adapt_hw_inc(text: str) -> str:
    """Wire verified Dada rails (ldob2 3304 mV VAF, ldom1 1104 mV front DVDD) and OV32B40 ID 0x3242."""
    text = replace_once(
        text,
        'static const struct cam_vrm_rail cam_vrm_rails[] = {\n'
        '\t{ "bobb2",  3296u, ANNIBALE_RPMH_MODE_AUTO, false }, /* pm_humu_bob2: rear camera BOB parent */\n'
        '\t{ "ldom1",  1200u, ANNIBALE_RPMH_MODE_HPM,  false }, /* pm8010m_l1: front OV20B DVDD (1.056..1.200 V) */\n'
        '\t{ "ldoi1",  1152u, ANNIBALE_RPMH_MODE_HPM,  false }, /* pm_v8i_l1: rear wide OV50E DVDD (1.152 V) */\n'
        '\t{ "ldom5",  1800u, ANNIBALE_RPMH_MODE_NONE, false }, /* pm8010m_l5: front OV20B DOVDD (1.8 V, no mode reg) */\n'
        '\t{ "ldob10", 1800u, ANNIBALE_RPMH_MODE_HPM,  false }, /* pm_humu_l10: rear wide OV50E DOVDD (1.8 V) */\n'
        '\t{ "ldom3",  2800u, ANNIBALE_RPMH_MODE_NONE, false }, /* pm8010m_l3: front OV20B AVDD (2.8 V, no mode reg) */\n'
        '\t{ "ldob8",  3104u, ANNIBALE_RPMH_MODE_HPM,  true  }, /* pm_humu_l8: rear wide VCM AF (3.104 V, enabled only by back sensor sequence) */\n'
        '};',
        'static const struct cam_vrm_rail cam_vrm_rails[] = {\n'
        '\t{ "bobb2",  0u,    ANNIBALE_RPMH_MODE_NONE, false }, /* shared BOB2 parent: preserve boot voltage/mode */\n'
        '\t{ "ldom1",  1104u, ANNIBALE_RPMH_MODE_NONE, false }, /* dada front OV32B40 DVDD (1.104 V, verified on silicon) */\n'
        '\t{ "ldoi1",  1200u, ANNIBALE_RPMH_MODE_HPM,  false }, /* dada rear wide OVX9100 DVDD (1.200 V) */\n'
        '\t{ "ldom5",  1800u, ANNIBALE_RPMH_MODE_NONE, false }, /* dada front OV32B40 DOVDD (1.800 V) */\n'
        '\t{ "ldob10", 1800u, ANNIBALE_RPMH_MODE_HPM,  false }, /* dada rear wide OVX9100 DOVDD (1.800 V) */\n'
        '\t{ "ldom3",  2800u, ANNIBALE_RPMH_MODE_NONE, false }, /* dada front OV32B40 AVDD (2.800 V) */\n'
        '\t{ "ldob2",  3304u, ANNIBALE_RPMH_MODE_HPM,  true  }, /* dada rear wide OVX9100 VCM AF (3.304 V, on-demand only) */\n'
        '};',
    )
    # Never disable shared bobb2 during camera power-down (same guard as fix34).
    text = replace_once(
        text,
        '\t\tif (cam_vrm_rails[idx].on_demand) {\n'
        '\t\t\tif (enable || !cam_vaf_powered) {\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t}',
        '\t\tif (!enable && strcmp(cam_vrm_rails[idx].name, "bobb2") == 0) {\n'
        '\t\t\tcontinue;\n'
        '\t\t}\n'
        '\t\tif (cam_vrm_rails[idx].on_demand) {\n'
        '\t\t\tif (enable || !cam_vaf_powered) {\n'
        '\t\t\t\tcontinue;\n'
        '\t\t\t}\n'
        '\t\t}',
    )
    # Front OV32B40 sits on QUP2_SE1 (0x00884000, gpio4/5), so keep open-drain mux active.
    text = replace_once(
        text,
        '/* Read-only SPMI v7 observer snapshot for PM8010M L1M (0xC40), L3M (0xC42), L5M (0xC44). */',
        '/* Stubbed on dada: skip K90 PM8010M SPMI observer writes. */',
    )
    spmi_start = text.index('static void\ncam_spmi_front_ldo_probe(const char *tag)\n{')
    spmi_end = text.index('\n#include "annibale_camera_diag.inc"', spmi_start)
    spmi_stub = (
        'static void\n'
        'cam_spmi_front_ldo_probe(const char *tag)\n'
        '{\n'
        '\t(void)tag;\n'
        '}\n'
    )
    text = text[:spmi_start] + spmi_stub + text[spmi_end:]
    # Update front sensor chip ID to verified OV32B40 (0x300b == 0x3242).
    text = replace_once(
        text,
        '#define FRONT_SENSOR_ID_EXPECTED      0x2042u',
        '#define FRONT_SENSOR_ID_EXPECTED      0x3242u',
    )
    text = replace_once(
        text,
        'say("QUPv3 SE9 I2C front sensor matched at 0x%02x: chip_id=0x%04x\\n", SENSOR_SLAVE7, id);',
        'say("QUP2 SE1 I2C front OV32B40 matched at 0x%02x: chip_id=0x%04x\\n", SENSOR_SLAVE7, id);',
    )
    text = replace_once(
        text,
        'say("QUPv3 SE9 I2C front probe NACK/mismatch (sda=%u scl=%u)\\n",',
        'say("QUP2 SE1 I2C front OV32B40 probe NACK/mismatch (sda=%u scl=%u)\\n",',
    )
    return text


def _adapt_clock_inc(text: str) -> str:
    # Enable shared MCLKCC ctrl registers before toggling MCLK1/MCLK4 (verified in fix34).
    text = replace_once(
        text,
        '\t\t\t\tok = cam_native_rcg_write(mclkcc_base, command,',
        '\t\t\t\treg_wr(mclkcc_base, 0x4100u, 0xfu);\n'
        '\t\t\t\treg_wr(mclkcc_base, 0x410cu, 0x3u);\n'
        '\t\t\t\tok = cam_native_rcg_write(mclkcc_base, command,',
    )
    # DVDD step: dada front OV32B40 passes value=1 (not K90 1200000) and uses ldom1=1104 mV.
    text = replace_once(
        text,
        '\t\tcase 2:\n'
        '\t\t\tok = power[i].value == 0 || power[i].value == (back ? 1u : 1200000u);\n'
        '\t\t\tok = ok && annibale_rpmh_regulator(back ? "ldoi1" : "ldom1", back ? 1152u : 1200u,\n'
        '\t\t\t    power[i].value != 0,\n'
        '\t\t\t    power[i].value != 0 ? ANNIBALE_RPMH_MODE_HPM : ANNIBALE_RPMH_MODE_NONE);\n'
        '\t\t\tbreak;',
        '\t\tcase 2:\n'
        '\t\t\tok = power[i].value == 0 || power[i].value == 1u;\n'
        '\t\t\tok = ok && annibale_rpmh_regulator(back ? "ldoi1" : "ldom1", back ? 1200u : 1104u,\n'
        '\t\t\t    power[i].value != 0,\n'
        '\t\t\t    back && power[i].value != 0 ? ANNIBALE_RPMH_MODE_HPM : ANNIBALE_RPMH_MODE_NONE);\n'
        '\t\t\tbreak;',
    )
    # Rear wide VAF rail on dada is ldob2 @ 3304 mV (NOT K90 ldob8 @ 3104 mV).
    text = replace_once(
        text,
        '\t\t\tok = annibale_rpmh_regulator("ldob8", 3104u, power[i].value != 0,',
        '\t\t\tok = annibale_rpmh_regulator("ldob2", 3304u, power[i].value != 0,',
    )
    # Shared BOB2 appears in both OVX9100 and OV32B40 power sequences; never power it down.
    text = replace_once(
        text,
        '\t\tcase 14:\n'
        '\t\t\tok = back && (power[i].value == 0 || power[i].value == 3296000u) &&\n'
        '\t\t\t    annibale_rpmh_regulator("bobb2", 3296u, power[i].value != 0,\n'
        '\t\t\t    power[i].value != 0 ? ANNIBALE_RPMH_MODE_AUTO : ANNIBALE_RPMH_MODE_NONE);\n'
        '\t\t\tbreak;',
        '\t\tcase 14:\n'
        '\t\t\tif (power[i].value == 0) {\n'
        '\t\t\t\tok = true; /* preserve shared bobb2 */\n'
        '\t\t\t} else {\n'
        '\t\t\t\tok = (power[i].value == 3296000u) &&\n'
        '\t\t\t\t    annibale_rpmh_regulator("bobb2", 0u, true, ANNIBALE_RPMH_MODE_NONE);\n'
        '\t\t\t}\n'
        '\t\t\tbreak;',
    )
    # OV32B40 0x3500..0x3502 stores exposure in 1:1 lines (mode 5 default 0x0a30=2608 vs vts=2662), NOT Q4.
    text = replace_once(
        text,
        '\t/* OV20B40 0x3500..0x3502 stores integration lines in Q4 fixed-point ([3:0] fractional). */\n'
        '\tuint32_t raw_exp = cam_native_is_ov20b_m4(cam_profile) ? (lines << 4u) : lines;',
        '\t/* Dada OV32B40 and OVX9100 both store 0x3500..0x3502 in whole lines. */\n'
        '\tuint32_t raw_exp = lines;',
    )
    return text


def _adapt_pdaf_inc(text: str) -> str:
    # Keep PDAF disabled for initial M2 bring-up; OVX9100 stream[1] uses dt=0x19 (not K90 dt=0x2b).
    return replace_once(text, 'static uint32_t boot_cam_pdaf = 1u;',
                        'static uint32_t boot_cam_pdaf = 0u;')


def _adapt_diag_inc(text: str) -> str:
    return replace_once(
        text,
        'extern int32_t adreno8_scm_call(uint64_t function, uint64_t arginfo, uint64_t argument0,\n'
        '    uint64_t argument1, uint64_t argument2, uint64_t argument3, uint64_t *answer);',
        'extern int32_t hakios_scm_call_ex(uint64_t fn, uint64_t arginfo,\n'
        '    uint64_t a0, uint64_t a1, uint64_t a2, uint64_t a3, bool leaving, uint64_t *res);\n\n'
        'static inline int32_t\n'
        'adreno8_scm_call(uint64_t function, uint64_t arginfo, uint64_t argument0,\n'
        '    uint64_t argument1, uint64_t argument2, uint64_t argument3, uint64_t *answer)\n'
        '{\n'
        '\treturn hakios_scm_call_ex(function, arginfo, argument0, argument1, argument2, argument3, false, answer);\n'
        '}',
    )


def prepare_kernel_sources(work: Path):
    """Stage adapted K90 camera headers and includes into work, return transform fns."""
    for req in (K90_CAM_KERN / 'annibale_camera.c', K90_CAM_HDR, DADA_STOCK / 'dada.dtb'):
        if not req.is_file():
            raise FileNotFoundError(f'Missing required source: {req}')

    profiles = build_profiles()
    digests = {k: digest for k, (_, digest) in profiles.items()}
    work.mkdir(parents=True, exist_ok=True)
    for k, (raw, _) in profiles.items():
        (work / f'{k}.tab').write_bytes(raw)

    (work / 'annibale_rpmh.h').write_text(RPMH_SHIM, encoding='utf-8')
    (work / 'annibale_rest.h').write_text(REST_SHIM, encoding='utf-8')
    (work / 'annibale_gcc_vote_private.h').write_text(GCC_VOTE_SHIM, encoding='utf-8')
    (work / 'annibale_apps_smmu_private.h').write_text(SMMU_SHIM, encoding='utf-8')
    (work / 'annibale_audio.h').write_text(AUDIO_SHIM, encoding='utf-8')
    (work / 'annibale_input.h').write_text(INPUT_SHIM, encoding='utf-8')
    (work / 'annibale_camera.h').write_text(
        _adapt_kernel_header(K90_CAM_HDR.read_text(encoding='utf-8')), encoding='utf-8')

    for name in KERN_INC_FILES:
        text = (K90_CAM_KERN / name).read_text(encoding='utf-8')
        if name == 'annibale_camera_profile.inc':
            text = _adapt_profile_inc(text, digests)
        elif name == 'annibale_camera_exposure.inc':
            text = _adapt_exposure_inc(text)
        elif name == 'annibale_camera_hw.inc':
            text = _adapt_hw_inc(text)
        elif name == 'annibale_camera_clock.inc':
            text = _adapt_clock_inc(text)
        elif name == 'annibale_camera_pdaf.inc':
            text = _adapt_pdaf_inc(text)
        elif name == 'annibale_camera_diag.inc':
            text = _adapt_diag_inc(text)
        (work / name).write_text(text, encoding='utf-8')

    def camera_source(_original: str = '') -> str:
        src = (K90_CAM_KERN / 'annibale_camera.c').read_text(encoding='utf-8')
        for header in ('annibale_audio.h', 'annibale_camera.h', 'annibale_input.h',
                       'annibale_rest.h', 'annibale_rpmh.h'):
            src = replace_once(src, f'#include <sys/{header}>', f'#include "{header}"')
        src = replace_once(src, '#include <vm/vm_kern.h>',
                           '#include <vm/vm_kern.h>\n#include <vm/vm_kern_xnu.h>')
        src = replace_once(src, '"annibale-camera"', '"dada-camera"')
        src = src.replace('/dev/annibale-camera', CAMERA_DEVICE)
        src = src.replace('annibale_cam:', 'dada_cam(OVX9100/OV32B40):')
        src = replace_once(
            src,
            '#define say(...) printf("dada_cam(OVX9100/OV32B40): " __VA_ARGS__)',
            '#define say(...) redwood_tl("dada_cam(OVX9100/OV32B40): " __VA_ARGS__)',
        )
        # Enable MCLKCC shared mux/ctrl registers before MCLK1 & MCLK4 (verified on fix34 silicon).
        src = replace_once(
            src,
            '\t\trcgr_enable_xo(mclkcc_base, MCLKCC_MCLK1_CMD_RCGR, MCLKCC_MCLK1_CFG_RCGR);\n'
            '\t\t(void)cbcr_enable(mclkcc_base, MCLKCC_MCLK1_CBCR, true);\n'
            '\t\trcgr_enable_xo(mclkcc_base, MCLKCC_MCLK4_CMD_RCGR, MCLKCC_MCLK4_CFG_RCGR);\n'
            '\t\t(void)cbcr_enable(mclkcc_base, MCLKCC_MCLK4_CBCR, true);',
            '\t\treg_wr(mclkcc_base, 0x4100u, 0xfu);\n'
            '\t\treg_wr(mclkcc_base, 0x410cu, 0x3u);\n'
            '\t\trcgr_enable_xo(mclkcc_base, MCLKCC_MCLK1_CMD_RCGR, MCLKCC_MCLK1_CFG_RCGR);\n'
            '\t\t(void)cbcr_enable(mclkcc_base, MCLKCC_MCLK1_CBCR, true);\n'
            '\t\trcgr_enable_xo(mclkcc_base, MCLKCC_MCLK4_CMD_RCGR, MCLKCC_MCLK4_CFG_RCGR);\n'
            '\t\t(void)cbcr_enable(mclkcc_base, MCLKCC_MCLK4_CBCR, true);\n'
            '\t\tsay("mclk1=%#x mclk4=%#x\\n",\n'
            '\t\t    reg_rd(mclkcc_base, MCLKCC_MCLK1_CBCR),\n'
            '\t\t    reg_rd(mclkcc_base, MCLKCC_MCLK4_CBCR));',
        )
        src += '''
void hakios_dada_camera_init(void);
void hakios_dada_camera_quiesce(void);

void
hakios_dada_camera_init(void)
{
\tannibale_camera_init();
}

void
hakios_dada_camera_quiesce(void)
{
\t(void)annibale_camera_return_quiesce();
}
'''
        return src

    def loader_return_source(src: str) -> str:
        src = replace_once(
            src,
            'extern void redwood_camera_quiesce(void);',
            'extern void redwood_camera_quiesce(void);\nextern void hakios_dada_camera_quiesce(void);',
        )
        src = replace_once(
            src,
            '\tredwood_camera_quiesce();',
            '\tredwood_camera_quiesce();\n\thakios_dada_camera_quiesce();',
        )
        return src

    return camera_source, loader_return_source


def stage_userland_sources(work: Path, enable_front: bool = False) -> Path:
    """Stage adapted K90 userland camera + inject sources into work/dada-media-src."""
    stage = work / 'dada-media-src'
    stage.mkdir(parents=True, exist_ok=True)

    # Copy annibale_boot_args.h (required by inject_media.c).
    shutil.copy2(K90_USER / 'annibale_boot_args.h', stage / 'annibale_boot_args.h')
    for name in USER_INJECT_FILES:
        src_path = K90_USER / 'inject' / name
        if not src_path.is_file():
            raise FileNotFoundError(f'Missing inject source: {src_path}')
        shutil.copy2(src_path, stage / name)
    for name in USER_SERVICE_FILES:
        src_path = K90_USER / 'services' / name
        if not src_path.is_file():
            raise FileNotFoundError(f'Missing service source: {src_path}')
        shutil.copy2(src_path, stage / name)

    hdr_path = stage / 'annibale_camera.h'
    hdr_path.write_text(_adapt_kernel_header(hdr_path.read_text(encoding='utf-8')), encoding='utf-8')

    native_path = stage / 'camera_device_native.inc'
    native = native_path.read_text(encoding='utf-8')
    native = replace_once(native, '"/annibale/fw/camera-ovx8000-wide-mode24.tab"',
                          f'"/redwood/fw/{OFILM_WIDE_TAB}"')
    native = replace_once(native, '"/annibale/fw/camera-ov20b-front-mode4.tab"',
                          f'"/redwood/fw/{FRONT_TAB}"')
    native = replace_once(native, 'uint32_t mode = sensor == 1 ? 24u : 4u;',
                          f'uint32_t mode = sensor == 1 ? 24u : {OV32B40_MODE}u;')
    native_path.write_text(native, encoding='utf-8')

    dev_path = stage / 'camera_device.c'
    dev = dev_path.read_text(encoding='utf-8')
    dev = dev.replace('"/dev/annibale-torch"', f'"{TORCH_DEVICE}"')
    dev = dev.replace('/dev/annibale-camera', CAMERA_DEVICE)
    # Note: current k90-userland already ships OUTPUTS 7 with IntermediateTap!
    if '#define OUTPUTS 7' not in dev:
        raise ValueError('Expected k90-userland camera_device.c to already define OUTPUTS 7')
    if not enable_front:
        anchor = '\tfor (unsigned i = 0; i < sizeof(cameras) / sizeof(cameras[0]); i++) {\n'
        dev = replace_once(
            dev,
            anchor,
            anchor + '\t\tif (cameras[i].sensor != 1) {\n\t\t\tcontinue;\n\t\t}\n',
        )
    dev_path.write_text(dev, encoding='utf-8')

    worker_path = stage / 'camera_device_worker.inc'
    worker = worker_path.read_text(encoding='utf-8')
    worker = replace_once(
        worker,
        'if (strcmp(out->name, "Depth") == 0) {',
        'if (strcmp(out->name, "Depth") == 0 || strcmp(out->name, "IntermediateTap") == 0) {',
    )
    worker = replace_once(
        worker,
        'static const char *const names[] = { NULL, "ovx8000", "ov20b40" };',
        'static const char *const names[] = { NULL, "ovx9100", "ov32b40" };',
    )
    worker_path.write_text(worker, encoding='utf-8')

    # Rewrite relative includes to flat staged directory.
    caps_path = stage / 'media_video_caps.inc'
    caps = caps_path.read_text(encoding='utf-8')
    caps = replace_once(caps, '#include "../services/camera_pool_policy.h"',
                        '#include "camera_pool_policy.h"')
    caps_path.write_text(caps, encoding='utf-8')

    inj_path = stage / 'inject_media.c'
    inj = inj_path.read_text(encoding='utf-8')
    inj = replace_once(inj, '#include "../annibale_boot_args.h"',
                       '#include "annibale_boot_args.h"')
    inj = inj.replace('"/dev/annibale-torch"', f'"{TORCH_DEVICE}"')
    inj = inj.replace('/dev/annibale-torch', TORCH_DEVICE)
    inj = inj.replace('/dev/annibale-camera', CAMERA_DEVICE)
    inj = replace_once(
        inj,
        '\t\tsysctlbyname("kern.annibale.say", NULL, NULL,\n'
        '\t\t    "media: loaded in deferredmediad\\n", sizeof("media: loaded in deferredmediad\\n"));',
        '\t\tfputs("dada: media: loaded in deferredmediad\\n", stderr);',
    )
    inj = replace_once(
        inj,
        '\t\tsysctlbyname("kern.annibale.say", NULL, NULL, line, strlen(line) + 1);',
        '\t\tfputs(line, stderr);',
    )
    inj_path.write_text(inj, encoding='utf-8')

    return stage


def build_media_library(work: Path, enable_front: bool = False) -> bytes:
    """Compile and sign libdada-camera-media.dylib (requires WSL clang-21 + iPhoneOS16.5.sdk)."""
    from build_torch_pair import LINKER, SIGNER, verify_bridge_signature, wsl, wsl_path

    media_sdk_path = HERE.parent / 'dada-ios26-23G90' / 'tools' / 'iPhoneOS16.5.sdk'
    if not media_sdk_path.is_dir():
        raise FileNotFoundError(f'Missing media SDK directory: {media_sdk_path}')
    media_sdk = wsl_path(media_sdk_path)

    stage = stage_userland_sources(work, enable_front=enable_front)
    objs = []
    for src_name in ('inject_media.c', 'camera_device.c', 'camera_isp.c'):
        obj = stage / f'{Path(src_name).stem}.o'
        wsl('clang-21', '-target', 'arm64e-apple-ios16.5', '-isysroot', media_sdk, '-O2',
            '-fblocks', '-I', wsl_path(stage), '-c', wsl_path(stage / src_name), '-o', wsl_path(obj))
        objs.append(wsl_path(obj))

    name = 'libdada-camera-media.dylib'
    output = work / name
    wsl(wsl_path(LINKER), '-arch', 'arm64e', '-platform_version', 'ios', '16.5', '26.0',
        '-dylib', '-install_name', f'/redwood/lib/{name}', '-syslibroot', media_sdk,
        '-lSystem', '-framework', 'CoreFoundation', '-framework', 'CoreMedia',
        '-framework', 'CoreVideo', '-framework', 'IOSurface',
        '-lobjc', '-lMobileGestalt', '-undefined', 'dynamic_lookup',
        *objs, '-no_adhoc_codesign', '-o', wsl_path(output))
    subprocess.run([SIGNER, 'sign', output], check=True, timeout=45)
    data = output.read_bytes()
    magic, cpu, subtype, kind = struct.unpack_from('<4I', data)
    if (magic, cpu, subtype & 0xffffff, kind) != (0xfeedfacf, 0x0100000c, 2, 6):
        raise ValueError(f'Expected an arm64e library for {name}')
    verify_bridge_signature(data)
    return data


def run_dry_run(stage_dir: Path | None, enable_front: bool) -> int:
    cleanup = stage_dir is None
    work = stage_dir if stage_dir is not None else Path(tempfile.mkdtemp(prefix='dada-cam-m2-'))
    try:
        profiles = build_profiles()
        for key, (raw, digest) in profiles.items():
            print(f'profile {key:14s}: {len(raw):5d} B  sha256={digest.hex()[:16]}...')

        cam_src_fn, lr_fn = prepare_kernel_sources(work)
        cam_c = cam_src_fn('')
        (work / 'annibale_camera.c').write_text(cam_c, encoding='utf-8')
        cam_bytes = cam_c.encode('utf-8')
        for m in (b'/dev/dada-camera', b'hakios_dada_camera_quiesce', b'OVX9100', b'OV32B40'):
            if m not in cam_bytes:
                raise AssertionError(f'kernel camera source missing marker {m!r}')
        hw_txt = (work / 'annibale_camera_hw.inc').read_text(encoding='utf-8')
        clk_txt = (work / 'annibale_camera_clock.inc').read_text(encoding='utf-8')
        for need in ('"ldob2"', '3304u', '"ldom1"', '1104u', '0x3242u'):
            if need not in hw_txt:
                raise AssertionError(f'hw.inc missing {need}')
        for need in ('"ldob2"', '3304u', '1104u', '0x4100u'):
            if need not in clk_txt:
                raise AssertionError(f'clock.inc missing {need}')
        if '"ldob8"' in hw_txt or '"ldob8"' in clk_txt:
            raise AssertionError('stale K90 ldob8 rail leaked into staged kernel sources!')

        # Sanity-check loader_return.c patch if cached XNU tree exists.
        cached_lr = HERE.parent / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i' / LOADER_RETURN_PATH
        if cached_lr.is_file():
            lr_out = lr_fn(cached_lr.read_text(encoding='utf-8'))
            if 'hakios_dada_camera_quiesce();' not in lr_out:
                raise AssertionError('loader_return.c patch missing quiesce call')
            print('anchor  loader_return.c: OK')

        stage = stage_userland_sources(work, enable_front=enable_front)
        print(f'staged  kernel files : {len(KERN_INC_FILES) + 8} (work={work})')
        print(f'staged  userland dir : {len(list(stage.iterdir()))} files (enable_front={enable_front})')
        for need in ('annibale_boot_args.h', 'media_video_caps.inc', 'camera_pool_policy.h'):
            if not (stage / need).is_file():
                raise AssertionError(f'missing staged userland file: {need}')
        if (stage / 'inject_media_mg.inc').exists():
            raise AssertionError('obsolete inject_media_mg.inc must not be staged!')
        print('OK: dry-run anchor & profile verification passed')
        return 0
    finally:
        if cleanup:
            shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description='Dada Camera M2 (fix35) patch builder')
    parser.add_argument('--dry-run', action='store_true',
                        help='Verify all kernel/userland anchors, shims, and RWCTAB03 profiles without compiling')
    parser.add_argument('--stage-dir', type=Path, default=None,
                        help='Optional directory to keep staged kernel & userland sources')
    parser.add_argument('--enable-front', action='store_true',
                        help='Expose front OV32B40 stream in camera_device.c (keep off until CSIPHY4 rate verified)')
    args = parser.parse_args()
    if args.dry_run:
        return run_dry_run(args.stage_dir, args.enable_front)
    work = args.stage_dir if args.stage_dir is not None else Path(tempfile.mkdtemp(prefix='dada-cam-m2-'))
    prepare_kernel_sources(work)
    dylib = build_media_library(work, enable_front=args.enable_front)
    print(f'Built libdada-camera-media.dylib ({len(dylib)} B) in {work}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
