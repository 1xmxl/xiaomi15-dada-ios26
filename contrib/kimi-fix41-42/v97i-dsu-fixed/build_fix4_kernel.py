"""Build en3f-fix4 kernel + xnup combining ALL verified overnight kernel fixes + scanout/slot-2 diagnostics:

1. PSCI software shutdown & reboot (psci_smp.c + machine_routines.c): halt_all_cpus -> SYSTEM_OFF/RESET.
2. ZC scanout fix & diagnostics (hakios_dada_dpu.c + MiniIOMobileFramebuffer.cpp + MiniIOSurface.cpp):
   - Default dadascan_zc=1, ZCDBG #1..8, ZC slot busy/ineligible logs.
   - Logs exact scanout() failure site (drainScanRetire / copy_mismatch / present_slot / await_scanout_flush).
3. Power & Thermal (10-power-thermal):
   - hakios_dada_gpu.c: dadascan_zc=1 + dadagpu_slumber_nopreempt=1 (IFPC GX slumber without preemption).
   - hakios_dada_cpu.c: GPU cap 660 MHz, eff=2, touch_boost_ms=400 + 10s dcpu: cl5_diag:.
4. Fast Charging (01-fast-charging):
   - Patched dada_mca_charge.h + redwood_adsp.c (MCA_PDOS D121, D116 pdo_ma/sag_ma, can_resume reasons,
     5V PD step up to 3000 mA clamped by pdo_ma, latched <4.6V sag backoff, 40/45/48C derating, RO dada_pd_probe=1).
5. Haptics (02-haptics):
   - Patched redwood_haptic.c + inlined annibale_haptic_stream.inc + MiniIONetworkStack.cpp
     (truthful VREG_OK logging, race fixes, dadahaptic_diag=1/2 HW vs SW boost probe).
6. Camera (03-camera):
   - Patched hakios_dada_camera.c (read-only dadacam_probe=1, 8 bug fixes, torch=3 untouched)
     + loader_return.c (hakios_dada_camera_quiesce() + FIX3 RETURN TAIL mirror).
7. GPS (07-gps):
   - Patched redwood_gps.c + hakios_nx789j_modem.c (QRTR_DEL_SERVER/BYE/reconnect hooks, lun5_touched=0).
8. Sensors & Auto-Rotation (11-sensors-rotation):
   - Compiles & links redwood_sensors.c (4 weak hooks, pure-integer hysteresis FSM, 0 FP/NEON)
     + wires hooks in redwood_adsp.c with 64-entry NEW_SERVER logging routed through tell() -> oem log!
"""
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import time

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
PATCHES = WORKSPACE / 'patches-overnight'
CACHE = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1'
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
BASE_XNUP = OUT / 'kernel-stage-cell-en3f-ap-d15-m5.xnup'
KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix4.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix4.xnup'

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PATCHES / '01-fast-charging'))
sys.path.insert(0, str(PATCHES / '02-haptics'))
sys.path.insert(0, str(PATCHES / '03-camera'))
sys.path.insert(0, str(PATCHES / '07-gps'))
sys.path.insert(0, str(PATCHES / '10-power-thermal'))
sys.path.insert(0, str(PATCHES / '11-sensors-rotation'))

import build_fix2_kernel as f2  # noqa: E402
import build_fix3_kernel as f3  # noqa: E402
import build_radio_diag_kernel as rd  # noqa: E402
import rebuild_display_kernel as base  # noqa: E402
from build_from_pair import MAX_STAGE_SIZE, pack_payload, unpack_payload  # noqa: E402

import patch_camera as p_cam  # noqa: E402
import patch_fast_charging as p_chg  # noqa: E402
import patch_gps as p_gps  # noqa: E402
import patch_haptics as p_hap  # noqa: E402
import patch_power_thermal as p_pwr  # noqa: E402
import patch_sensors as p_sns  # noqa: E402

r1 = base.replace_once

