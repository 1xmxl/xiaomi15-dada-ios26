"""Stage V103 Xiaomi 15 (dada) /dev/annibale-sensors + ADSP FastRPC + AnnibaleSPU kernel sources.

Cleanly adapts K90 SM8750 (annibale) battle-tested ADSP SSC QMI sensors, FastRPC sensorspd/apps_std
listener, and AppleSPUHIDDevice (AnnibaleSPU) to Xiaomi 15 (dada):
  - Pure ADSP SSC QMI mode (K90-specific hardware I2C bitbang disabled)
  - Disjoint [80..96 MiB) lowdma carveout (zero overlap with [0..4M) Audio, [4..80M) Wi-Fi7, [96..128M) MPSS)
  - Xiaomi 15 apps_std paths: /odm/ -> /redwood/sensors/odm/, /vendor/ -> /redwood/sensors/vendor/,
    /mnt/vendor/persist/ -> /private/var/dada/persist/
  - fix40 shutdown guard: dada_adsp_fastrpc_quiesce() NEVER touches power-gated ADSP SMMU MMIO
  - Non-virtual IORegistryEntry::setRegistryEntryID() (zero vtable / struct ABI change)
"""
from pathlib import Path

K90_XNU = Path(r'C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce\work\v103\repos\k90-kern-port\xnu\files')


def r1(s: str, old: str, new: str, label: str) -> str:
    n = s.count(old)
    assert n == 1, f'Anchor mismatch [{label}]: expected 1, got {n}'
    return s.replace(old, new, 1)


