"""Build en3f-fix3 kernel + xnup cleanly on macOS.

Changes vs en3f-fix2:
- Keeps psci_smp.c (SYSTEM_OFF/SYSTEM_RESET probe + psci_smp_system_reset()).
- Keeps machine_routines.c (halt_all_cpus -> psci_smp_system_reset/off, fallback loader_return()).
- Keeps dadascan_zc=1 in hakios_dada_dpu.c and hakios_dada_gpu.c.
- Keeps passive-cooled Dada governor defaults in hakios_dada_cpu.c (GPU cap 660 MHz, eff=2, boost=400 ms).
- Keeps MiniIOSurface.cpp ZC slot busy / ineligible diagnostic.
- Keeps redwood_adsp.c QRTR NEW_SERVER service discovery log (first 32).
- Keeps fb_scanout_parallel=0 by default (isolates whether gParallelScanout=1 caused Project SI hang).
- Adds 8-frame diagnostic IOLog in MiniIOMobileFramebuffer.cpp explaining why zero-copy scanout() was bypassed.
"""
from hashlib import sha256
from pathlib import Path
import sys
from time import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_fix2_kernel as f2  # noqa: E402
import build_radio_diag_kernel as rd  # noqa: E402
import rebuild_display_kernel as base  # noqa: E402
from build_from_pair import MAX_STAGE_SIZE, pack_payload, unpack_payload  # noqa: E402

WORKSPACE = HERE.parent
CACHE = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1'
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
BASE_XNUP = OUT / 'kernel-stage-cell-en3f-ap-d15-m5.xnup'
KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix3.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix3.xnup'

r1 = base.replace_once


def patch_framebuffer_fix3(s):
    # Leave gParallelScanout = 0 (default) to isolate Project SI hang; log early fScanShown + bypass reasons.
    old = 'if (++fScanShown % 600 == 1) {'
    new = 'if (++fScanShown == 1 || fScanShown == 10 || fScanShown == 60 || fScanShown == 300 || fScanShown % 600 == 1) {'
    if s.count(old) != 2:
        raise ValueError(f'Expected 2 fScanShown anchors, got {s.count(old)}')
    s = s.replace(old, new)
    s = r1(
        s,
        '''\tconst int singleIdx = fb_find_single_active_layer_w33(ids, has);
\tbool scanned = false;''',
        '''\tconst int singleIdx = fb_find_single_active_layer_w33(ids, has);
\tbool scanned = false;
\t{
\t\tstatic uint32_t zc_dbg;
\t\tif (fScan && zc_dbg < 8) {
\t\t\tzc_dbg++;
\t\t\tif (singleIdx >= 0) {
\t\t\t\tMiniIOSurface *ds = surfaces[singleIdx];
\t\t\t\tint32_t dsrc[4], ddst[4];
\t\t\t\tmemcpy(dsrc, swap + SWAP_SOURCE(singleIdx), sizeof(dsrc));
\t\t\t\tmemcpy(ddst, swap + SWAP_DEST(singleIdx), sizeof(ddst));
\t\t\t\tbool fs = fb_rect_is_fullscreen_w33(dsrc, ddst, ds->info.width, ds->info.height, fWidth, fHeight);
\t\t\t\tIOLog("ZCDBG #%u single=%d sid=%u slot=%d %ux%u (disp %ux%u) bpe=%u pl=%u fs=%d src=%d,%d,%d,%d dst=%d,%d,%d,%d ids=%u,%u,%u,%u\\n",
\t\t\t\t    zc_dbg, singleIdx, ds->sid, ds->splashSlot, ds->info.width, ds->info.height, fWidth, fHeight,
\t\t\t\t    ds->info.bytesPerElement, ds->info.planeCount, fs ? 1 : 0,
\t\t\t\t    dsrc[0], dsrc[1], dsrc[2], dsrc[3], ddst[0], ddst[1], ddst[2], ddst[3],
\t\t\t\t    ids[0], ids[1], ids[2], ids[3]);
\t\t\t} else {
\t\t\t\tIOLog("ZCDBG #%u multi ids=%u,%u,%u,%u has=%d,%d,%d,%d\\n",
\t\t\t\t    zc_dbg, ids[0], ids[1], ids[2], ids[3], has[0], has[1], has[2], has[3]);
\t\t\t}
\t\t}
\t}''',
    )
    return s