EXTRA_SOURCES_FIX4 = [
    (Path('osfmk/arm64/psci_smp.c'), '727c9f2bb2908644ab4309bee19ef4b056e278bdf89c0240ef66457d3a09c7a1'),
    (Path('osfmk/arm64/machine_routines.c'), '4196f3d0f62551dfa81d2f79369952165504a80693075920f999e7456c29c873'),
    (Path('osfmk/arm64/loader_return.c'), '663b7f13ee0863170a3327c0f1a2fe9fff58d476eb0e356ae2bd2034c5eb99ab'),
    (Path('bsd/kern/kern_xxx.c'), '936e131be7482318cfc0630b2acd219e00e5fd9f060356285ff9543a4636f5c8'),
    (Path('bsd/kern/kern_shutdown.c'), 'af83436bda709e983f720e780c9fb5ad0dbd3ad15a1613d552f4a1c154ac5824'),
    (Path('bsd/dev/hakios_dada_gpu.c'), 'bef6c2afe1fa70057b88a85f798d60b3414855db3435546a2623a40dff538f1f'),
    (Path('bsd/dev/hakios_dada_cpu.c'), 'ae078a6cbc26bd2feb9d63edcc1f2135679fccc0019f3337274be107c2c0f907'),
    (Path('bsd/dev/redwood_haptic.c'), 'ec84fc77485cc1a6902d574ab1489d8cd290aa49f8f7ff411185b618c6217592'),
    (Path('iokit/Kernel/MiniIONetworkStack.cpp'), 'ded80c212a83451e68798d5892a419cb2ffb68dcbcf7f22959b3d8321decbe3a'),
    (Path('bsd/dev/redwood_gps.c'), 'ee26c459673d7b8f51a16dedd621218ee34de3d8cb5745e7f1b2102ecd5ba73c'),
]


def patch_dpu_fix4(s):
    s = f2.patch_dpu(s)
    s = r1(
        s,
        '\tif (!await_scanout_flush(20000)) return false;',
        '''\tif (!await_scanout_flush(20000)) {
\t\tstatic uint32_t zc_to;
\t\tif (zc_to++ < 8) say("ZC present_slot timeout (slot=%d flush=%#x ctl_flush=%#x)\\n", slot, sc.flush, dpu(CTL(sc.ctl) + CTL_FLUSH));
\t\treturn false;
\t}''',
    )
    return s


def patch_gpu_fix4(s):
    s = f2.patch_gpu(s)
    s = p_pwr.patch_gpu_slumber(s)
    # fix4b: default dadagpu_slumber_nopreempt=0 — enabling it caused black screen after IFPC wake #1!
    s = r1(s, 'static TUNABLE(uint32_t, gpu_slumber_nopreempt, "dadagpu_slumber_nopreempt", 1);',
              'static TUNABLE(uint32_t, gpu_slumber_nopreempt, "dadagpu_slumber_nopreempt", 0);')
    return s


def patch_cpu_fix4(s):
    s = f2.patch_cpu(s)
    s = p_pwr.patch_cpu_cl5_diag(s)
    return s


def patch_loader_return_fix4(s):
    s = p_cam.loader_return_source(s)
    s = f3.patch_loader_return(s)
    return s