def stage_sensors_headers_and_sources(ov: Path) -> None:
    """Populate overlay directory `ov` with V103 sensors, FastRPC, and AnnibaleSPU sources & shims."""
    sys_dir = ov / 'bsd/sys'
    dev_dir = ov / 'bsd/dev'
    iokit_dir = ov / 'iokit/Kernel'
    sys_dir.mkdir(parents=True, exist_ok=True)
    dev_dir.mkdir(parents=True, exist_ok=True)
    iokit_dir.mkdir(parents=True, exist_ok=True)

    # 1. Exact K90 public headers for sensors and QRTR
    (sys_dir / 'annibale_sensors.h').write_text(
        (K90_XNU / 'bsd/sys/annibale_sensors.h').read_text(encoding='utf-8'),
        encoding='utf-8',
        newline='\n',
    )
    (sys_dir / 'annibale_qrtr.h').write_text(
        (K90_XNU / 'bsd/sys/annibale_qrtr.h').read_text(encoding='utf-8'),
        encoding='utf-8',
        newline='\n',
    )

    # 2. Minimal local shims for headers referenced by annibale_sensors.c (kept strictly in sensor_inc/)
    inc_dir = dev_dir / 'v103_sensors_inc'
    inc_dir.mkdir(parents=True, exist_ok=True)
    (inc_dir / 'sys').mkdir(exist_ok=True)

    (inc_dir / 'sys/annibale_input.h').write_text(
        '#pragma once\n'
        '#include <stdbool.h>\n'
        '#include <stddef.h>\n'
        'extern bool hakios_dada_panel_is_off(void);\n'
        'extern bool redwood_input_panel_is_dark(void) __attribute__((weak));\n'
        'static inline bool annibale_panel_is_off(void) {\n'
        '\treturn hakios_dada_panel_is_off() ||\n'
        '\t    (redwood_input_panel_is_dark != NULL && redwood_input_panel_is_dark());\n'
        '}\n',
        encoding='utf-8',
        newline='\n',
    )
    (inc_dir / 'sys/annibale_rpmh.h').write_text(
        '#pragma once\n'
        '#include <stdbool.h>\n'
        '#include <stdint.h>\n'
        '#define ANNIBALE_RPMH_MODE_HPM 7u\n'
        'extern bool hakios_rpmh_regulator(const char *name, uint32_t mv, bool enable, uint32_t mode);\n'
        'static inline bool annibale_rpmh_regulator(const char *name, uint32_t mv, bool enable, uint32_t mode) {\n'
        '\treturn hakios_rpmh_regulator(name, mv, enable, mode);\n'
        '}\n',
        encoding='utf-8',
        newline='\n',
    )
    (inc_dir / 'sys/annibale_rest.h').write_text(
        '#pragma once\n'
        '#include <kern/clock.h>\n'
        '#include <kern/sched_prim.h>\n'
        '#include <stdbool.h>\n'
        '#include <stddef.h>\n'
        'extern bool hakios_dada_panel_is_off(void);\n'
        'extern bool redwood_input_panel_is_dark(void) __attribute__((weak));\n'
        'static inline void annibale_rest(unsigned awake_ms, unsigned dark_ms) {\n'
        '\tbool dark = hakios_dada_panel_is_off() ||\n'
        '\t    (redwood_input_panel_is_dark != NULL && redwood_input_panel_is_dark());\n'
        '\tunsigned ms = dark ? dark_ms : awake_ms;\n'
        '\tif (ms == 0) return;\n'
        '\tdelay_for_interval(ms, NSEC_PER_MSEC);\n'
        '}\n',
        encoding='utf-8',
        newline='\n',
    )
    (inc_dir / 'annibale_ufshc.h').write_text(
        '#pragma once\n'
        '#include <stdint.h>\n'
        '#include <sys/errno.h>\n'
        'static inline int ufshc_read_case_temp(int32_t *deci_c, uint64_t *at, uint32_t *raw, uint32_t *flags) {\n'
        '\t(void)deci_c; (void)at; (void)raw; (void)flags;\n'
        '\treturn ENOTSUP;\n'
        '}\n',
        encoding='utf-8',
        newline='\n',
    )

    # 3. Copy K90 sensor .inc files (SSC + extra pedometer + inert i2c/probe/scan)
    for fn in (
        'annibale_sensors_i2c.inc',
        'annibale_sensors_probe.inc',
        'annibale_sensors_scan.inc',
        'annibale_sensors_ssc.inc',
        'annibale_sensors_ssc_extra.inc',
    ):
        txt = (K90_XNU / 'bsd/dev/annibale' / fn).read_text(encoding='utf-8')
        if fn == 'annibale_sensors_ssc.inc':
            # V2 is the production ABI. Keep V1 diagnostic permissions separate.
            for axis in ('gyro', 'mag'):
                txt = r1(txt, axis+'_diag_enabled == 1',
                         '(motion_service_enabled || '+axis+'_diag_enabled == 1)', 'ssc:discover_'+axis)
                txt = r1(txt, 'if ('+axis+'_diag_enabled != 1)',
                         'if (!motion_service_enabled && '+axis+'_diag_enabled != 1)', 'ssc:lookup_'+axis)
            # Default 25 Hz accel/gyro for crisp Xiaomi 15 auto-rotation & compass
            txt = r1(
                txt,
                '#define SSC_MOTION_RATE_F32              0x40a00000u',
                '#define SSC_MOTION_RATE_F32              0x41c80000u /* 25.0 Hz for Xiaomi 15 auto-rotation/compass */',
                'ssc:motion_rate_25hz',
            )
        (inc_dir / fn).write_text(txt, encoding='utf-8', newline='\n')

    # 4. Adapt annibale_sensors.c: pure ADSP SSC mode on Xiaomi 15, export annibale_sensors_init & quiesce hook
    sens_c = (K90_XNU / 'bsd/dev/annibale/annibale_sensors.c').read_text(encoding='utf-8')
    sens_c = r1(
        sens_c,
        'extern void loader_log_line_sync(const char *line);',
        'static inline void loader_log_line_sync(const char *line) { loader_log_line(line); }\n'
        'SYSCTL_NODE(_kern, OID_AUTO, annibale, CTLFLAG_RW | CTLFLAG_LOCKED, 0, "Xiaomi 15 sensor sysctls");',
        'sensors:log_sync_and_sysctl_node',
    )
    sens_c = r1(
        sens_c,
        'extern int annibale_spu_post_event(uint64_t registry_id, const void *data, uint32_t length);',
        'extern int annibale_spu_post_event(uint64_t registry_id, const void *data, uint32_t length);\n'
        'extern bool AnnibaleSPUStart(void);\n'
        'extern void dada_adsp_fastrpc_start(void);\n'
        'extern void dada_adsp_fastrpc_quiesce(void);\n'
        'extern void dada_adsp_fastrpc_reset_on_ssr(void);\n'
        'extern void dada_qrtr_service_event(bool arrived, uint32_t node, uint32_t port);\n'
        'static inline bool annibale_platform_is_annibale(void) { return true; }\n'
        'int annibale_cpufreq_thermal_snapshot(struct annibale_thermal_snapshot_v1 *out) { (void)out; return ENOTSUP; }',
        'sensors:shims',
    )
    # Never run K90 GPIO I2C bitbang on Xiaomi 15 unless explicitly forced
    sens_c = r1(
        sens_c,
        '\tif (hw_i2c_mode > 0) {\n',
        '\tif (0 && hw_i2c_mode > 0) {\n',
        'sensors:disable_k90_i2c',
    )
    sens_c = r1(
        sens_c,
        '\tif (probe_mode > 0) {\n\t\tsensors_probe_run();\n\t}\n',
        '\t(void)probe_mode;\n',
        'sensors:disable_k90_probe',
    )
    sens_c = r1(
        sens_c,
        '\t\tstruct annibale_sensor_sample in_sample;\n',
        '\t\tstruct annibale_sensor_sample in_sample = { 0 };\n',
        'sensors:zero_init_in_sample',
    )
    sens_c = r1(
        sens_c,
        '\tsay("sensors: /dev/annibale-sensors ready (kern.annibale.als_lux=%u, kern.annibale.prox_near=%u)\\n",',
        '\t(void)AnnibaleSPUStart();\n'
        '\tdada_adsp_fastrpc_start();\n'
        '\tsay("dada-sensors: /dev/annibale-sensors ready (ADSP SSC only, K90 GPIO bitbang disabled; als_lux=%u, prox_near=%u)\\n",',
        'sensors:start_spu_fastrpc',
    )
    # Append the redwood_sensors_* weak-hook overrides expected by redwood_adsp.c & loader_return.c
    sens_c += '''
/* ---- V103 Xiaomi 15 ADSP weak-hook bindings (called by redwood_adsp.c & loader_return.c) ---- */
void
redwood_sensors_adsp_up(void)
{
	dada_adsp_fastrpc_start();
}

void
redwood_sensors_adsp_down(void)
{
	dada_qrtr_service_event(false, 0u, 0u);
	dada_adsp_fastrpc_reset_on_ssr();
}

void
redwood_sensors_service_event(bool arrived, uint32_t node, uint32_t port)
{
	dada_qrtr_service_event(arrived, node, port);
}

void
redwood_sensors_quiesce(void)
{
	dada_adsp_fastrpc_quiesce();
}
'''
    sens_c = r1(sens_c, 'static uint32_t accel_diag_enabled,',
                'static uint32_t motion_service_enabled;\nstatic uint32_t accel_diag_enabled,', 'motion:flag')
    key = 'PE_parse_boot_argn("sensors_gyro_diag",'
    sens_c = r1(sens_c, key,
        'PE_parse_boot_argn("dada_imu_orient", &motion_service_enabled, sizeof(motion_service_enabled));\n\t'+key,
        'motion:service')
    for axis in ('accel','gyro','mag'):
        # No new ioctl or command line fields. Keep suser() and existing locked snapshot.
        cond = 'if ('+axis+'_diag_enabled != 1) return ENOTTY;'
        sens_c = r1(sens_c, cond,
            'if ('+axis+'_diag_enabled != 1 && !(motion_service_enabled && cmd == ANNIBALE_SENSORS_GET_'
            +axis.upper()+'_V2)) return ENOTTY;', 'motion:'+axis)
    (inc_dir / 'annibale_sensors_v103.c').write_text(sens_c, encoding='utf-8', newline='\n')

    # 5. Stage K90 FastRPC sub-includes with Xiaomi 15 paths, disjoint [80..96 MiB) lowdma, and fix40 SMMU quiesce
    smmu_inc = (K90_XNU / 'bsd/dev/annibale/annibale_adsp_fastrpc_smmu.inc').read_text(encoding='utf-8')
    # fix40: NEVER touch power-gated ADSP SMMU MMIO during shutdown quiesce!
    smmu_inc += '''
static void
adsp_fastrpc_smmu_clear_sw_only(void)
{
	for (uint32_t k = 0; k < ADSP_FASTRPC_STREAM_COUNT; k++) {
		adsp_fastrpc_smmu_slots[k] = -1;
		adsp_fastrpc_smmu_slot_owned[k] = false;
	}
	adsp_fastrpc_smmu_bank_owned = false;
	adsp_fastrpc_smmu_bank = 0;
	adsp_fastrpc_smmu_ready = false;
}
'''
    (inc_dir / 'annibale_adsp_fastrpc_smmu.inc').write_text(smmu_inc, encoding='utf-8', newline='\n')

    rpc_inc = (K90_XNU / 'bsd/dev/annibale/annibale_adsp_fastrpc_rpc.inc').read_text(encoding='utf-8')
    # Replace lowdma_pick with Xiaomi 15 strictly disjoint [80..96 MiB) window:
    #   [0..4M) Audio, [4..80M) Wi-Fi7, [80..96M) FastRPC (12M heap + 256K staging + 4K TZ page), [96..128M) MPSS
    old_pick_start = rpc_inc.index('static bool\nadsp_fastrpc_lowdma_pick(')
    old_pick_end = rpc_inc.index('#ifndef ADSP_FASTRPC_HOST_TEST', old_pick_start)
    new_pick = '''static bool
adsp_fastrpc_lowdma_pick(uint64_t low, uint64_t mb,
    uint64_t *heap_pa_out, uint64_t *buf_pa_out)
{
	return dada_fastrpc_lowdma_layout(low, mb, heap_pa_out, buf_pa_out);
}

'''
    rpc_inc = rpc_inc[:old_pick_start] + new_pick + rpc_inc[old_pick_end:]
    (inc_dir / 'annibale_adsp_fastrpc_rpc.inc').write_text(rpc_inc, encoding='utf-8', newline='\n')

    apps_inc = (K90_XNU / 'bsd/dev/annibale/annibale_adsp_apps_std.inc').read_text(encoding='utf-8')
    apps_inc = r1(
        apps_inc,
        '\t{ "/mnt/vendor/persist/", "/private/var/annibale/persist/", true },\n'
        '\t{ "/vendor/", "/private/var/annibale/vendor/", false },\n'
        '\t{ "/odm/", "/private/var/annibale/odm/", false },',
        '\t{ "/mnt/vendor/persist/", "/private/var/dada/persist/", true },\n'
        '\t{ "/vendor/", "/redwood/sensors/vendor/", false },\n'
        '\t{ "/odm/", "/redwood/sensors/odm/", false },',
        'apps_std:dada_paths',
    )
    apps_inc = r1(
        apps_inc,
        'vnode_lookup("/private/var/annibale", 0, &vp, ctx)',
        'vnode_lookup("/private/var/dada/persist", 0, &vp, ctx)',
        'apps_std:dada_ready_dir',
    )
    (inc_dir / 'annibale_adsp_apps_std.inc').write_text(apps_inc, encoding='utf-8', newline='\n')

    # 6. Build clean dada_adsp_fastrpc.c wrapper driving K90 FastRPC state machine over redwood_adsp_fastrpc_*
    frpc_inc = (K90_XNU / 'bsd/dev/annibale/annibale_adsp_fastrpc.inc').read_text(encoding='utf-8')
    # Replace low-level K90 GLINK functions with clean redwood_adsp_fastrpc_* transport
    cut_tx = frpc_inc.index('static void\nadsp_fastrpc_queue_intents(')
    sess_reset_start = frpc_inc.index('static void\nadsp_fastrpc_sess_reset(')
    sess_reset_end = frpc_inc.index('static void\nadsp_fastrpc_reset(')
    sess_reset_fn = frpc_inc[sess_reset_start:sess_reset_end]
    cut_send = frpc_inc.index('static bool\nadsp_fastrpc_send_invoke(')
    rx_end = frpc_inc.index('static bool\nadsp_fastrpc_has_pending(')
    send_to_rx = frpc_inc[cut_send:frpc_inc.index('static bool\nadsp_fastrpc_rx_chunk(')]

    # Patch adsp_fastrpc_root_start to check redwood_adsp_fastrpc_is_open() instead of K90 glink_intent_lock
    tail = frpc_inc[rx_end:]
    tail = r1(
        tail,
        '#ifndef ADSP_FASTRPC_HOST_TEST\n\tlck_mtx_lock(&glink_rx_lock);\n#endif',
        '\tlck_mtx_lock(&dada_fastrpc_rx_lock);',
        'fastrpc:rx_lock',
    )
    tail = r1(
        tail,
        '#ifndef ADSP_FASTRPC_HOST_TEST\n\tlck_mtx_unlock(&glink_rx_lock);\n#endif',
        '\tlck_mtx_unlock(&dada_fastrpc_rx_lock);',
        'fastrpc:rx_unlock',
    )
    old_root_start = '''static void
adsp_fastrpc_root_start(uint64_t now)
{
\tbool has_intent = false;

\tlck_mtx_lock(&glink_intent_lock);
\thas_intent = (adsp_fastrpc_intents.head != NULL);
\tlck_mtx_unlock(&glink_intent_lock);
\tif (!has_intent) {
\t\t/* ADSP fastrpcglink-apps-dsp queues TX intents only after GLINK_RX_INTENT_REQ. */
\t\tif (adsp_fastrpc_intent_reqs == 0 ||
\t\t    now - adsp_fastrpc_intent_req_us >= ADSP_FASTRPC_INTENT_REQ_INTERVAL_US) {
\t\t\tif (adsp_fastrpc_intent_reqs < ADSP_FASTRPC_INTENT_REQ_RETRIES) {
\t\t\t\tif (adsp_fastrpc_intent_reqs == 0) {
\t\t\t\t\tsay("fastrpc: requesting remote intent (%uB)\\n",
\t\t\t\t\t    ADSP_FASTRPC_REMOTE_INTENT_MIN);
\t\t\t\t}
\t\t\t\tadsp_fastrpc_intent_reqs++;
\t\t\t\tadsp_fastrpc_intent_req_us = now;
\t\t\t\tglink_send_cmd2(GLINK_RX_INTENT_REQ, adsp_fastrpc_our_cid,
\t\t\t\t    ADSP_FASTRPC_REMOTE_INTENT_MIN);
\t\t\t} else {
\t\t\t\tsay("fastrpc: no remote intent after %u requests\\n",
\t\t\t\t    adsp_fastrpc_intent_reqs);
\t\t\t\tadsp_fastrpc_root.stage = FASTRPC_STAGE_FAILED;
\t\t\t}
\t\t}
\t\treturn;
\t}
\tif (!adsp_fastrpc_smmu_configure() || !adsp_fastrpc_ensure_mem()) {
\t\tadsp_fastrpc_root.stage = FASTRPC_STAGE_FAILED;
\t\treturn;
\t}
\tadsp_fastrpc_queue_tx(&adsp_fastrpc_root, FASTRPC_TX_ATTACH_ROOT);
}'''
    new_root_start = '''static void
adsp_fastrpc_root_start(uint64_t now)
{
\t(void)now;
\tif (!redwood_adsp_fastrpc_is_open() || __atomic_load_n(&dada_fastrpc_quiesced, __ATOMIC_ACQUIRE)) {
\t\treturn;
\t}
\tif (!adsp_fastrpc_smmu_configure() || !adsp_fastrpc_ensure_mem()) {
\t\tadsp_fastrpc_root.stage = FASTRPC_STAGE_FAILED;
\t\treturn;
\t}
\tadsp_fastrpc_queue_tx(&adsp_fastrpc_root, FASTRPC_TX_ATTACH_ROOT);
}'''
    tail = r1(tail, old_root_start, new_root_start, 'fastrpc:root_start')
    tail = r1(
        tail,
        'say("fastrpc: sensors session waits for /private/var/annibale on the data volume\\n");',
        'say("dada-fastrpc: sensors session waits for /private/var/dada/persist on the data volume\\n");',
        'fastrpc:wait_msg',
    )
    tail = r1(
        tail,
        '\tif (!adsp_fastrpc_ready) {\n',
        '\tif (!redwood_adsp_fastrpc_is_open() || __atomic_load_n(&dada_fastrpc_quiesced, __ATOMIC_ACQUIRE)) {\n',
        'fastrpc:ready_check',
    )
    # Strip K90-private adsp_glink_our_cid_for at the end of tail
    tail = tail[:tail.index('static uint16_t\nadsp_glink_our_cid_for(')]

    # Build the self-contained dada_adsp_fastrpc.c + QRTR shim + TZ hyp_assign
    frpc_head = frpc_inc[:cut_tx]
    # Remove K90-only adsp_fastrpc_intents struct reference in header part if present
    frpc_head = frpc_head.replace('static struct glink_remote_intent_list adsp_fastrpc_intents;\n', '')
    frpc_head = frpc_head.replace('static struct glink_intent_pool adsp_fastrpc_intents;\n', '')
    frpc_head = frpc_head.replace('static struct adsp_fastrpc_rx_state adsp_fastrpc_rx;\n', '')

    dada_fastrpc_c = f'''/*
 * V103 Xiaomi 15 (dada) ADSP FastRPC sensorspd/apps_std listener + ADSP QRTR shim for /dev/annibale-sensors.
 * Connects K90 battle-tested FastRPC state machine onto redwood_adsp_fastrpc_* & redwood_adsp_qrtr_*.
 */
#include <kern/clock.h>
#include <kern/kalloc.h>
#include <kern/locks.h>
#include <kern/sched_prim.h>
#include <kern/thread.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <machine/machine_routines.h>
#include <pexpert/pexpert.h>
#include <sys/errno.h>
#include <sys/fcntl.h>
#include <sys/kauth.h>
#include <sys/namei.h>
#include <sys/stat.h>
#include <sys/systm.h>
#include <sys/uio.h>
#include <sys/vnode.h>
#include <sys/annibale_qrtr.h>
#include <vm/pmap.h>
#include <vm/vm_kern.h>
#include <vm/vm_kern_xnu.h>

extern vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern vm_offset_t ml_io_map_wcomb(vm_offset_t phys_addr, vm_size_t size);
extern vm_offset_t ml_io_map_unmappable(vm_offset_t phys_addr, vm_size_t size, unsigned int flags);
extern void ml_io_unmap(vm_offset_t addr, vm_size_t size);
extern uint64_t kvtophys(vm_offset_t va);
extern vnode_t rootvnode;
extern void loader_log_line(const char *line);

static uint64_t
now_us(void)
{{
	uint64_t ns = 0;
	absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
	return ns / 1000ULL;
}}

typedef void (*redwood_adsp_qrtr_rx_t)(uint32_t from_node, uint32_t from_port, uint32_t to_port,
    const uint8_t *data, uint32_t length);
typedef void (*redwood_adsp_fastrpc_rx_t)(const uint8_t *data, uint32_t length);

extern bool redwood_adsp_qrtr_find(uint32_t service, uint32_t *node_out, uint32_t *port_out);
extern int  redwood_adsp_qrtr_send(uint32_t from_port, uint32_t to_node, uint32_t to_port,
    const void *data, uint32_t length);
extern int  redwood_adsp_qrtr_del_client(uint32_t local_port);
extern void redwood_adsp_qrtr_set_rx(uint32_t local_port, redwood_adsp_qrtr_rx_t cb);
extern bool redwood_adsp_fastrpc_is_open(void);
extern int  redwood_adsp_fastrpc_send(const void *data, uint32_t length);
extern void redwood_adsp_fastrpc_set_rx(redwood_adsp_fastrpc_rx_t cb);

#define say(fmt, ...) do {{ \\
	char _dfl[220]; \\
	snprintf(_dfl, sizeof(_dfl), fmt, ##__VA_ARGS__); \\
	loader_log_line(_dfl); \\
	printf("%s", _dfl); \\
}} while (0)

/* ---- Lightweight ADSP QRTR multiplexer for SNS_CLIENT (svc 400) ---- */
struct annibale_qrtr_port {{
	bool used;
	uint32_t port_num;
	uint32_t lookup_svc;
	bool lookup_asked;
	bool notified_up;
	uint32_t last_node, last_port;
	annibale_qrtr_receive_t rx;
	annibale_qrtr_server_t srv;
	void *ctx;
}};

static LCK_GRP_DECLARE(dada_qrtr_lck_grp, "dada-adsp-qrtr");
#define annibale_ipc_lock_group dada_qrtr_lck_grp
static LCK_MTX_DECLARE(dada_qrtr_lck, &dada_qrtr_lck_grp);
static LCK_MTX_DECLARE(dada_fastrpc_rx_lock, &dada_qrtr_lck_grp);
static LCK_MTX_DECLARE(dada_tz_lck, &dada_qrtr_lck_grp);
static LCK_MTX_DECLARE(adsp_fastrpc_lock, &dada_qrtr_lck_grp);

/* Share the REAL global apps_smmu@15000000 mutex with Camera M2, AudioReach, and PCIe! */
extern lck_mtx_t redwood_smmu_lock;
static void annibale_apps_smmu_lock(void) {{ lck_mtx_lock(&redwood_smmu_lock); }}
static void annibale_apps_smmu_unlock(void) {{ lck_mtx_unlock(&redwood_smmu_lock); }}
extern bool annibale_camera_smmu_bank_retained(uint32_t bank) __attribute__((weak));
static bool
dada_smmu_bank_reserved(uint32_t bank)
{{
	/* Never touch cb=2 (reserved for hakios_dada_dpu 6-slot dynamic SMMU zero-copy) or camera's bank. */
	if (bank == 2u) return true;
	return annibale_camera_smmu_bank_retained != NULL && annibale_camera_smmu_bank_retained(bank);
}}
#define annibale_camera_smmu_bank_retained(b) dada_smmu_bank_reserved(b)

static struct annibale_qrtr_port dada_qrtr_ports[4];
static uint32_t dada_sns_node, dada_sns_port;
static bool dada_sns_up;

static void
dada_qrtr_dispatch_rx(uint32_t from_node, uint32_t from_port, uint32_t to_port,
    const uint8_t *data, uint32_t length)
{{
	annibale_qrtr_receive_t rx = NULL;
	void *ctx = NULL;

	lck_mtx_lock(&dada_qrtr_lck);
	for (unsigned i = 0; i < 4u; i++) {{
		if (dada_qrtr_ports[i].used && dada_qrtr_ports[i].rx != NULL &&
		    (to_port == 0 || dada_qrtr_ports[i].port_num == to_port)) {{
			rx = dada_qrtr_ports[i].rx;
			ctx = dada_qrtr_ports[i].ctx;
			break;
		}}
	}}
	lck_mtx_unlock(&dada_qrtr_lck);
	if (rx != NULL) {{
		rx(ctx, from_node, from_port, data, length);
	}}
}}

static struct annibale_qrtr_port *
dada_qrtr_open(annibale_qrtr_receive_t rx, annibale_qrtr_server_t srv, void *ctx)
{{
	struct annibale_qrtr_port *out = NULL;
	bool had_rx = false;
	lck_mtx_lock(&dada_qrtr_lck);
	for (unsigned i = 0; i < 4u; i++) {{
		if (dada_qrtr_ports[i].used && dada_qrtr_ports[i].rx != NULL) {{
			had_rx = true;
			break;
		}}
	}}
	for (unsigned i = 0; i < 4u; i++) {{
		if (!dada_qrtr_ports[i].used) {{
			bzero(&dada_qrtr_ports[i], sizeof(dada_qrtr_ports[i]));
			dada_qrtr_ports[i].used = true;
			dada_qrtr_ports[i].port_num = 0x4100u + i;
			dada_qrtr_ports[i].rx = rx;
			dada_qrtr_ports[i].srv = srv;
			dada_qrtr_ports[i].ctx = ctx;
			out = &dada_qrtr_ports[i];
			break;
		}}
	}}
	if (out != NULL && rx != NULL && !had_rx) {{
		/* Lock-free atomic store; kept under dada_qrtr_lck so open/close transitions cannot reorder. */
		redwood_adsp_qrtr_set_rx(0u, dada_qrtr_dispatch_rx);
	}}
	lck_mtx_unlock(&dada_qrtr_lck);
	return out;
}}

static int
dada_qrtr_send(struct annibale_qrtr_port *p, uint32_t node, uint32_t to_port, const void *data, size_t len)
{{
	uint32_t port_num = 0;
	bool used = false;
	if (p == NULL) return EINVAL;
	lck_mtx_lock(&dada_qrtr_lck);
	used = p->used;
	port_num = p->port_num;
	lck_mtx_unlock(&dada_qrtr_lck);
	if (!used) return EINVAL;
	return redwood_adsp_qrtr_send(port_num, node, to_port, data, (uint32_t)len);
}}

void annibale_qrtr_fresh(void);

static int
dada_qrtr_lookup(struct annibale_qrtr_port *p, uint32_t service, uint32_t version, uint32_t instance)
{{
	(void)version; (void)instance;
	if (p == NULL) return EINVAL;
	lck_mtx_lock(&dada_qrtr_lck);
	if (!p->used) {{
		lck_mtx_unlock(&dada_qrtr_lck);
		return EINVAL;
	}}
	p->lookup_svc = service;
	p->lookup_asked = true;
	p->notified_up = false;
	lck_mtx_unlock(&dada_qrtr_lck);
	if (service == 400u) {{
		annibale_qrtr_fresh();
	}}
	return 0;
}}

static void
dada_qrtr_close(struct annibale_qrtr_port *p)
{{
	uint32_t closed_port = 0;
	bool was_used = false;
	bool has_rx = false;
	if (p == NULL) return;
	lck_mtx_lock(&dada_qrtr_lck);
	was_used = p->used;
	closed_port = p->port_num;
	bzero(p, sizeof(*p));
	for (unsigned i = 0; i < 4u; i++) {{
		if (dada_qrtr_ports[i].used && dada_qrtr_ports[i].rx != NULL) {{
			has_rx = true;
			break;
		}}
	}}
	if (!has_rx) {{
		redwood_adsp_qrtr_set_rx(0u, NULL);
	}}
	lck_mtx_unlock(&dada_qrtr_lck);
	if (was_used && closed_port != 0u) {{
		(void)redwood_adsp_qrtr_del_client(closed_port);
	}}
}}

const struct annibale_qrtr_ops annibale_qrtr = {{
	.open = dada_qrtr_open,
	.send = dada_qrtr_send,
	.lookup = dada_qrtr_lookup,
	.close = dada_qrtr_close,
}};

void
dada_qrtr_service_event(bool arrived, uint32_t node, uint32_t port)
{{
	annibale_qrtr_server_t cbs[4] = {{ NULL }};
	void *ctxs[4] = {{ NULL }};
	uint32_t svcs[4] = {{ 0 }};
	uint32_t snap_node = 0, snap_port = 0;

	lck_mtx_lock(&dada_qrtr_lck);
	dada_sns_up = arrived;
	if (arrived) {{
		dada_sns_node = node;
		dada_sns_port = port;
	}}
	snap_node = arrived ? node : dada_sns_node;
	snap_port = arrived ? port : dada_sns_port;
	for (unsigned i = 0; i < 4u; i++) {{
		struct annibale_qrtr_port *p = &dada_qrtr_ports[i];
		if (!p->used || !p->lookup_asked || p->srv == NULL || p->lookup_svc != 400u) continue;
		if (arrived && (!p->notified_up || p->last_node != node || p->last_port != port)) {{
			p->notified_up = true;
			p->last_node = node;
			p->last_port = port;
			cbs[i] = p->srv; ctxs[i] = p->ctx; svcs[i] = p->lookup_svc;
		}} else if (!arrived && p->notified_up) {{
			p->notified_up = false;
			cbs[i] = p->srv; ctxs[i] = p->ctx; svcs[i] = p->lookup_svc;
		}}
	}}
	lck_mtx_unlock(&dada_qrtr_lck);
	for (unsigned i = 0; i < 4u; i++) {{
		if (cbs[i] != NULL) {{
			cbs[i](ctxs[i], arrived, svcs[i], 1u, 0u, snap_node, snap_port);
		}}
	}}
}}

void
annibale_qrtr_fresh(void)
{{
	uint32_t node = 0, port = 0;
	if (redwood_adsp_qrtr_find(400u, &node, &port)) {{
		dada_qrtr_service_event(true, node, port);
	}} else {{
		lck_mtx_lock(&dada_qrtr_lck);
		bool was_up = dada_sns_up;
		lck_mtx_unlock(&dada_qrtr_lck);
		if (was_up) {{
			dada_qrtr_service_event(false, 0u, 0u);
		}}
	}}
}}

/* ---- Self-contained TrustZone SCM_MP_ASSIGN + SM8750 waitq/interrupt/EBUSY handling ---- */
#define DADA_SCM_SIP               (2ULL << 24)
#define DADA_SCM_64                (1ULL << 30)
#define DADA_SCM_FAST              (1ULL << 31)
#define DADA_SCM_CALL(svc, cmd)    (((uint64_t)(svc) << 8) | (uint64_t)(cmd))
#define DADA_SCM_MP_ASSIGN         (DADA_SCM_CALL(0xc, 0x16) | DADA_SCM_SIP | DADA_SCM_64) /* 0x42000c16 yielding call */
#define DADA_SCM_MP_ASSIGN_ARGINFO 0x1117ULL
#define DADA_SCM_WAITQ_SLEEP       2LL
#define DADA_SCM_WAITQ_WAKE        3LL
#define DADA_SCM_WAITQ_ACK         (DADA_SCM_CALL(0x24, 1) | DADA_SCM_SIP | DADA_SCM_64)
#define DADA_SCM_WAITQ_RESUME      (DADA_SCM_CALL(0x24, 2) | DADA_SCM_SIP | DADA_SCM_64)
#define DADA_SCM_WAITQ_GET         (DADA_SCM_CALL(0x24, 3) | DADA_SCM_SIP | DADA_SCM_64 | DADA_SCM_FAST)
#define DADA_SCM_WAITQ_MS          5000u
#define DADA_QCOM_VMID_HLOS        3u

struct dada_tz_mem {{ uint64_t addr, size; }};
struct dada_tz_perm {{ uint32_t vmid, perm; uint64_t ctx; uint32_t ctx_size, pad; }};

static vm_offset_t dada_tz_hdr_va;
static uint64_t dada_tz_hdr_pa;
static uint64_t dada_scm_woken[8];

static void
dada_scm_waitq_woken(uint32_t queue)
{{
	for (unsigned i = 0; i < 8u; i++) {{
		uint64_t expected = 0ULL;
		if (__atomic_compare_exchange_n(&dada_scm_woken[i], &expected, (uint64_t)queue + 1ULL,
		    false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {{
			return;
		}}
	}}
}}

static bool
dada_scm_waitq_ask(void)
{{
	uint64_t more;
	do {{
		register uint64_t rx0 __asm__("x0") = DADA_SCM_WAITQ_GET;
		register uint64_t rx1 __asm__("x1") = 0;
		register uint64_t rx2 __asm__("x2") = 0;
		register uint64_t rx3 __asm__("x3") = 0;
		__asm__ volatile("smc #0" : "+r"(rx0), "+r"(rx1), "+r"(rx2), "+r"(rx3) ::
		    "x4","x5","x6","x7","x8","x9","x10","x11","x12","x13","x14","x15","x16","x17","memory");
		if (rx0 != 0) {{
			return false;
		}}
		more = rx3;
		if (rx2 == 0) {{
			break;
		}}
		dada_scm_waitq_woken((uint32_t)rx1);
	}} while (more != 0);
	return true;
}}

static bool
dada_scm_waitq_wait(uint32_t queue)
{{
	for (unsigned ms = 0; ms < DADA_SCM_WAITQ_MS && dada_scm_waitq_ask(); ms++) {{
		for (unsigned i = 0; i < 8u; i++) {{
			uint64_t expected = (uint64_t)queue + 1ULL;
			if (__atomic_compare_exchange_n(&dada_scm_woken[i], &expected, 0ULL,
			    false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {{
				return true;
			}}
		}}
		delay_for_interval(1, NSEC_PER_MSEC);
	}}
	return false;
}}

static bool
dada_scm_waitq_step(int64_t sr0, uint64_t queue, uint64_t *fn_out)
{{
	if (sr0 == DADA_SCM_WAITQ_WAKE) {{
		dada_scm_waitq_woken((uint32_t)queue);
		*fn_out = DADA_SCM_WAITQ_ACK;
		return true;
	}}
	if (sr0 == DADA_SCM_WAITQ_SLEEP && dada_scm_waitq_wait((uint32_t)queue)) {{
		*fn_out = DADA_SCM_WAITQ_RESUME;
		return true;
	}}
	return false;
}}

/* Shared Xiaomi 15 [80..96 MiB) lowdma layout helper (used by both TZ hyp_assign and FastRPC mem pick). */
static bool
dada_fastrpc_lowdma_layout(uint64_t low, uint64_t mb, uint64_t *heap_out, uint64_t *buf_out)
{{
	if (low == 0 || mb < 120 || mb > 1024 || low > 0x100000000ULL - (96ULL << 20)) {{
		return false;
	}}
	uint64_t win_lo = low + (80ULL << 20);
	uint64_t win_hi = low + (96ULL << 20);
	uint64_t heap_pa = (win_lo + 0x3fffffULL) & ~0x3fffffULL;
	uint64_t buf_pa = (heap_pa + 0x00c00000ULL + 0x44000ULL <= win_hi)
	    ? (heap_pa + 0x00c00000ULL)
	    : ((heap_pa - 0x44000ULL) & ~0x3fffULL);
	if (heap_pa < win_lo || heap_pa + 0x00c00000ULL > win_hi ||
	    buf_pa < win_lo || buf_pa + 0x44000ULL > win_hi) {{
		return false;
	}}
	if (heap_out != NULL) *heap_out = heap_pa;
	if (buf_out != NULL) *buf_out = buf_pa;
	return true;
}}

int64_t
annibale_tz_assign_mem_perms(uint64_t region_pa, uint64_t region_sz,
    const uint32_t *dst_vmids, const uint32_t *dst_perms, uint32_t dst_cnt, uint64_t *res1_out)
{{
	if (res1_out != NULL) *res1_out = 0;
	if (region_sz == 0 || dst_vmids == NULL || dst_perms == NULL || dst_cnt == 0u || dst_cnt > 4u) return -1;
	lck_mtx_lock(&dada_tz_lck);
	if (dada_tz_hdr_va == 0) {{
		uint64_t low = 0, mb = 0, buf_pa = 0;
		if (!PE_parse_boot_argn("lowdma", &low, sizeof(low)) ||
		    !PE_parse_boot_argn("lowdma_mb", &mb, sizeof(mb)) ||
		    !dada_fastrpc_lowdma_layout(low, mb, NULL, &buf_pa)) {{
			lck_mtx_unlock(&dada_tz_lck);
			return -1;
		}}
		dada_tz_hdr_pa = buf_pa + 0x40000ULL;
		/* Normal Cacheable mapping (matching adsp_fastrpc_map_slot) so bzero()/DC ZVA never faults as Device-GRE;
		 * lines below clean via dc civac + dsb before smc #0. */
		dada_tz_hdr_va = ml_io_map_unmappable((vm_offset_t)dada_tz_hdr_pa, PAGE_SIZE, VM_WIMG_DEFAULT);
		if (dada_tz_hdr_va == 0) {{
			lck_mtx_unlock(&dada_tz_lck);
			return -1;
		}}
	}}
	vm_offset_t va = dada_tz_hdr_va;
	uint64_t pa = dada_tz_hdr_pa;
	uint32_t src_vmid = DADA_QCOM_VMID_HLOS;
	struct dada_tz_mem mem = {{ .addr = region_pa, .size = region_sz }};
	struct dada_tz_perm dst[4] = {{ 0 }};
	uint64_t dst_sz = (uint64_t)dst_cnt * sizeof(struct dada_tz_perm);
	for (uint32_t i = 0; i < dst_cnt; i++) {{
		dst[i].vmid = dst_vmids[i];
		dst[i].perm = dst_perms[i];
	}}
	uint64_t ext[7] = {{ 4ULL, pa + 0x080ULL, dst_sz, 0ULL, 0ULL, 0ULL, 0ULL }};
	bzero((void *)va, 0x200u);
	memcpy((void *)(va + 0x000u), &src_vmid, sizeof(src_vmid));
	memcpy((void *)(va + 0x040u), &mem, sizeof(mem));
	memcpy((void *)(va + 0x080u), dst, (size_t)dst_sz);
	memcpy((void *)(va + 0x100u), ext, sizeof(ext));
	for (uint32_t off = 0; off < 0x200u; off += 64u) {{
		uintptr_t line = (uintptr_t)va + off;
		__asm__ volatile("dc civac, %0" :: "r"(line) : "memory");
	}}
	__builtin_arm_dsb(0xf);

	/* Match K90 annibale_tz_smc(): resume interrupted calls with x0=1/x6=rx6, sign-extend 32-bit
	 * SM8750 TZ status codes, service TZ wait queues (SLEEP=2 / WAKE=3), and retry EBUSY (-12). */
	uint64_t x0 = DADA_SCM_MP_ASSIGN;
	uint64_t x1 = DADA_SCM_MP_ASSIGN_ARGINFO;
	uint64_t x2 = pa + 0x040ULL;
	uint64_t x3 = 16ULL;
	uint64_t x4 = pa + 0x000ULL;
	uint64_t x5 = pa + 0x100ULL;
	uint64_t x6 = 0ULL;
	unsigned ebusy_tries = 0u;
	int64_t rc = -1;
	for (unsigned tries = 0; tries < 2000u; tries++) {{
		register uint64_t rx0 __asm__("x0") = x0;
		register uint64_t rx1 __asm__("x1") = x1;
		register uint64_t rx2 __asm__("x2") = x2;
		register uint64_t rx3 __asm__("x3") = x3;
		register uint64_t rx4 __asm__("x4") = x4;
		register uint64_t rx5 __asm__("x5") = x5;
		register uint64_t rx6 __asm__("x6") = x6;
		register uint64_t rx7 __asm__("x7") = 0;
		__asm__ volatile("smc #0"
		    : "+r"(rx0), "+r"(rx1), "+r"(rx2), "+r"(rx3), "+r"(rx4), "+r"(rx5), "+r"(rx6), "+r"(rx7)
		    :: "x8","x9","x10","x11","x12","x13","x14","x15","x16","x17","memory");
		if (rx0 == 1ULL) {{
			x0 = 1ULL;
			x6 = rx6;
			delay_for_interval(1, NSEC_PER_MSEC);
			continue;
		}}
		int64_t sr0 = (rx0 >> 32) == 0ULL ? (int64_t)(int32_t)rx0 : (int64_t)rx0;
		if (dada_scm_waitq_step(sr0, rx1, &x0)) {{
			x1 = 1ULL;
			x2 = rx2;
			x3 = x4 = x5 = x6 = 0ULL;
			continue;
		}}
		bool retry_legacy = (sr0 == 2 || sr0 == 6 || sr0 == -6 || sr0 == -13);
		bool retry_busy = (sr0 == -12 && ebusy_tries < 120u);
		bool retry_waitq = (sr0 == -3145800);
		if (retry_legacy || retry_busy || retry_waitq) {{
			if (retry_busy) ebusy_tries++;
			x0 = DADA_SCM_MP_ASSIGN;
			x1 = DADA_SCM_MP_ASSIGN_ARGINFO;
			x2 = pa + 0x040ULL;
			x3 = 16ULL;
			x4 = pa + 0x000ULL;
			x5 = pa + 0x100ULL;
			x6 = 0ULL;
			delay_for_interval(retry_busy ? 30 : 1, NSEC_PER_MSEC);
			continue;
		}}
		if (res1_out != NULL) *res1_out = rx1;
		rc = sr0;
		break;
	}}
	lck_mtx_unlock(&dada_tz_lck);
	return rc;
}}

static bool dada_fastrpc_quiesced;
static uint32_t dada_fastrpc_rx_drops;

{frpc_head}

{sess_reset_fn}

static bool
adsp_fastrpc_tx_send(const void *data, uint32_t length)
{{
	if (__atomic_load_n(&dada_fastrpc_quiesced, __ATOMIC_ACQUIRE) || data == NULL || length == 0) return false;
	return redwood_adsp_fastrpc_send(data, length) == 0;
}}

static void
dada_fastrpc_rx_cb(const uint8_t *data, uint32_t length)
{{
	if (__atomic_load_n(&dada_fastrpc_quiesced, __ATOMIC_ACQUIRE) ||
	    data == NULL || length == 0 || length > ADSP_FASTRPC_REASM_MAX) {{
		return;
	}}
	bool dropped = false;
	lck_mtx_lock(&dada_fastrpc_rx_lock);
	struct adsp_fastrpc_rx_slot *slot = &adsp_fastrpc_rx_ring[adsp_fastrpc_rx_tail];
	if (!__atomic_load_n(&slot->used, __ATOMIC_ACQUIRE)) {{
		memcpy(slot->buf, data, length);
		slot->len = length;
		__atomic_store_n(&slot->used, true, __ATOMIC_RELEASE);
		adsp_fastrpc_rx_tail = (adsp_fastrpc_rx_tail + 1u) % ADSP_FASTRPC_RX_RING_SZ;
	}} else {{
		dropped = true;
	}}
	lck_mtx_unlock(&dada_fastrpc_rx_lock);
	if (dropped) {{
		uint32_t drops = __atomic_fetch_add(&dada_fastrpc_rx_drops, 1u, __ATOMIC_RELAXED) + 1u;
		if (drops <= 4u) {{
			say("dada-fastrpc: rx ring full, dropped len=%u (drops=%u)\\n", length, drops);
		}}
	}}
	adsp_fastrpc_kick();
}}

{send_to_rx}

{tail}

void
dada_adsp_fastrpc_start(void)
{{
	if (__atomic_load_n(&dada_fastrpc_quiesced, __ATOMIC_ACQUIRE)) return;
	redwood_adsp_fastrpc_set_rx(dada_fastrpc_rx_cb);
	adsp_fastrpc_svc_lock();
	adsp_fastrpc_thread_start();
	adsp_fastrpc_svc_unlock();
	adsp_fastrpc_kick();
}}

void
dada_adsp_fastrpc_reset_on_ssr(void)
{{
	if (__atomic_load_n(&dada_fastrpc_quiesced, __ATOMIC_ACQUIRE)) return;
	adsp_fastrpc_svc_lock();
	adsp_fastrpc_sns_wait_logged = false;
	adsp_fastrpc_sess_reset(&adsp_fastrpc_root);
	adsp_fastrpc_sess_reset(&adsp_fastrpc_sns);
	lck_mtx_lock(&dada_fastrpc_rx_lock);
	bzero(&adsp_fastrpc_rx, sizeof(adsp_fastrpc_rx));
	bzero(adsp_fastrpc_rx_ring, sizeof(adsp_fastrpc_rx_ring));
	adsp_fastrpc_rx_head = 0;
	adsp_fastrpc_rx_tail = 0;
	lck_mtx_unlock(&dada_fastrpc_rx_lock);
	adsp_fastrpc_close_all_fds();
	adsp_fastrpc_smmu_clear_sw_only();
	adsp_fastrpc_svc_unlock();
	adsp_fastrpc_kick();
}}

void
dada_adsp_fastrpc_quiesce(void)
{{
	/* Called from loader_return() after psci_smp_stop_others() & redwood_ufs_close():
	 * MUST stay strictly lock-free, VFS-free, and MMIO-free (fix40). */
	__atomic_store_n(&dada_fastrpc_quiesced, true, __ATOMIC_RELEASE);
	redwood_adsp_fastrpc_set_rx(NULL);
	adsp_fastrpc_smmu_clear_sw_only();
}}
'''
    (dev_dir / 'dada_adsp_fastrpc.c').write_text(dada_fastrpc_c, encoding='utf-8', newline='\n')
    (dev_dir / 'redwood_sensors.c').write_text(
        '#include "v103_sensors_inc/annibale_sensors_v103.c"\n',
        encoding='utf-8',
        newline='\n',
    )

    # 7. Stage AnnibaleSPU.cpp with Xiaomi 15 /redwood/lib/{AppleSPULib,IOHIDLib}.plugin paths
    spu_cpp = (K90_XNU / 'iokit/Kernel/AnnibaleSPU.cpp').read_text(encoding='utf-8')
    spu_cpp = r1(
        spu_cpp,
        '\tOSString *path = OSString::withCString("/annibale/lib/AppleSPULib.plugin");\n'
        '\tOSString *hidpath = OSString::withCString(\n'
        '\t    "/System/Library/Extensions/IOHIDFamily.kext/PlugIns/IOHIDLib.plugin");',
        '\t/* V103 Xiaomi 15: ramdisk mounts at /redwood, carrying AppleSPULib.plugin & IOHIDLib.plugin shims. */\n'
        '\tOSString *path = OSString::withCString("/redwood/lib/AppleSPULib.plugin");\n'
        '\tOSString *hidpath = OSString::withCString("/redwood/lib/IOHIDLib.plugin");',
        'AnnibaleSPU:redwood_plugin_paths',
    )
    spu_cpp = r1(
        spu_cpp,
        '\t\tif (arguments->structureOutput != nullptr) {\n'
        '\t\t\tmemset(arguments->structureOutput, 0, structure_output_size);\n'
        '\t\t\targuments->structureOutputSize = structure_output_size;\n'
        '\t\t}',
        '\t\tif (arguments->structureOutput != nullptr) {\n'
        '\t\t\tuint32_t out_sz = structure_output_size > UINT32_MAX ? UINT32_MAX : (uint32_t)structure_output_size;\n'
        '\t\t\tmemset(arguments->structureOutput, 0, out_sz);\n'
        '\t\t\targuments->structureOutputSize = out_sz;\n'
        '\t\t}',
        'AnnibaleSPU:clamp_structure_output_size',
    )
    (iokit_dir / 'AnnibaleSPU.cpp').write_text(spu_cpp, encoding='utf-8', newline='\n')


