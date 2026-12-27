"""Port K90's SM8750 camera kernel driver and userland media library to Dada OVX9100."""
from hashlib import sha256
from pathlib import Path
import shutil
import struct
import subprocess

import dada_ovx9100

HERE = Path(__file__).resolve().parent
K90_ROOT = HERE.parent / 'hackios-redmi-k90-annibale'
K90_CAM_KERN = K90_ROOT / 'hackios-xnu-kernel/xnu/files/bsd/dev/annibale'
K90_CAM_HDR = K90_ROOT / 'hackios-xnu-kernel/xnu/files/bsd/sys/annibale_camera.h'
K90_USER = K90_ROOT / 'hackios-xnu-userland/userland/src'

LOADER_RETURN_PATH = Path('osfmk/arm64/loader_return.c')
LOADER_RETURN_SHA = '663b7f13ee0863170a3327c0f1a2fe9fff58d476eb0e356ae2bd2034c5eb99ab'

CAMERA_DEVICE = '/dev/dada-camera'
TORCH_DEVICE = '/dev/redwood-torch'
OFILM_TAB_NAME = 'camera-ovx9100-ofilm-mode24.tab'
SUNNY_TAB_NAME = 'camera-ovx9100-sunny-mode24.tab'
BACK_PROFILE_BYTES = 20696

# Verified against com.qti.sensormodule.dada_{ofilm,sunny}_ovx9100_wide_*.bin mode 24.
OVX9100_WIDTH = 2560
OVX9100_HEIGHT = 1920
OVX9100_STRIDE = 3200
OVX9100_BAYER = 1  # GRBG (driver[152] = 1)
OVX9100_LANE_ASSIGN = 0
OVX9100_LANE_COUNT = 3  # CPHY 3-trio (mode[24] = 3)
OVX9100_SETTLE_COUNT = 20  # mode[31] = 20
OVX9100_VC = 1
OVX9100_DT = 0x2b
OVX9100_OUTPUT_PCLK = 2264502857
OVX9100_LINE_LENGTH = 900
OVX9100_FRAME_LENGTH = 2774
OVX9100_FPS_MILLI = 30067
OVX9100_LINE_NS = 11988  # round(1e9 / (30.06658 * 2774))