def patch_fb_fix4(s):
    s = f3.patch_framebuffer_fix3(s)
    # CRITICAL FIX: rebuild_display_kernel.py:123 added `&& !fDadaStatusBarLayout`, which disabled
    # scanout() (and zero-copy!) on 100% of frames on Xiaomi 15 (1206x2622 on 1200x2670 panel).
    # hakios_dada_scanout_present_slot() already centers 1206x2622 unscaled (cx=3, dy=24, rows=2622)!
    s = r1(
        s,
        '\tif (fScan && singleIdx >= 0 && !fDadaStatusBarLayout) {',
        '\tif (fScan && singleIdx >= 0) {',
    )
    # fix4e: default dadascan_zc_pipe=0 (sync wait_latch) so backboardd never writes into a buffer
    # still being scanned out by the panel (eliminates CRT flicker while keeping 19 us ZC flips).
    s = r1(
        s,
        'static TUNABLE(uint32_t, gScanZcPipe, "dadascan_zc_pipe", 2);',
        'static TUNABLE(uint32_t, gScanZcPipe, "dadascan_zc_pipe", 0);',
    )
    # fix4f: report 460 ppi for native 1200x2670 too (otherwise kFBDotsPerInch*1200/1125 = 488 ppi!).
    s = r1(
        s,
        '\t\tout[0] = fOwner->fDadaStatusBarLayout ? 460 : kFBDotsPerInch * fOwner->fWidth / kFBDefaultWidth;',
        '\t\tout[0] = (fOwner->fDadaStatusBarLayout || (fOwner->fPanelWidth == 1200 && fOwner->fPanelHeight == 2670)) ? 460 : kFBDotsPerInch * fOwner->fWidth / kFBDefaultWidth;',
    )
    # Log exact scanout() entry/reject so we verify zero-copy activates!
    s = r1(
        s,
        '\tif (s->info.bytesPerElement != 4 || s->info.planeCount != 0 || s->info.width != fWidth || s->info.height != fHeight) return false;',
        '''\t{
\t\tstatic uint32_t z2;
\t\tif (z2++ < 8) IOLog("ZCDBG2 scanout sid=%u slot=%d bpe=%u pl=%u %ux%u f=%ux%u\\n",
\t\t    s->sid, s->splashSlot, s->info.bytesPerElement, s->info.planeCount, s->info.width, s->info.height, fWidth, fHeight);
\t}
\tif (s->info.bytesPerElement != 4 || s->info.planeCount != 0 || s->info.width != fWidth || s->info.height != fHeight) return false;''',
    )
    s = r1(
        s,
        '\tif (scanned) {',
        '''\t{
\t\tstatic uint32_t z3;
\t\tif (!scanned && fScan && z3++ < 8) IOLog("ZCDBG3 fallback scanned=%d singleIdx=%d ids=%u,%u,%u,%u\\n", scanned ? 1 : 0, singleIdx, ids[0], ids[1], ids[2], ids[3]);
\t}
\tif (scanned) {''',
    )
    # Log exact scanout() fail reason for zero-copy slots so we see why sid=1 never hit fScanShown!
    s = r1(
        s,
        '\t\tif (!drainScanRetire()) return -1;',
        '''\t\tif (!drainScanRetire()) {
\t\t\tstatic uint32_t zf1; if (zf1++ < 8) IOLog("ZCFAIL drainScanRetire sid=%u slot=%d\\n", s->sid, s->splashSlot);
\t\t\treturn -1;
\t\t}''',
    )
    s = r1(
        s,
        '\t\t\tif (held != s) {\n\t\t\t\tif (held != NULL) MiniIOSurfaceDrop(held);\n\t\t\t\treturn -1;\n\t\t\t}',
        '''\t\t\tif (held != s) {
\t\t\t\tstatic uint32_t zf2; if (zf2++ < 8) IOLog("ZCFAIL copy_mismatch sid=%u slot=%d held=%p s=%p\\n", s->sid, s->splashSlot, held, s);
\t\t\t\tif (held != NULL) MiniIOSurfaceDrop(held);
\t\t\t\treturn -1;
\t\t\t}''',
    )
    s = r1(
        s,
        '\t\tif (!hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) {',
        '''\t\tif (!hakios_dada_scanout_present_slot(s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height)) {
\t\t\tstatic uint32_t zf3; if (zf3++ < 8) IOLog("ZCFAIL present_slot sid=%u slot=%d bpr=%u %ux%u\\n", s->sid, s->splashSlot, s->info.bytesPerRow, s->info.width, s->info.height);''',
    )
    return s


def patch_adsp_fix4(s):
    # First: 01-fast-charging (inline patched dada_mca_charge.h right into redwood_adsp.c!)
    s = p_chg.apply_fast_charging_adsp(s)
    orig_hdr = (HERE / 'dada_mca_charge.h').read_text(encoding='utf-8')
    patched_hdr = p_chg.apply_fast_charging_header(orig_hdr)
    s = r1(s, '#include "dada_mca_charge.h"', patched_hdr)
    # Second: 11-sensors-rotation (64-entry NEW_SERVER + 4 weak hooks)
    s = p_sns.apply_adsp_patch(s)
    # Route NEW_SERVER printf -> tell() so it appears in oem log!
    s = s.replace('printf("adsp: qrtr: NEW_SERVER ', 'tell("adsp: qrtr: NEW_SERVER ')
    return s


