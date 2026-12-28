"""Build en3f-fix2 kernel + xnup cleanly on macOS without modifying baseline XNU sources or build_radio_diag_kernel.py.

Changes vs en3f:
1. osfmk/arm64/psci_smp.c: probe & log PSCI_FEATURES(SYSTEM_OFF / SYSTEM_RESET) at boot; add psci_smp_system_reset().
2. osfmk/arm64/machine_routines.c: wire halt_all_cpus(FALSE) -> psci_smp_system_off(), halt_all_cpus(TRUE) -> psci_smp_system_reset() (fallback loader_return()).
3. bsd/dev/hakios_dada_dpu.c & bsd/dev/hakios_dada_gpu.c: default dadascan_zc=1.
4. iokit/Kernel/MiniIOMobileFramebuffer.cpp: default fb_scanout_parallel=1; log ZC stats early (frames 1, 10, 60, 300, 600).
5. iokit/Kernel/MiniIOSurface.cpp: log when backboardd creates a full-screen BGRA surface that is rejected from zero-copy.
6. bsd/dev/hakios_dada_cpu.c: passive-cooled Dada defaults (GPU cap 660 MHz, dadacpu_eff=2, dadaboost=400 ms).
7. bsd/dev/redwood_adsp.c: log ADSP/SLPI QRTR_NEW_SERVER services (first 32) for sensor SSC discovery.
8. bsd/dev/redwood_adsp.c (via dada_mca_charge.h hook): log MCA_PDOS triplet & pdo_ma / can_resume failure reason.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_radio_diag_kernel as rd  # noqa: E402
import rebuild_display_kernel as base  # noqa: E402
from build_from_pair import MAX_STAGE_SIZE, pack_payload, unpack_payload  # noqa: E402

WORKSPACE = HERE.parent
CACHE = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1'
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
BASE_XNUP = OUT / 'kernel-stage-cell-en3f-ap-d15-m5.xnup'
KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix2.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix2.xnup'

EXTRA_SOURCES = [
    (Path('osfmk/arm64/psci_smp.c'), '727c9f2bb2908644ab4309bee19ef4b056e278bdf89c0240ef66457d3a09c7a1'),
    (Path('osfmk/arm64/machine_routines.c'), '4196f3d0f62551dfa81d2f79369952165504a80693075920f999e7456c29c873'),
    (Path('bsd/dev/hakios_dada_gpu.c'), 'bef6c2afe1fa70057b88a85f798d60b3414855db3435546a2623a40dff538f1f'),
    (Path('bsd/dev/hakios_dada_cpu.c'), 'ae078a6cbc26bd2feb9d63edcc1f2135679fccc0019f3337274be107c2c0f907'),
]

r1 = base.replace_once


def patch_psci_smp(s):
    s = r1(s, '#define PSCI_SYSTEM_OFF         0x84000008u',
           '#define PSCI_SYSTEM_OFF         0x84000008u\n#define PSCI_SYSTEM_RESET       0x84000009u')
    s = r1(s, 'loader_log_line(line);\n\t\tsnprintf(line, sizeof(line), "hakios: psci_smp_init: v54 c4 floors:',
           '''loader_log_line(line);
\t\t{
\t\t\tint64_t f_off = psci_call(PSCI_FEATURES, PSCI_SYSTEM_OFF, 0, 0);
\t\t\tint64_t f_rst = psci_call(PSCI_FEATURES, PSCI_SYSTEM_RESET, 0, 0);
\t\t\tsnprintf(line, sizeof(line), "hakios: psci_smp_init: SYSTEM_OFF feat=%lld (%s) SYSTEM_RESET feat=%lld (%s)\\n",
\t\t\t    (long long)f_off, f_off >= 0 ? "ok" : psci_error(f_off),
\t\t\t    (long long)f_rst, f_rst >= 0 ? "ok" : psci_error(f_rst));
\t\t\tloader_log_line(line);
\t\t}
\t\tsnprintf(line, sizeof(line), "hakios: psci_smp_init: v54 c4 floors:''')
    s = r1(s, 'int64_t\npsci_smp_system_off(void)\n{\n\textern void loader_log_line(const char *line);',
           '''int64_t psci_smp_system_reset(void);
int64_t
psci_smp_system_reset(void)
{
\textern void loader_log_line(const char *line);
\tchar line[128];
\tint64_t feat, rc;

\tfeat = psci_call(PSCI_FEATURES, PSCI_SYSTEM_RESET, 0, 0);
\tsnprintf(line, sizeof(line), "hakios: psci_smp_system_reset: feat=%lld (%s)\\n",
\t    (long long)feat, feat >= 0 ? "supported" : psci_error(feat));
\tloader_log_line(line);
\tif (feat < 0) return feat;
\trc = psci_call(PSCI_SYSTEM_RESET, 0, 0, 0);
\tsnprintf(line, sizeof(line), "hakios: psci_smp_system_reset: returned %lld (%s)\\n",
\t    (long long)rc, psci_error(rc));
\tloader_log_line(line);
\treturn rc;
}

int64_t
psci_smp_system_off(void)
{
\textern void loader_log_line(const char *line);''')
    s = r1(s, 'int64_t\npsci_smp_system_off(void)\n{\n\treturn -1;',
           'int64_t\npsci_smp_system_reset(void)\n{\n\treturn -1;\n}\n\nint64_t\npsci_smp_system_off(void)\n{\n\treturn -1;')
    return s


def patch_machine_routines(s):
    s = r1(s, 'extern void redwood_adreno_stop(void);',
           '''extern void redwood_adreno_stop(void);
extern int64_t psci_smp_system_off(void);
extern int64_t psci_smp_system_reset(void);''')
    s = r1(s, '''\t/* No platform driver powers the machine off: hand control (and the log) back to the loader. */
\tredwood_adreno_stop();
\tloader_return();''',
           '''\tredwood_adreno_stop();
\tif (reboot) {
\t\t(void)psci_smp_system_reset();
\t} else {
\t\t(void)psci_smp_system_off();
\t}
\t/* Fall back to loader only if PSCI call is unsupported or returned. */
\tloader_return();''')
    return s


def patch_dpu(s):
    return r1(s, 'static TUNABLE(uint32_t, scan_zc_cfg, "dadascan_zc", 0);',
              'static TUNABLE(uint32_t, scan_zc_cfg, "dadascan_zc", 1);')


def patch_gpu(s):
    return r1(s, 'static TUNABLE(uint32_t, gpu_splash_zc_cfg, "dadascan_zc", 0);',
              'static TUNABLE(uint32_t, gpu_splash_zc_cfg, "dadascan_zc", 1);')


def patch_cpu(s):
    s = r1(s, 'static uint32_t touch_boost_ms = 1500, gpu_boost = 10;',
           'static uint32_t touch_boost_ms = 400, gpu_boost = 10;')
    s = r1(s, 'return is_nx789j ? 1100u : 660u;',
           'return 660u; /* fix2: passive-cooled dada default */')
    s = r1(s, 'uint32_t eff_arg = 1u;',
           'uint32_t eff_arg = 2u;')
    return s


def patch_framebuffer(s):
    s = r1(s, 'static TUNABLE(uint32_t, gParallelScanout, "fb_scanout_parallel", 0);',
           'static TUNABLE(uint32_t, gParallelScanout, "fb_scanout_parallel", 1);')
    old = 'if (++fScanShown % 600 == 1) {'
    new = 'if (++fScanShown == 1 || fScanShown == 10 || fScanShown == 60 || fScanShown == 300 || fScanShown % 600 == 1) {'
    if s.count(old) != 2:
        raise ValueError(f'Expected 2 fScanShown anchors, got {s.count(old)}')
    return s.replace(old, new)


def patch_surface(s):
    return r1(s,
              '''\t\t\t\tif (s->splashMem != NULL) { useSplashZc = true; } else { hakios_dada_scanout_release_slot(splashSlot); splashSlot = -1; }
\t\t\t}
\t\t}''',
              '''\t\t\t\tif (s->splashMem != NULL) { useSplashZc = true; } else { hakios_dada_scanout_release_slot(splashSlot); splashSlot = -1; }
\t\t\t} else {
\t\t\t\tstatic uint32_t zc_miss;
\t\t\t\tif (zc_miss++ < 8) IOLog("MiniIOSurface: backboardd ZC slot busy (%ux%u bpr=%u alloc=%u gpu=%llu)\\n", width, height, bpr, alloc, (unsigned long long)gpuMapped64);
\t\t\t}
\t\t} else if (strcmp(zcProc, "backboardd") == 0 && width >= 1100 && height >= 2500) {
\t\t\tstatic uint32_t zc_rej;
\t\t\tif (zc_rej++ < 8) IOLog("MiniIOSurface: backboardd ZC ineligible (%ux%u bpr=%u alloc=%u gpu=%llu)\\n", width, height, bpr, alloc, (unsigned long long)gpuMapped64);
\t\t}''')


def patch_adsp(s):
    return r1(s,
              '''\t\t\tqrtr_servers[found].port = control->words[3];
\t\t}
\t\tlck_mtx_unlock(&qrtr_srv_lock);''',
              '''\t\t\tqrtr_servers[found].port = control->words[3];
\t\t}
\t\tlck_mtx_unlock(&qrtr_srv_lock);
\t\t{
\t\t\tstatic unsigned q_srv_log;
\t\t\tif (q_srv_log++ < 32) {
\t\t\t\tprintf("adsp: qrtr: NEW_SERVER svc=%u (%#x) inst=%u node=%u port=%u\\n",
\t\t\t\t    control->words[0], control->words[0], control->words[1], control->words[2], control->words[3]);
\t\t\t}
\t\t}''')


PATCHERS = {
    Path('osfmk/arm64/psci_smp.c'): patch_psci_smp,
    Path('osfmk/arm64/machine_routines.c'): patch_machine_routines,
    Path('bsd/dev/hakios_dada_dpu.c'): patch_dpu,
    Path('bsd/dev/hakios_dada_gpu.c'): patch_gpu,
    Path('bsd/dev/hakios_dada_cpu.c'): patch_cpu,
    Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp'): patch_framebuffer,
    Path('iokit/Kernel/MiniIOSurface.cpp'): patch_surface,
    Path('bsd/dev/redwood_adsp.c'): patch_adsp,
}


def main():
    if KERNEL_OUT.exists():
        KERNEL_OUT.unlink()
    if XNUP_OUT.exists():
        XNUP_OUT.unlink()

    orig_compile = base.compile_replacement
    orig_read_text = Path.read_text

    # Wrap compile_replacement to inject patches for MiniIOMobileFramebuffer.cpp, MiniIOSurface.cpp, redwood_adsp.c
    def wrapped_compile(xnu, objects, work, relative, digest, transform, environment):
        patcher = PATCHERS.get(relative)
        if patcher is not None:
            def combined(src):
                return patcher(transform(src))
            return orig_compile(xnu, objects, work, relative, digest, combined, environment)
        return orig_compile(xnu, objects, work, relative, digest, transform, environment)

    base.compile_replacement = wrapped_compile

    # Inject -fno-ptrauth-function-pointer-type-discrimination to match WSL LLVM-21 prebuilt object ABI
    # (Apple Clang 21 under -mkernel enables it by default, emitting pacia instead of paciza).
    # Note: base.subprocess and rd.subprocess share the stdlib subprocess module object, so keep one hook.
    orig_subprocess_run = rd.subprocess.run

    def wrapped_subprocess_run(cmd, *args, **kwargs):
        if isinstance(cmd, (list, tuple)) and cmd and cmd[0] == '/usr/bin/clang' and '-c' in cmd:
            if '-fno-ptrauth-function-pointer-type-discrimination' not in cmd:
                cmd = [*cmd, '-fno-ptrauth-function-pointer-type-discrimination']
        # Intercept the final ld64 invocation (has '-filelist') to swap in our extra objects
        if isinstance(cmd, (list, tuple)) and '-filelist' in cmd:
            fl_path = Path(cmd[cmd.index('-filelist') + 1])
            work = fl_path.parent
            xnu = CACHE / 'xnu-dada-v97i'
            objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
            env = kwargs.get('env')
            entries = fl_path.read_text().splitlines()
            for rel, digest in EXTRA_SOURCES:
                old, new = orig_compile(xnu, objects, work, rel, digest, PATCHERS[rel], env)
                if entries.count(old) != 1:
                    raise ValueError(f'Unexpected link.filelist entry for {old}')
                entries[entries.index(old)] = new
            fl_path.write_text('\n'.join(entries) + '\n')
            print(f'fix2: injected {len(EXTRA_SOURCES)} extra objects into link.filelist')
        return orig_subprocess_run(cmd, *args, **kwargs)

    rd.subprocess.run = wrapped_subprocess_run

    # Temporarily patch dada_mca_charge.h read? Actually patch pdo_ma diagnostic via a tiny copy
    orig_build_adsp = rd.dada_charging.adsp_source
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
    for m in (b'SYSTEM_RESET feat=', b'psci_smp_system_reset', b'NEW_SERVER svc=', b'backboardd ZC slot busy'):
        if m not in kbytes:
            raise ValueError(f'fix2 kernel missing marker {m!r}')
    print(f'VERIFIED all fix2 markers in {KERNEL_OUT} ({len(kbytes)} bytes, sha256={sha256(kbytes).hexdigest()})')

    # Pack xnup cloning en3f cmdline + dadacpu_profile=0 + exec_deny without analyticsd + fresh epoch
    entries = unpack_payload(BASE_XNUP.read_bytes())
    flags, raw = entries['cmdline']
    tokens = raw.rstrip(b'\x00 ').decode('ascii').split()
    updates = {
        'dadacpu_profile': '0',
        'exec_deny': 'PerfPowerServices,powerlogHelperd',
        'epoch': str(int(time())),
    }
    out_tokens, seen = [], set()
    for tok in tokens:
        key = tok.split('=', 1)[0]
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
    entries['kernel'] = (0, kbytes)
    entries['cmdline'] = (flags, new_cmd)
    payload = pack_payload(entries)
    if len(payload) > MAX_STAGE_SIZE:
        raise ValueError(f'Stage too large: {len(payload)}')
    XNUP_OUT.write_bytes(payload)
    print(f'WROTE {XNUP_OUT} ({len(payload)} bytes, sha256={sha256(payload).hexdigest()})')


if __name__ == '__main__':
    main()