MARKERS = (
    b'/dev/dada-camera',
    b'hakios_dada_camera_quiesce',
    b'OVX9100',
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

USER_INJECT_FILES = (
    'inject_media.c',
    'inject_media_mg.inc',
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
)

RPMH_SHIM = r'''#ifndef _DADA_ANNIBALE_RPMH_SHIM_H_
#define _DADA_ANNIBALE_RPMH_SHIM_H_

#include <sys/hakios_rpmh.h>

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


def _pack_profile(vendor):
    tables = dada_ovx9100.profile(vendor)
    _, source_hex = dada_ovx9100.MODULES[vendor]
    power_up = dada_ovx9100.POWER_UP
    power_dn = dada_ovx9100.POWER_DOWN
    reg_entries = tables['init'] + tables['mode'] + tables['on'] + tables['off']
    total = 128 + (len(power_up) + len(power_dn)) * 12 + len(reg_entries) * 12
    if total != BACK_PROFILE_BYTES:
        raise ValueError(f'Unexpected RWCTAB03 size for {vendor}: {total} != {BACK_PROFILE_BYTES}')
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
        raise ValueError(f'Packed profile length mismatch for {vendor}: {len(data)}')
    return data, sha256(data).digest()


def build_profiles():
    """Return dict mapping vendor -> (raw RWCTAB03 bytes, sha256 digest bytes)."""
    return {vendor: _pack_profile(vendor) for vendor in ('ofilm', 'sunny')}


def _c_digest(digest):
    rows = []
    for i in range(0, len(digest), 8):
        rows.append('\t\t' + ', '.join(f'0x{b:02x}' for b in digest[i:i + 8]) + ',')
    return '\n'.join(rows)


def _adapt_kernel_header(text):
    text = text.replace('"/dev/annibale-camera"', f'"{CAMERA_DEVICE}"')
    text = text.replace('#define ANNIBALE_CAMERA_BACK_PROFILE_BYTES 16136u',
                        f'#define ANNIBALE_CAMERA_BACK_PROFILE_BYTES {BACK_PROFILE_BYTES}u')
    return text


def _adapt_profile_inc(text, digests, replace_once):
    ofilm_bytes = _c_digest(digests['ofilm'])
    sunny_bytes = _c_digest(digests['sunny'])
    start = text.index('\tstatic const uint8_t expected[SHA256_DIGEST_LENGTH] = {')
    end = text.index('\tconst struct annibale_camera_profile *profile = data;', start)
    replacement = (
        '\tstatic const uint8_t expected_ofilm[SHA256_DIGEST_LENGTH] = {\n'
        f'{ofilm_bytes}\n'
        '\t};\n'
        '\tstatic const uint8_t expected_sunny[SHA256_DIGEST_LENGTH] = {\n'
        f'{sunny_bytes}\n'
        '\t};\n'
    )
    text = text[:start] + replacement + text[end:]
    text = replace_once(
        text,
        'if (data == NULL || (bytes != CAM_NATIVE_PROFILE_BYTES && bytes != CAM_BACK_PROFILE_BYTES) ||',
        'if (data == NULL || bytes != CAM_BACK_PROFILE_BYTES ||',
    )
    text = replace_once(
        text,
        '\tconst uint8_t *selected = profile->sensor == 1u ? expected_back : expected;\n'
        '\treturn memcmp(digest, selected, sizeof(digest)) == 0 ? 0 : EINVAL;',
        '\tif (profile->sensor != 1u) {\n\t\treturn EINVAL;\n\t}\n'
        '\treturn (memcmp(digest, expected_ofilm, sizeof(digest)) == 0 ||\n'
        '\t    memcmp(digest, expected_sunny, sizeof(digest)) == 0) ? 0 : EINVAL;',
    )
    return text


def _adapt_exposure_inc(text, replace_once):
    text = replace_once(text, '#define OVX8000_M24_FLL_MIN     6250u',
                        f'#define OVX8000_M24_FLL_MIN     {OVX9100_FRAME_LENGTH}u')
    text = replace_once(text, '#define OVX8000_M24_FLL_MAX     12500u',
                        f'#define OVX8000_M24_FLL_MAX     {OVX9100_FRAME_LENGTH * 2}u')
    text = replace_once(text, '#define OVX8000_M24_LINE_NS     5333u',
                        f'#define OVX8000_M24_LINE_NS     {OVX9100_LINE_NS}u')
    return text


def _adapt_hw_inc(text, replace_once):
    """Keep only Dada rear wide OVX9100 supplies, clocks, and probes."""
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
        '\t{ "bobb2",  0u,    ANNIBALE_RPMH_MODE_NONE, false }, /* leave BOB2 voltage and mode as set by boot */\n'
        '\t{ "ldoi1",  1200u, ANNIBALE_RPMH_MODE_HPM,  false }, /* rear wide OVX9100 DVDD (1.2 V) */\n'
        '\t{ "ldob10", 1800u, ANNIBALE_RPMH_MODE_HPM,  false }, /* rear wide OVX9100 DOVDD (1.8 V) */\n'
        '\t{ "ldob8",  3104u, ANNIBALE_RPMH_MODE_HPM,  true  }, /* rear wide VCM AF (on-demand only) */\n'
        '};',
    )
    text = replace_once(
        text,
        '\t\tbool mmcx_ok = annibale_rpmh_arc_vote("mmcx.lvl", ANNIBALE_RPMPD_LEVEL_NOM);\n'
        '\t\tbool mxc_ok = annibale_rpmh_arc_vote("mxc.lvl", ANNIBALE_RPMPD_LEVEL_NOM);\n'
        '\t\tsay("rpmh arc mmcx_return=%u mxc_return=%u\\n", mmcx_ok ? 1u : 0u, mxc_ok ? 1u : 0u);',
        '\t\tbool mmcx_ok = annibale_rpmh_arc_vote("mmcx.lvl", ANNIBALE_RPMPD_LEVEL_SVS);\n'
        '\t\tbool xo_ok = annibale_rpmh_write("xo.lvl", 3u);\n'
        '\t\tsay("rpmh arc mmcx_return=%u xo_return=%u\\n", mmcx_ok ? 1u : 0u, xo_ok ? 1u : 0u);',
    )
    text = replace_once(
        text,
        'static void\n'
        'cam_mux_front_se9_od(void)\n'
        '{\n'
        '\tif (tlmm_base != 0) {\n'
        '\t\ttlmm_config_pin(GPIO_SE9_I2C_SDA, 0, 3, 2, false, false);\n'
        '\t\ttlmm_config_pin(GPIO_SE9_I2C_SCL, 0, 3, 2, false, false);\n'
        '\t}\n'
        '}',
        'static void\n'
        'cam_mux_front_se9_od(void)\n'
        '{\n'
        '\t/* Dada has no K90 SE9 front camera bus. */\n'
        '}',
    )
    spmi_start = text.index('static void\ncam_spmi_front_ldo_probe(const char *tag)\n{')
    spmi_end = text.index('\n#include "annibale_camera_diag.inc"', spmi_start)
    spmi_stub = (
        'static void\n'
        'cam_spmi_front_ldo_probe(const char *tag)\n'
        '{\n'
        '\t(void)tag;\n'
        '\t/* Skip K90 PM8010M front LDO SPMI observer writes on Dada. */\n'
        '}\n'
    )
    text = text[:spmi_start] + spmi_stub + text[spmi_end:]
    text = replace_once(
        text,
        '\tif (tlmm_base != 0) {\n'
        '\t\tcam_mux_front_se9_od();\n'
        '\t\tcam_spmi_front_ldo_probe("open-probe");\n'
        '\t\tod_i2c_sda(GPIO_SE9_I2C_SDA, true);\n'
        '\t\t(void)od_i2c_scl_high(GPIO_SE9_I2C_SCL);\n'
        '\t\tdelay_for_interval(50, NSEC_PER_USEC);\n'
        '\t\tif (od_i2c_read16_reg16(GPIO_SE9_I2C_SDA, GPIO_SE9_I2C_SCL,\n'
        '\t\t    SENSOR_SLAVE7, FRONT_SENSOR_ID_REG, &id) &&\n'
        '\t\t    sensor_id_matches(id, FRONT_SENSOR_ID_EXPECTED, FRONT_SENSOR_ID_MASK)) {\n'
        '\t\t\tfront_chip_id = id;\n'
        '\t\t\tfront_slave_addr = SENSOR_SLAVE7;\n'
        '\t\t\tsay("QUPv3 SE9 I2C front sensor matched at 0x%02x: chip_id=0x%04x\\n", SENSOR_SLAVE7, id);\n'
        '\t\t} else {\n'
        '\t\t\tsay("QUPv3 SE9 I2C front probe NACK/mismatch (sda=%u scl=%u)\\n",\n'
        '\t\t\t    tlmm_get_in(GPIO_SE9_I2C_SDA) ? 1u : 0u,\n'
        '\t\t\t    tlmm_get_in(GPIO_SE9_I2C_SCL) ? 1u : 0u);\n'
        '\t\t}\n'
        '\t}',
        '\t/* Front OV20B SE9 probe skipped on Dada. */',
    )
    return text


def _adapt_clock_inc(text, replace_once):
    text = replace_once(
        text,
        'cam_native_sensor_power(bool up)\n{\n\tbool back = cam_profile->sensor == 1u;',
        'cam_native_sensor_power(bool up)\n{\n\tbool back = cam_profile->sensor == 1u;\n\tif (!back) {\n\t\treturn false;\n\t}',
    )
    text = replace_once(
        text,
        '\t\t\t\tok = cam_native_rcg_write(mclkcc_base, command,',
        '\t\t\t\treg_wr(mclkcc_base, 0x4100u, 0xfu);\n'
        '\t\t\t\treg_wr(mclkcc_base, 0x410cu, 0x3u);\n'
        '\t\t\t\tok = cam_native_rcg_write(mclkcc_base, command,',
    )
    text = replace_once(
        text,
        'ok = ok && annibale_rpmh_regulator(back ? "ldoi1" : "ldom1", back ? 1152u : 1200u,',
        'ok = ok && annibale_rpmh_regulator(back ? "ldoi1" : "ldom1", 1200u,',
    )
    text = replace_once(
        text,
        '\t\t\t    annibale_rpmh_regulator("bobb2", 3296u, power[i].value != 0,\n'
        '\t\t\t    power[i].value != 0 ? ANNIBALE_RPMH_MODE_AUTO : ANNIBALE_RPMH_MODE_NONE);',
        '\t\t\t    annibale_rpmh_regulator("bobb2", 0u, power[i].value != 0, ANNIBALE_RPMH_MODE_NONE);',
    )
    return text


def _adapt_pdaf_inc(text, replace_once):
    return replace_once(text, 'static uint32_t boot_cam_pdaf = 1u;',
                        'static uint32_t boot_cam_pdaf = 0u;')


def _adapt_diag_inc(text, replace_once):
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


def prepare_kernel_sources(work, replace_once):
    """Stage adapted K90 camera headers and includes into work, return transform fns."""
    profiles = build_profiles()
    digests = {vendor: digest for vendor, (_, digest) in profiles.items()}
    (work / 'annibale_rpmh.h').write_text(RPMH_SHIM, encoding='utf-8')
    (work / 'annibale_apps_smmu_private.h').write_text(SMMU_SHIM, encoding='utf-8')
    (work / 'annibale_audio.h').write_text(AUDIO_SHIM, encoding='utf-8')
    (work / 'annibale_input.h').write_text(INPUT_SHIM, encoding='utf-8')
    (work / 'annibale_camera.h').write_text(
        _adapt_kernel_header(K90_CAM_HDR.read_text(encoding='utf-8')), encoding='utf-8')

    for name in KERN_INC_FILES:
        text = (K90_CAM_KERN / name).read_text(encoding='utf-8')
        if name == 'annibale_camera_profile.inc':
            text = _adapt_profile_inc(text, digests, replace_once)
        elif name == 'annibale_camera_exposure.inc':
            text = _adapt_exposure_inc(text, replace_once)
        elif name == 'annibale_camera_hw.inc':
            text = _adapt_hw_inc(text, replace_once)
        elif name == 'annibale_camera_clock.inc':
            text = _adapt_clock_inc(text, replace_once)
        elif name == 'annibale_camera_pdaf.inc':
            text = _adapt_pdaf_inc(text, replace_once)
        elif name == 'annibale_camera_diag.inc':
            text = _adapt_diag_inc(text, replace_once)
        (work / name).write_text(text, encoding='utf-8')

    def camera_source(_original):
        src = (K90_CAM_KERN / 'annibale_camera.c').read_text(encoding='utf-8')
        for header in ('annibale_audio.h', 'annibale_camera.h', 'annibale_input.h', 'annibale_rpmh.h'):
            src = replace_once(src, f'#include <sys/{header}>', f'#include "{header}"')
        src = replace_once(src, '#include <vm/vm_kern.h>',
                           '#include <vm/vm_kern.h>\n#include <vm/vm_kern_xnu.h>')
        src = replace_once(src, '"annibale-camera"', '"dada-camera"')
        src = src.replace('/dev/annibale-camera', CAMERA_DEVICE)
        src = src.replace('annibale_cam:', 'dada_cam(OVX9100):')
        src = replace_once(
            src,
            '#define say(...) printf("dada_cam(OVX9100): " __VA_ARGS__)',
            '#define say(...) redwood_tl("dada_cam(OVX9100): " __VA_ARGS__)',
        )
        src = replace_once(
            src,
            '\t\ttlmm_config_pin(GPIO_WIDE_RESET, 0, 0, 2, true, false);\n'
            '\t\ttlmm_config_pin(GPIO_FRONT_RESET, 0, 0, 2, true, false);\n'
            '\t\ttlmm_config_pin(GPIO_WIDE_MCLK1, 1, 0, 2, false, false);\n'
            '\t\ttlmm_config_pin(GPIO_FRONT_MCLK4, 1, 0, 2, false, false);',
            '\t\ttlmm_config_pin(GPIO_WIDE_RESET, 0, 0, 2, true, false);\n'
            '\t\ttlmm_config_pin(GPIO_WIDE_MCLK1, 1, 0, 2, false, false);',
        )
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
            '\t\tsay("mclk1 cmd=%#x cfg=%#x cbcr=%#x\\n",\n'
            '\t\t    reg_rd(mclkcc_base, MCLKCC_MCLK1_CMD_RCGR),\n'
            '\t\t    reg_rd(mclkcc_base, MCLKCC_MCLK1_CFG_RCGR),\n'
            '\t\t    reg_rd(mclkcc_base, MCLKCC_MCLK1_CBCR));',
        )
        src = replace_once(
            src,
            '\t\ttlmm_set_out(GPIO_WIDE_RESET, true);\n'
            '\t\ttlmm_set_out(GPIO_FRONT_RESET, true);',
            '\t\ttlmm_set_out(GPIO_WIDE_RESET, true);',
        )
        src = src.replace('\t\ttlmm_set_out(GPIO_FRONT_RESET, false);\n', '')
        src = src.replace(
            '\t\treg_wr(mclkcc_base, MCLKCC_MCLK4_CBCR, reg_rd(mclkcc_base, MCLKCC_MCLK4_CBCR) & ~1u);\n',
            '',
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

    def loader_return_source(src):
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


def build_media_library(work):
    """Compile and sign libdada-camera-media.dylib from K90 userland camera sources."""
    from audio_tools import LINKER, SIGNER, verify_bridge_signature, wsl, wsl_path

    media_sdk_path = Path(__file__).resolve().parent.parent / 'toolchain' / 'iPhoneOS16.5.sdk'
    if not media_sdk_path.is_dir():
        raise FileNotFoundError(f'Missing media SDK directory: {media_sdk_path}')
    media_sdk = wsl_path(media_sdk_path)

    stage = work / 'dada-media-src'
    stage.mkdir(parents=True, exist_ok=True)
    for name in USER_INJECT_FILES:
        shutil.copy2(K90_USER / 'inject' / name, stage / name)
    for name in USER_SERVICE_FILES:
        shutil.copy2(K90_USER / 'services' / name, stage / name)

    hdr_path = stage / 'annibale_camera.h'
    hdr = hdr_path.read_text(encoding='utf-8')
    hdr = hdr.replace('"/dev/annibale-camera"', f'"{CAMERA_DEVICE}"')
    hdr = hdr.replace('#define ANNIBALE_CAMERA_BACK_PROFILE_BYTES 16136u',
                      f'#define ANNIBALE_CAMERA_BACK_PROFILE_BYTES {BACK_PROFILE_BYTES}u')
    hdr_path.write_text(hdr, encoding='utf-8')

    native_path = stage / 'camera_device_native.inc'
    native = native_path.read_text(encoding='utf-8')
    native = native.replace('"/annibale/fw/camera-ovx8000-wide-mode24.tab"',
                            f'"/redwood/fw/{OFILM_TAB_NAME}"')
    native = native.replace('"/annibale/fw/camera-ov20b-front-mode4.tab"',
                            '"/redwood/fw/camera-ov20b-front-mode4.tab"')
    native_path.write_text(native, encoding='utf-8')

    dev_path = stage / 'camera_device.c'
    dev = dev_path.read_text(encoding='utf-8')
    dev = dev.replace('"/dev/annibale-torch"', f'"{TORCH_DEVICE}"')
    dev = dev.replace('/dev/annibale-camera', CAMERA_DEVICE)
    out_defs = (
        '#define OUTPUTS 6\n'
        'static const char *const output_names[OUTPUTS] = {\n'
        '\t"PrimaryScaler", "SecondaryScaler", "StillImage",\n'
        '\t"StillImageQuadra", "StillImageRaw", "Depth"\n'
        '};'
    )
    if dev.count(out_defs) != 1:
        raise ValueError('Unexpected output_names block in camera_device.c')
    dev = dev.replace(
        out_defs,
        '#define OUTPUTS 7\n'
        'static const char *const output_names[OUTPUTS] = {\n'
        '\t"PrimaryScaler", "SecondaryScaler", "StillImage",\n'
        '\t"StillImageQuadra", "StillImageRaw", "Depth", "IntermediateTap"\n'
        '};',
        1,
    )
    cfg_log_helper = r'''
static bool
cf_val_to_bool(CFTypeRef value, bool fallback)
{
	if (value == NULL || value == kCFNull) {
		return fallback;
	}
	if (CFGetTypeID(value) == CFBooleanGetTypeID()) {
		return CFBooleanGetValue((CFBooleanRef)value);
	}
	if (CFGetTypeID(value) == CFNumberGetTypeID()) {
		int64_t iv = 0;
		if (CFNumberGetValue((CFNumberRef)value, kCFNumberSInt64Type, &iv)) {
			return iv != 0;
		}
	}
	return fallback;
}

static void
dada_ensure_output_pixel_format(CFMutableDictionaryRef oc, const char *name)
{
	if (oc == NULL || name == NULL || strcmp(name, "Depth") == 0) {
		return;
	}
	bool is_image_output = strcmp(name, "PrimaryScaler") == 0 ||
	    strcmp(name, "SecondaryScaler") == 0 ||
	    strcmp(name, "StillImage") == 0 ||
	    CFDictionaryContainsKey(oc, CFSTR("Width")) ||
	    CFDictionaryContainsKey(oc, CFSTR("Height"));
	if (!is_image_output) {
		return;
	}
	int32_t pf = 0;
	CFTypeRef cur = CFDictionaryGetValue(oc, CFSTR("PixelFormat"));
	if (cur != NULL && CFGetTypeID(cur) == CFNumberGetTypeID()) {
		CFNumberGetValue(cur, kCFNumberSInt32Type, &pf);
	}
	if (pf == 0) {
		int32_t def_pf = 0x34323066; /* '420f' (PF_420F) */
		CFNumberRef num = CFNumberCreate(NULL, kCFNumberSInt32Type, &def_pf);
		if (num != NULL) {
			CFDictionarySetValue(oc, CFSTR("PixelFormat"), num);
			CFRelease(num);
		}
	}
}

static void
dada_log_output_configs(const char *tag, CFDictionaryRef dict)
{
	if (dict == NULL || CFGetTypeID(dict) != CFDictionaryGetTypeID()) {
		say("%s: <null>", tag);
		return;
	}
	CFIndex n = CFDictionaryGetCount(dict);
	const void **keys = calloc((size_t)n + 1, sizeof(void *));
	const void **vals = calloc((size_t)n + 1, sizeof(void *));
	CFDictionaryGetKeysAndValues(dict, keys, vals);
	for (CFIndex i = 0; i < n; i++) {
		char name[64] = "?";
		if (keys[i] != NULL && CFGetTypeID(keys[i]) == CFStringGetTypeID()) {
			CFStringGetCString(keys[i], name, sizeof(name), kCFStringEncodingUTF8);
		}
		if (vals[i] == NULL || CFGetTypeID(vals[i]) != CFDictionaryGetTypeID()) {
			say("%s[%s]: non-dict", tag, name);
			continue;
		}
		CFDictionaryRef sub = vals[i];
		int32_t pf = 0, w = 0, h = 0, cnt = 0;
		CFTypeRef v;
		if ((v = CFDictionaryGetValue(sub, CFSTR("PixelFormat"))) != NULL && CFGetTypeID(v) == CFNumberGetTypeID())
			CFNumberGetValue(v, kCFNumberSInt32Type, &pf);
		if ((v = CFDictionaryGetValue(sub, CFSTR("Width"))) != NULL && CFGetTypeID(v) == CFNumberGetTypeID())
			CFNumberGetValue(v, kCFNumberSInt32Type, &w);
		if ((v = CFDictionaryGetValue(sub, CFSTR("Height"))) != NULL && CFGetTypeID(v) == CFNumberGetTypeID())
			CFNumberGetValue(v, kCFNumberSInt32Type, &h);
		if ((v = CFDictionaryGetValue(sub, CFSTR("BufferPoolCountForCaptureStream"))) != NULL && CFGetTypeID(v) == CFNumberGetTypeID())
			CFNumberGetValue(v, kCFNumberSInt32Type, &cnt);
		char cc[5] = {
			(char)((uint32_t)pf >> 24), (char)((uint32_t)pf >> 16),
			(char)((uint32_t)pf >> 8), (char)((uint32_t)pf), 0
		};
		for (int c = 0; c < 4; c++) {
			if ((unsigned char)cc[c] < 32 || (unsigned char)cc[c] > 126) cc[c] = '.';
		}
		say("%s[%s]: fmt=%s(%08x) %dx%d cnt=%d pool=%d", tag, name, cc, (unsigned)pf, w, h, cnt,
		    CFDictionaryContainsKey(sub, CFSTR("BufferPool")) ? 1 : 0);
	}
	free(keys);
	free(vals);
}
'''
    say_anchor = '#define say annibale_camera_say\n'
    if dev.count(say_anchor) != 1:
        raise ValueError('Unexpected say anchor in camera_device.c')
    dev = dev.replace(say_anchor, say_anchor + cfg_log_helper, 1)
    set_anchor = '\tif (key_is(key, "VideoOutputConfigurations") || key_is(key, "VideoOutputsEnabled") || key_is(key, "VideoOutputHandlers")) {\n\t\tbool configs = key_is(key, "VideoOutputConfigurations"), enabled = key_is(key, "VideoOutputsEnabled");\n\n\t\tsay_once("stream: set", key, value);'
    if dev.count(set_anchor) != 1:
        raise ValueError('Unexpected VideoOutputConfigurations set anchor in camera_device.c')
    dev = dev.replace(
        set_anchor,
        set_anchor + '\n\t\tif (configs) { dada_log_output_configs("vcfg-set", value); }',
        1,
    )
    get_cfg_anchor = (
        '\t\t\t\tif (!CFDictionaryContainsKey(oc, CFSTR("BufferPoolCountForCaptureStream"))) {\n'
        '\t\t\t\t\tput(oc, "BufferPoolCountForCaptureStream", number_i(6));\n'
        '\t\t\t\t}'
    )
    if dev.count(get_cfg_anchor) != 1:
        raise ValueError('Unexpected VideoOutputConfigurations get anchor in camera_device.c')
    dev = dev.replace(
        get_cfg_anchor,
        get_cfg_anchor + '\n\t\t\t\tdada_ensure_output_pixel_format(oc, output_names[i]);',
        1,
    )
    set_merge_anchor = '\t\t\t\t\tout->config = merged;'
    if dev.count(set_merge_anchor) != 1:
        raise ValueError('Unexpected VideoOutputConfigurations merge anchor in camera_device.c')
    dev = dev.replace(
        set_merge_anchor,
        '\t\t\t\t\tdada_ensure_output_pixel_format(merged, out->name);\n' + set_merge_anchor,
        1,
    )
    copy_anchor = '\t\t\tput(d, "Metadata", meta);\n\t\t}\n\t\tpthread_mutex_unlock(&s->lock);\n\t\tvalue = d;'
    if dev.count(copy_anchor) != 1:
        raise ValueError('Unexpected VideoOutputConfigurations copy anchor in camera_device.c')
    dev = dev.replace(
        copy_anchor,
        '\t\t\tput(d, "Metadata", meta);\n\t\t\tdada_log_output_configs("vcfg-get", d);\n\t\t}\n\t\tpthread_mutex_unlock(&s->lock);\n\t\tvalue = d;',
        1,
    )
    anchor = '\tfor (unsigned i = 0; i < sizeof(cameras) / sizeof(cameras[0]); i++) {\n'
    if dev.count(anchor) != 1:
        raise ValueError('Unexpected camera loop in camera_device.c')
    dev = dev.replace(anchor, anchor + '\t\tif (cameras[i].sensor != 1) {\n\t\t\tcontinue;\n\t\t}\n', 1)

    state_replacements = [
        (
            '\tbool            af_locked;      /* LockAFNow: no search but one asked for */\n',
            '\tbool            af_locked;      /* LockAFNow: no search but one asked for */\n'
            '\tbool            multiple_output_support;\n'
            '\tbool            defer_attachments;\n'
            '\tbool            face_detection_enabled;\n',
            'struct stream state fields',
        ),
        (
            '\t} else if (key_is(key, "HasAutoFocusPositionSensor") || key_is(key, "DeferAdditionOfAttachments")) {\n'
            '\t\tvalue = CFRetain(kCFBooleanFalse);\n',
            '\t} else if (key_is(key, "HasAutoFocusPositionSensor")) {\n'
            '\t\tvalue = CFRetain(kCFBooleanFalse);\n'
            '\t} else if (key_is(key, "DeferAdditionOfAttachments")) {\n'
            '\t\tpthread_mutex_lock(&s->lock);\n'
            '\t\tbool v = s->defer_attachments;\n'
            '\t\tpthread_mutex_unlock(&s->lock);\n'
            '\t\tvalue = CFRetain(v ? kCFBooleanTrue : kCFBooleanFalse);\n'
            '\t} else if (key_is(key, "MultipleOutputSupportEnabled")) {\n'
            '\t\tpthread_mutex_lock(&s->lock);\n'
            '\t\tbool v = s->multiple_output_support;\n'
            '\t\tpthread_mutex_unlock(&s->lock);\n'
            '\t\tvalue = CFRetain(v ? kCFBooleanTrue : kCFBooleanFalse);\n'
            '\t} else if (key_is(key, "FaceDetectionEnabled")) {\n'
            '\t\tpthread_mutex_lock(&s->lock);\n'
            '\t\tbool v = s->face_detection_enabled;\n'
            '\t\tpthread_mutex_unlock(&s->lock);\n'
            '\t\tvalue = CFRetain(v ? kCFBooleanTrue : kCFBooleanFalse);\n',
            'stream_copy_property bool getters',
        ),
        (
            '\tif (!say_once("stream: set (not used)", key, value)) {\n',
            '\tif (key_is(key, "MultipleOutputSupportEnabled") ||\n'
            '\t    key_is(key, "DeferAdditionOfAttachments") ||\n'
            '\t    key_is(key, "FaceDetectionEnabled")) {\n'
            '\t\tbool bv = cf_val_to_bool(value, false);\n'
            '\t\tpthread_mutex_lock(&s->lock);\n'
            '\t\tif (key_is(key, "MultipleOutputSupportEnabled")) {\n'
            '\t\t\ts->multiple_output_support = bv;\n'
            '\t\t} else if (key_is(key, "DeferAdditionOfAttachments")) {\n'
            '\t\t\ts->defer_attachments = bv;\n'
            '\t\t} else {\n'
            '\t\t\ts->face_detection_enabled = bv;\n'
            '\t\t}\n'
            '\t\tpthread_mutex_unlock(&s->lock);\n'
            '\t\treturn 0;\n'
            '\t}\n'
            '\tif (!say_once("stream: set (not used)", key, value)) {\n',
            'stream_set_property bool setters',
        ),
        (
            'struct device {\n'
            '\tCFArrayRef      streams;\n'
            '\tCFDictionaryRef supported;\n'
            '};\n',
            'struct device {\n'
            '\tCFArrayRef      streams;\n'
            '\tCFDictionaryRef supported;\n'
            '\tbool            client_is_active;\n'
            '};\n',
            'struct device client_is_active field',
        ),
        (
            '\t} else if (key_is(key, "SupportedSynchronizedStreamsGroups")) {\n'
            '\t\tvalue = CFArrayCreate(NULL, NULL, 0, &kCFTypeArrayCallBacks);\n',
            '\t} else if (key_is(key, "SupportedSynchronizedStreamsGroups")) {\n'
            '\t\tvalue = CFArrayCreate(NULL, NULL, 0, &kCFTypeArrayCallBacks);\n'
            '\t} else if (key_is(key, "ClientIsActive")) {\n'
            '\t\tvalue = CFRetain(__atomic_load_n(&d->client_is_active, __ATOMIC_ACQUIRE)\n'
            '\t\t    ? kCFBooleanTrue : kCFBooleanFalse);\n',
            'device_copy_property ClientIsActive getter',
        ),
        (
            'device_set_property(CMBaseObjectRef o, CFStringRef key, CFTypeRef value)\n'
            '{\n'
            '\t(void)o;\n'
            '\tsay_once("device: set (not used)", key, value);\n'
            '\treturn 0;\n'
            '}\n',
            'device_set_property(CMBaseObjectRef o, CFStringRef key, CFTypeRef value)\n'
            '{\n'
            '\tstruct device *d = derived_storage(o);\n\n'
            '\tif (key_is(key, "ClientIsActive")) {\n'
            '\t\t__atomic_store_n(&d->client_is_active, cf_val_to_bool(value, false), __ATOMIC_RELEASE);\n'
            '\t\treturn 0;\n'
            '\t}\n'
            '\tsay_once("device: set (not used)", key, value);\n'
            '\treturn 0;\n'
            '}\n',
            'device_set_property ClientIsActive setter',
        ),
    ]
    for old_text, new_text, label in state_replacements:
        if dev.count(old_text) != 1:
            raise ValueError(f'Unexpected {label} anchor in camera_device.c')
        dev = dev.replace(old_text, new_text, 1)
    dev_path.write_text(dev, encoding='utf-8')

    worker_path = stage / 'camera_device_worker.inc'
    worker = worker_path.read_text(encoding='utf-8')
    depth_skip = '\t\t\tif (strcmp(out->name, "Depth") == 0) {'
    if worker.count(depth_skip) != 1:
        raise ValueError('Unexpected Depth skip in camera_device_worker.inc')
    worker = worker.replace(
        depth_skip,
        '\t\t\tif (strcmp(out->name, "Depth") == 0 || strcmp(out->name, "IntermediateTap") == 0) {',
        1,
    )
    worker_path.write_text(worker, encoding='utf-8')

    inj_path = stage / 'inject_media.c'
    inj = inj_path.read_text(encoding='utf-8')
    inj = inj.replace('"/dev/annibale-torch"', f'"{TORCH_DEVICE}"')
    inj = inj.replace('/dev/annibale-torch', TORCH_DEVICE)
    inj = inj.replace('/dev/annibale-camera', CAMERA_DEVICE)
    inj = inj.replace(
        '\t\tsysctlbyname("kern.annibale.say", NULL, NULL,\n'
        '\t\t    "media: loaded in deferredmediad\\n", sizeof("media: loaded in deferredmediad\\n"));',
        '\t\tfputs("dada: media: loaded in deferredmediad\\n", stderr);',
    )
    inj = inj.replace('#include "../services/camera_isp.h"', '#include "camera_isp.h"')
    alloc_anchor = (
        'static int\n'
        'ms_allocate_pools(id self, SEL selector, id node)\n'
        '{\n'
        '\tint err = ((int (*)(id, SEL, id))original_ms_allocate_pools)(self, selector, node);'
    )
    if inj.count(alloc_anchor) != 1:
        raise ValueError('Unexpected ms_allocate_pools in inject_media.c')
    inj = inj.replace(
        alloc_anchor,
        'static void\n'
        'dada_log_ms_outputs(id self)\n'
        '{\n'
        '\tSEL outs_sel = sel_registerName("outputs");\n'
        '\tif (self == nil || !((BOOL (*)(id, SEL, SEL))objc_msgSend)(self, sel_registerName("respondsToSelector:"), outs_sel)) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tid outs = ((id (*)(id, SEL))objc_msgSend)(self, outs_sel);\n'
        '\tif (outs == nil || !((BOOL (*)(id, SEL, SEL))objc_msgSend)(outs, sel_registerName("respondsToSelector:"), sel_registerName("count"))) {\n'
        '\t\treturn;\n'
        '\t}\n'
        '\tunsigned long n = ((unsigned long (*)(id, SEL))objc_msgSend)(outs, sel_registerName("count"));\n'
        '\tsay("dada: media: ms_allocate_pools outputs=%lu\\n", n);\n'
        '\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(self, sel_registerName("respondsToSelector:"), sel_registerName("previewOutput"))) {\n'
        '\t\tid pout = ((id (*)(id, SEL))objc_msgSend)(self, sel_registerName("previewOutput"));\n'
        '\t\tid pconn = (pout != nil && ((BOOL (*)(id, SEL, SEL))objc_msgSend)(pout, sel_registerName("respondsToSelector:"), sel_registerName("connection")))\n'
        '\t\t    ? ((id (*)(id, SEL))objc_msgSend)(pout, sel_registerName("connection")) : nil;\n'
        '\t\tid pvfmt = (pout != nil && ((BOOL (*)(id, SEL, SEL))objc_msgSend)(pout, sel_registerName("respondsToSelector:"), sel_registerName("videoFormat")))\n'
        '\t\t    ? ((id (*)(id, SEL))objc_msgSend)(pout, sel_registerName("videoFormat")) : nil;\n'
        '\t\tuint32_t ppf = 0;\n'
        '\t\tunsigned long pw = 0, ph = 0;\n'
        '\t\tif (pvfmt != nil) {\n'
        '\t\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(pvfmt, sel_registerName("respondsToSelector:"), sel_registerName("pixelFormat")))\n'
        '\t\t\t\tppf = ((uint32_t (*)(id, SEL))objc_msgSend)(pvfmt, sel_registerName("pixelFormat"));\n'
        '\t\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(pvfmt, sel_registerName("respondsToSelector:"), sel_registerName("width")))\n'
        '\t\t\t\tpw = ((unsigned long (*)(id, SEL))objc_msgSend)(pvfmt, sel_registerName("width"));\n'
        '\t\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(pvfmt, sel_registerName("respondsToSelector:"), sel_registerName("height")))\n'
        '\t\t\t\tph = ((unsigned long (*)(id, SEL))objc_msgSend)(pvfmt, sel_registerName("height"));\n'
        '\t\t}\n'
        '\t\tchar ppfs[5] = "----";\n'
        '\t\tfourcc_text(ppf, ppfs);\n'
        '\t\tsay("dada: media: previewOut=%p conn=%p fmt=0x%08x (%s %lux%lu)\\n", (void *)pout, (void *)pconn, ppf, ppfs, pw, ph);\n'
        '\t}\n'
        '\tfor (unsigned long i = 0; i < n; i++) {\n'
        '\t\tid o = ((id (*)(id, SEL, unsigned long))objc_msgSend)(outs, sel_registerName("objectAtIndex:"), i);\n'
        '\t\tif (o == nil) continue;\n'
        '\t\tconst char *nm = "?";\n'
        '\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(o, sel_registerName("respondsToSelector:"), sel_registerName("name"))) {\n'
        '\t\t\tid ns = ((id (*)(id, SEL))objc_msgSend)(o, sel_registerName("name"));\n'
        '\t\t\tif (ns != nil && ((BOOL (*)(id, SEL, SEL))objc_msgSend)(ns, sel_registerName("respondsToSelector:"), sel_registerName("UTF8String")))\n'
        '\t\t\t\tnm = ((const char *(*)(id, SEL))objc_msgSend)(ns, sel_registerName("UTF8String"));\n'
        '\t\t}\n'
        '\t\tuint32_t pf = 0, w = 0, h = 0, mt = 0, pool_pf = 0;\n'
        '\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(o, sel_registerName("respondsToSelector:"), sel_registerName("mediaType")))\n'
        '\t\t\tmt = ((uint32_t (*)(id, SEL))objc_msgSend)(o, sel_registerName("mediaType"));\n'
        '\t\tid vf = ((BOOL (*)(id, SEL, SEL))objc_msgSend)(o, sel_registerName("respondsToSelector:"), sel_registerName("videoFormat"))\n'
        '\t\t    ? ((id (*)(id, SEL))objc_msgSend)(o, sel_registerName("videoFormat")) : nil;\n'
        '\t\tif (vf != nil) {\n'
        '\t\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(vf, sel_registerName("respondsToSelector:"), sel_registerName("pixelFormat")))\n'
        '\t\t\t\tpf = ((uint32_t (*)(id, SEL))objc_msgSend)(vf, sel_registerName("pixelFormat"));\n'
        '\t\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(vf, sel_registerName("respondsToSelector:"), sel_registerName("width")))\n'
        '\t\t\t\tw = ((uint32_t (*)(id, SEL))objc_msgSend)(vf, sel_registerName("width"));\n'
        '\t\t\tif (((BOOL (*)(id, SEL, SEL))objc_msgSend)(vf, sel_registerName("respondsToSelector:"), sel_registerName("height")))\n'
        '\t\t\t\th = ((uint32_t (*)(id, SEL))objc_msgSend)(vf, sel_registerName("height"));\n'
        '\t\t}\n'
        '\t\tid pool = ((BOOL (*)(id, SEL, SEL))objc_msgSend)(o, sel_registerName("respondsToSelector:"), sel_registerName("preparedSharedPixelBufferPool"))\n'
        '\t\t    ? ((id (*)(id, SEL))objc_msgSend)(o, sel_registerName("preparedSharedPixelBufferPool")) : nil;\n'
        '\t\tif (pool != nil && ((BOOL (*)(id, SEL, SEL))objc_msgSend)(pool, sel_registerName("respondsToSelector:"), sel_registerName("pixelFormat")))\n'
        '\t\t\tpool_pf = ((uint32_t (*)(id, SEL))objc_msgSend)(pool, sel_registerName("pixelFormat"));\n'
        '\t\tchar pfs[5] = "----", pps[5] = "----", mts[5] = "----";\n'
        '\t\tfourcc_text(pf, pfs); fourcc_text(pool_pf, pps); fourcc_text(mt, mts);\n'
        '\t\tsay("dada: media:   out[%lu] name=%s mt=%s(%08x) fmt=%s(%08x) %ux%u sharedPool=%p(%s/%08x)\\n",\n'
        '\t\t    i, nm ? nm : "?", mts, mt, pfs, pf, w, h, pool, pps, pool_pf);\n'
        '\t}\n'
        '}\n\n'
        'static int\n'
        'ms_allocate_pools(id self, SEL selector, id node)\n'
        '{\n'
        '\tdada_log_ms_outputs(self);\n'
        '\tint err = ((int (*)(id, SEL, id))original_ms_allocate_pools)(self, selector, node);',
        1,
    )
    inj_path.write_text(inj, encoding='utf-8')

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