def patch_haptic_fix4(s):
    patched, notes = p_hap.patch_redwood_haptic(s)
    inc_path = CACHE / 'xnu-dada-v97i/bsd/dev/annibale_haptic_stream.inc'
    inc_patched, _ = p_hap.patch_stream_inc(inc_path.read_text(encoding='utf-8'))
    patched = r1(patched, '#include "annibale_haptic_stream.inc"', inc_patched)
    print(f'02-haptics: redwood_haptic.c notes={len(notes)}')
    return patched


def patch_notifier_fix4(s):
    patched, notes = p_hap.patch_notifier(s)
    print(f'02-haptics: MiniIONetworkStack.cpp notes={len(notes)}')
    return patched


def patch_camera_fix4(s):
    # Note: rd.rebuild already applies dada_camera.camera_source() — patch from baseline original instead!
    orig = (CACHE / 'xnu-dada-v97i/bsd/dev/hakios_dada_camera.c').read_text(encoding='utf-8')
    return p_cam.camera_source(orig)


def patch_psci_smp_fix4(s):
    s = f2.patch_psci_smp(s)
    # Route halt_all_cpus() shutdown/reset to the boot CPU via cpu_xcall so we NEVER:
    #  (a) call psci_smp_stop_others() from a secondary core (documented data abort on dada), or
    #  (b) get hijacked by psci_smp_stop_here() into loader_return() instead of PSCI_SYSTEM_OFF/RESET.
    s = r1(
        s,
        '''\tif (os_atomic_load(&psci_smp_boot_wanted, acquire) && !psci_smp_boot_busy) {
\t\tpsci_smp_boot_busy = true;
\t\tloader_return();        /* stops the rest (psci_smp_stop_others()); back only if no loader listens */''',
        '''\tif (os_atomic_load(&psci_smp_boot_wanted, acquire) && !psci_smp_boot_busy) {
\t\tpsci_smp_boot_busy = true;
\t\tif (os_atomic_load(&psci_smp_power_action, acquire) != 0) {
\t\t\tpsci_smp_power_exec();
\t\t}
\t\tloader_return();        /* stops the rest (psci_smp_stop_others()); back only if no loader listens */''',
    )
    s = r1(
        s,
        'static bool     psci_smp_boot_busy;             /* ... and has begun to */',
        'static bool     psci_smp_boot_busy;             /* ... and has begun to */\nstatic volatile int psci_smp_power_action;\nstatic void psci_smp_power_exec(void);',
    )
    s = r1(
        s,
        'int64_t\npsci_smp_system_off(void)\n{\n\textern void loader_log_line(const char *line);',
        '''static void
psci_smp_power_exec(void)
{
\textern void loader_log_line(const char *line);
\tint act = os_atomic_load(&psci_smp_power_action, acquire);
\tchar line[96];
\tsnprintf(line, sizeof(line), "hakios: psci_smp_power_exec: act=%d cpu=%d\\n", act, cpu_number());
\tloader_log_line(line);
\tpsci_smp_stop_others();
\tif (act == 2) {
\t\t(void)psci_smp_system_reset();
\t} else {
\t\t(void)psci_smp_system_off();
\t}
}

static void
psci_smp_power_xcall(void *arg)
{
\t(void)arg;
\tpsci_smp_power_exec();
\tloader_return();
\tfor (;;) {
\t\t__builtin_arm_wfi();
\t}
}

void psci_smp_power_off_or_reset(boolean_t reboot);
void
psci_smp_power_off_or_reset(boolean_t reboot)
{
\tint boot_cpu = psci_smp_boot_cpu();
\tos_atomic_store(&psci_smp_power_action, reboot ? 2 : 1, release);
\t__builtin_arm_dsb(DSB_SY);
\tif (psci_smp_started != 0 && cpu_number() != boot_cpu) {
\t\tif (cpu_xcall(boot_cpu, psci_smp_power_xcall, NULL) == KERN_SUCCESS) {
\t\t\tfor (;;) {
\t\t\t\t__builtin_arm_wfi();
\t\t\t}
\t\t}
\t}
\tpsci_smp_power_exec();
}

int64_t
psci_smp_system_off(void)
{
\textern void loader_log_line(const char *line);''',
    )
    s = r1(
        s,
        'int64_t\npsci_smp_system_off(void)\n{\n\treturn -1;',
        'void\npsci_smp_power_off_or_reset(boolean_t reboot)\n{\n\t(void)reboot;\n}\n\nint64_t\npsci_smp_system_off(void)\n{\n\treturn -1;',
    )
    return s