def patch_ioregistry_entry_h(s: str) -> str:
    """Add non-virtual IORegistryEntry::setRegistryEntryID(uint64_t) (zero vtable / struct ABI change)."""
    if 'setRegistryEntryID' in s:
        return s
    return r1(
        s,
        '\tuint64_t getRegistryEntryID( void );\n',
        '\tuint64_t getRegistryEntryID( void );\n\tvoid setRegistryEntryID( uint64_t id );\n',
        'IORegistryEntry.h:setRegistryEntryID',
    )


def patch_ioregistry_entry_cpp(s: str) -> str:
    """Implement non-virtual IORegistryEntry::setRegistryEntryID(uint64_t)."""
    if 'IORegistryEntry::setRegistryEntryID' in s:
        return s
    return r1(
        s,
        'uint64_t\nIORegistryEntry::getRegistryEntryID( void )\n{\n'
        '\tif (reserved) {\n\t\treturn reserved->fRegistryEntryID;\n'
        '\t} else {\n\t\treturn 0;\n\t}\n}\n',
        'uint64_t\nIORegistryEntry::getRegistryEntryID( void )\n{\n'
        '\tif (reserved) {\n\t\treturn reserved->fRegistryEntryID;\n'
        '\t} else {\n\t\treturn 0;\n\t}\n}\n\n'
        'void\nIORegistryEntry::setRegistryEntryID( uint64_t id )\n{\n'
        '\tif (reserved && id != 0) {\n\t\treserved->fRegistryEntryID = id;\n\t}\n}\n',
        'IORegistryEntry.cpp:setRegistryEntryID',
    )