def patch_loader_return(s):
    return r1(
        s,
        '\tloader_jump(0, 0);\n}',
        '''\t/* fix3-diag: xnuloader truncates returned logs to 32767 B; mirror tail + panic buffer to head! */
\tif (loader_log_len > 30000u) {
\t\tstatic const char hdr[] = "=== FIX3 RETURN TAIL (orig len=";
\t\tuint32_t orig_len = loader_log_len;
\t\tuint32_t keep = orig_len < 28000u ? orig_len : 28000u;
\t\tuint32_t start = orig_len - keep;
\t\tuint32_t p = 0;
\t\tfor (uint32_t i = 0; i < sizeof(hdr) - 1; i++) loader_log_scratch[p++] = hdr[i];
\t\tchar num[16]; int ni = 0; uint32_t tmp = orig_len;
\t\tif (tmp == 0) num[ni++] = '0';
\t\twhile (tmp > 0) { num[ni++] = (char)('0' + (tmp % 10)); tmp /= 10; }
\t\twhile (ni > 0) loader_log_scratch[p++] = num[--ni];
\t\tstatic const char hdr2[] = ") ===\\n";
\t\tfor (uint32_t i = 0; i < sizeof(hdr2) - 1; i++) loader_log_scratch[p++] = hdr2[i];
\t\t__builtin_memcpy(loader_log_scratch + p, loader_log + start, keep);
\t\tp += keep;
\t\t__builtin_memcpy(loader_log, loader_log_scratch, p);
\t\tloader_log_len = p;
\t}
\tloader_jump(0, 0);
}''',
    )


PATCHERS = dict(f2.PATCHERS)
PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = patch_framebuffer_fix3
PATCHERS[Path('osfmk/arm64/loader_return.c')] = patch_loader_return

EXTRA_SOURCES_FIX3 = list(f2.EXTRA_SOURCES) + [
    (Path('osfmk/arm64/loader_return.c'), '663b7f13ee0863170a3327c0f1a2fe9fff58d476eb0e356ae2bd2034c5eb99ab'),
]


def main():
    if KERNEL_OUT.exists():
        KERNEL_OUT.unlink()
    if XNUP_OUT.exists():
        XNUP_OUT.unlink()

    orig_compile = base.compile_replacement

    def wrapped_compile(xnu, objects, work, relative, digest, transform, environment):
        patcher = PATCHERS.get(relative)
        if patcher is not None:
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
            for rel, digest in EXTRA_SOURCES_FIX3:
                old, new = orig_compile(xnu, objects, work, rel, digest, PATCHERS[rel], env)
                if entries.count(old) != 1:
                    raise ValueError(f'Unexpected link.filelist entry for {old}')
                entries[entries.index(old)] = new
            fl_path.write_text('\n'.join(entries) + '\n')
            print(f'fix3: injected {len(EXTRA_SOURCES_FIX3)} extra objects into link.filelist')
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
    for m in (b'SYSTEM_RESET feat=', b'psci_smp_system_reset', b'NEW_SERVER svc=', b'backboardd ZC slot busy', b'ZCDBG #', b'FIX3 RETURN TAIL'):
        if m not in kbytes:
            raise ValueError(f'fix3 kernel missing marker {m!r}')
    print(f'VERIFIED all fix3 markers in {KERNEL_OUT} ({len(kbytes)} bytes, sha256={sha256(kbytes).hexdigest()})')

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