def patch_machine_routines_fix4(s):
    s = r1(s, 'extern void redwood_adreno_stop(void);',
           '''extern void redwood_adreno_stop(void);
extern void loader_log_line(const char *line);
extern void psci_smp_power_off_or_reset(boolean_t reboot);''')
    s = r1(s, '''\tif (reboot) {
\t\tprintf("MACH Reboot\\n");''',
           '''\t{
\t\tchar hbuf[96];
\t\tsnprintf(hbuf, sizeof(hbuf), "hakios: halt_all_cpus(reboot=%d) cpu=%d entered\\n", (int)reboot, cpu_number());
\t\tloader_log_line(hbuf);
\t}
\tif (reboot) {
\t\tprintf("MACH Reboot\\n");''')
    s = r1(s, '''\t/* No platform driver powers the machine off: hand control (and the log) back to the loader. */
\tredwood_adreno_stop();
\tloader_return();''',
           '''\tredwood_adreno_stop();
\tpsci_smp_power_off_or_reset(reboot);
\t/* Fall back to loader only if PSCI call is unsupported or returned. */
\tloader_return();''')
    return s


def patch_kern_xxx_fix4(s):
    return r1(
        s,
        '\tif (!error) {\n\t\tOSBitOrAtomic(P_REBOOT, &p->p_flag);  /* No more signals for this proc */\n\t\terror = reboot_kernel(uap->opt, message);\n\t}',
        '''\t{
\t\textern void loader_log_line(const char *line);
\t\tchar rbuf[96];
\t\tsnprintf(rbuf, sizeof(rbuf), "hakios: sys_reboot opt=%#x pid=%d mac_err=%d\\n", uap->opt, proc_pid(p), error);
\t\tloader_log_line(rbuf);
\t}
\tif (!error) {
\t\tOSBitOrAtomic(P_REBOOT, &p->p_flag);  /* No more signals for this proc */
\t\terror = reboot_kernel(uap->opt, message);
\t}''',
    )


def patch_kern_shutdown_fix4(s):
    s = r1(
        s,
        '\tif ((howto & (RB_PANIC | RB_QUICK)) == (RB_PANIC | RB_QUICK)) {',
        '''\textern void loader_log_line(const char *line);
\t{
\t\tchar sbuf[96];
\t\tsnprintf(sbuf, sizeof(sbuf), "hakios: reboot_kernel howto=%#x inshutdown=%d\\n", howto, system_inshutdown);
\t\tloader_log_line(sbuf);
\t}
\tif ((howto & (RB_PANIC | RB_QUICK)) == (RB_PANIC | RB_QUICK)) {''',
    )
    s = r1(
        s,
        '\tIOSystemShutdownNotification(howto, kIOSystemShutdownNotificationStageProcessExit);',
        '''\tloader_log_line("hakios: reboot_kernel -> IOSystemShutdownNotification(ProcessExit)\\n");
\tIOSystemShutdownNotification(howto, kIOSystemShutdownNotificationStageProcessExit);
\tloader_log_line("hakios: reboot_kernel <- IOSystemShutdownNotification(ProcessExit)\\n");''',
    )
    s = r1(
        s,
        '\thost_reboot(host_priv_self(), hostboot_option);',
        '''\tloader_log_line("hakios: reboot_kernel -> host_reboot\\n");
\thost_reboot(host_priv_self(), hostboot_option);''',
    )
    return s


PATCHERS = {
    Path('osfmk/arm64/psci_smp.c'): patch_psci_smp_fix4,
    Path('osfmk/arm64/machine_routines.c'): patch_machine_routines_fix4,
    Path('bsd/kern/kern_xxx.c'): patch_kern_xxx_fix4,
    Path('bsd/kern/kern_shutdown.c'): patch_kern_shutdown_fix4,
    Path('osfmk/arm64/loader_return.c'): patch_loader_return_fix4,
    Path('bsd/dev/hakios_dada_dpu.c'): patch_dpu_fix4,
    Path('bsd/dev/hakios_dada_gpu.c'): patch_gpu_fix4,
    Path('bsd/dev/hakios_dada_cpu.c'): patch_cpu_fix4,
    Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp'): patch_fb_fix4,
    Path('iokit/Kernel/MiniIOSurface.cpp'): f2.patch_surface,
    Path('bsd/dev/redwood_adsp.c'): patch_adsp_fix4,
    Path('bsd/dev/redwood_haptic.c'): patch_haptic_fix4,
    Path('iokit/Kernel/MiniIONetworkStack.cpp'): patch_notifier_fix4,
    Path('bsd/dev/hakios_dada_camera.c'): patch_camera_fix4,
    Path('bsd/dev/redwood_gps.c'): p_gps.patch_redwood_gps_c,
    Path('bsd/dev/hakios_nx789j_modem.c'): p_gps.patch_modem_c,
}


def main():
    if KERNEL_OUT.exists():
        KERNEL_OUT.unlink()
    if XNUP_OUT.exists():
        XNUP_OUT.unlink()

    orig_compile = base.compile_replacement

    def wrapped_compile(xnu, objects, work, relative, digest, transform, environment):
        patcher = PATCHERS.get(relative)
        if patcher is not None:
            if relative == Path('bsd/dev/hakios_dada_camera.c'):
                # Use 03-camera directly from baseline rather than stacking onto dada_camera.camera_source()
                return orig_compile(xnu, objects, work, relative, digest, patcher, environment)
            def combined(src):
                return patcher(transform(src))
            return orig_compile(xnu, objects, work, relative, digest, combined, environment)
        return orig_compile(xnu, objects, work, relative, digest, transform, environment)

    base.compile_replacement = wrapped_compile

    orig_subprocess_run = rd.subprocess.run

    def wrapped_subprocess_run(cmd, *args, **kwargs):
        if isinstance(cmd, (list, tuple)) and cmd and cmd[0] == '/usr/bin/clang' and '-c' in cmd:
            if '-fno-ptrauth-function-pointer-type-discrimination' not in cmd:
                cmd = [*cmd, '-fno-ptrauth-function-pointer-type-discrimination']
        if isinstance(cmd, (list, tuple)) and '-filelist' in cmd:
            fl_path = Path(cmd[cmd.index('-filelist') + 1])
            work = fl_path.parent
            xnu = CACHE / 'xnu-dada-v97i'
            objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
            env = kwargs.get('env')
            entries = fl_path.read_text().splitlines()
            for rel, digest in EXTRA_SOURCES_FIX4:
                old, new = orig_compile(xnu, objects, work, rel, digest, PATCHERS[rel], env)
                if entries.count(old) != 1:
                    raise ValueError(f'Unexpected link.filelist entry for {old}')
                entries[entries.index(old)] = new
            # Compile & link new redwood_sensors.c using redwood_adsp.o.json arm64e flags
            sns_dir = PATCHES / '11-sensors-rotation'
            sns_src = sns_dir / 'redwood_sensors.c'
            sns_obj = work / 'redwood_sensors.o'
            adsp_rec = json.loads((objects / 'bsd/DEVELOPMENT/redwood_adsp.o.json').read_text().strip().removesuffix(','))
            sargs = list(adsp_rec['arguments'])
            sargs[sargs.index(adsp_rec['file'])] = str(sns_src)
            sargs[sargs.index('-o') + 1] = str(sns_obj)
            sargs.extend(('-iquote', str(sns_dir), '-iquote', str(xnu / 'bsd/dev'),
                          '-fno-ptrauth-function-pointer-type-discrimination'))
            orig_subprocess_run(sargs, cwd=adsp_rec['directory'], env=env, check=True)
            entries.append(str(sns_obj))
            fl_path.write_text('\n'.join(entries) + '\n')
            print(f'fix4: injected {len(EXTRA_SOURCES_FIX4)} patched objects + redwood_sensors.o into link.filelist')
        return orig_subprocess_run(cmd, *args, **kwargs)

    rd.subprocess.run = wrapped_subprocess_run

    rd.rebuild(
        CACHE, KERNEL_OUT,
        ssr_uim_recovery=True, nas_signal_diag=True, bsp_prov_fix=True,
        lic_service=True, cold_boot_retry=True, audio_e1_ok=True,
        qmi_err_diag=True, surface_oom_fix=True, ipa_pdp_boot_init=True,
        cell_en1=True, hs_fix=True, voice_diag=True, qmi_trace=True,
        ap_ims=True, pass_ims_pref=True, usb_charge=True,
        panel_idle=True, wifi7=True, receiver=True, call_log=True,
    )

    kbytes = KERNEL_OUT.read_bytes()
    for m in (
        b'SYSTEM_RESET feat=', b'psci_smp_system_reset',
        b'psci_smp_power_exec: act=', b'halt_all_cpus(reboot=',
        b'hakios: sys_reboot opt=', b'hakios: reboot_kernel howto=',
        b'ZCDBG #', b'ZCFAIL ', b'ZC present_slot timeout',
        b'dadagpu_slumber_nopreempt', b'cl5_diag:',
        b'D121 MCA_PDOS', b'dada_pd_probe',
        b'dadahaptic_diag', b'haptic-diag[',
        b'dadacam_probe', b'hakios_dada_camera_quiesce',
        b'redwood_sensors_adsp_up', b'adsp: qrtr: NEW_SERVER ',
    ):
        if m not in kbytes:
            raise ValueError(f'fix4 kernel missing marker {m!r}')
    print(f'VERIFIED all fix4 markers in {KERNEL_OUT} ({len(kbytes)} bytes, sha256={sha256(kbytes).hexdigest()})')

    # Pack xnup with trimmed cmdline so all safe read-only probes fit cleanly inside V92 933-byte cap
    entries = unpack_payload(BASE_XNUP.read_bytes())
    flags, raw = entries['cmdline']
    tokens = raw.rstrip(b'\x00 ').decode('ascii').split()
    updates = {
        'dadacpu_profile': '0',
        'exec_deny': 'PerfPowerServices,powerlogHelperd',
        'fbwidth': '1200',
        'fbheight': '2670',
        'epoch': str(int(time())),
    }
    drop_keys = {'dadascan_zc'}
    out_tokens, seen = [], set()
    for tok in tokens:
        key = tok.split('=', 1)[0]
        if key in drop_keys:
            continue
        if key == 'caenv':
            out_tokens.append(tok)
        elif key in updates:
            if key not in seen:
                out_tokens.append(f'{key}={updates[key]}')
                seen.add(key)
        else:
            out_tokens.append(tok)
    for k, v in updates.items():
        if k not in seen:
            out_tokens.append(f'{k}={v}')
    new_cmd = ' '.join(out_tokens).encode('ascii') + b'\x00'
    print(f'fix4 cmdline length: {len(new_cmd)} bytes')
    if len(new_cmd) >= 933:
        raise ValueError(f'cmdline too long: {len(new_cmd)} >= 933')
    entries['kernel'] = (0, kbytes)
    entries['cmdline'] = (flags, new_cmd)
    payload = pack_payload(entries)
    if len(payload) > MAX_STAGE_SIZE:
        raise ValueError(f'Stage too large: {len(payload)}')
    XNUP_OUT.write_bytes(payload)
    print(f'WROTE {XNUP_OUT} ({len(payload)} bytes, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
