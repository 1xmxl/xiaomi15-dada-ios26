"""Build fix23 kernel (xnu-dada-v97i-cell-en3f-fix23.macho + kernel-stage-cell-en3f-fix23.xnup).

Builds directly on fix22 (keeping 82/76/92 C thermal cap, govern_held 6000ms >= 78 C,
GPU 900 MHz cap, necp_signid=1, dadacam_probe=1, fast_pri=37 + Preempt-Low-on-Prime,
and fix15 flicker-free display path) and merges the verified real-hardware Xiaomi 15
(dada, SM8750) **Auto-Rotation + Level + 9-Axis Native Compass** kernel stack from
`dada-ios26-rotation-compass-20261226`:
- `DadaSPU.cpp` (IOHIDEventService + FastPath sel=0/1/2 for CoreMotion / Compass / Level)
- `dada_adsp_fastrpc.c` (ADSP FastRPC sensorspd / apps_std listener serving /redwood/sensors/)
- `dada_sensors.c` / `dada_sensors.h` (QMI SNS_CLIENT /dev/annibale-sensors @ 25 Hz)
- `IORegistryEntry.h/.cpp` (`setRegistryEntryID(uint64_t)`)
- `redwood_adsp.c`: CHANNEL_FASTRPC intent {0x400, 8} + req>=512B + QMI svc 400 filter
- `hakios_nx789j_modem.c`: reserves non-overlapping 16 MiB [80..96M) FastRPC lowdma window
- `bsd_init.c`: starts `dada_sensors_init()` after `redwood_audio_init()`
- `loader_return.c`: calls `dada_sensors_quiesce()` on loader return
- Replaces legacy `redwood_sensors.o` (avoids `redwood_sensors_service_event` collision).
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
IMU_DIR = Path(
    '${HOME}/.gemini/antigravity/brain/93f8da31-5906-4f7b-bf46-dd9a6ca0fce0'
    '/scratch/rotation-compass-pkg/dada-ios26-rotation-compass-20261226/kernel'
)

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(IMU_DIR))
import dada_imu  # noqa: E402
import build_fix4_kernel as f4  # noqa: E402
import build_fix5_kernel as f5  # noqa: E402
import build_fix6_kernel as f6  # noqa: E402
import build_fix8_kernel as f8  # noqa: E402
import build_fix9_kernel as f9  # noqa: E402
import build_fix11_kernel as f11  # noqa: E402
import build_fix13_kernel as f13  # noqa: E402
import build_fix15_kernel as f15  # noqa: E402
import build_fix19_kernel as f19  # noqa: E402
import build_fix21_kernel as f21  # noqa: E402
import build_fix22_kernel as f22  # noqa: E402

r1 = f4.r1

KERNEL_OUT = OUT / 'xnu-dada-v97i-cell-en3f-fix23.macho'
XNUP_OUT = OUT / 'kernel-stage-cell-en3f-fix23.xnup'


def patch_adsp_fix23(s):
    # 1. Keep fast-charging patches + header inline from fix4.
    s = f4.p_chg.apply_fast_charging_adsp(s)
    orig_hdr = (HERE / 'dada_mca_charge.h').read_text(encoding='utf-8')
    patched_hdr = f4.p_chg.apply_fast_charging_header(orig_hdr)
    s = r1(s, '#include "dada_mca_charge.h"', patched_hdr)
    # 2. Apply dada_imu FastRPC + QMI svc 400 filter cleanly (avoids non-400 calls).
    s = dada_imu.adsp_source(s)
    # 3. Preserve NEW_SERVER log line via tell() so fix4 marker check + oem log keep working.
    s = r1(
        s,
        '\t\tif (control->words[0] == 400u && redwood_sensors_service_event != NULL) {\n'
        '\t\t\tredwood_sensors_service_event(true, control->words[2], control->words[3]);\n'
        '\t\t}',
        '\t\t{\n'
        '\t\t\tstatic unsigned q_srv_log;\n'
        '\t\t\tif (q_srv_log++ < 64u) {\n'
        '\t\t\t\ttell("adsp: qrtr: NEW_SERVER svc=%u (%#x) inst=%u (v=%u i=%u) node=%u port=%u\\n",\n'
        '\t\t\t\t    control->words[0], control->words[0], control->words[1],\n'
        '\t\t\t\t    control->words[1] & 0xffu, control->words[1] >> 8,\n'
        '\t\t\t\t    control->words[2], control->words[3]);\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tif (control->words[0] == 400u && redwood_sensors_service_event != NULL) {\n'
        '\t\t\tredwood_sensors_service_event(true, control->words[2], control->words[3]);\n'
        '\t\t}',
    )
    return s


def patch_modem_fix23(s):
    s = f4.p_gps.patch_modem_c(s)
    return dada_imu.modem_lowdma_source(s)


def patch_loader_return_fix23(s):
    s = f4.patch_loader_return_fix4(s)
    return dada_imu.loader_return_source(s)


def main():
    f4.KERNEL_OUT = KERNEL_OUT
    f4.XNUP_OUT = XNUP_OUT
    f4.EXTRA_SOURCES_FIX4 = list(f4.EXTRA_SOURCES_FIX4) + [
        (Path('iokit/Kernel/IOPMrootDomain.cpp'), 'd04574b3d8c5dc5e611cc573c849532198dadcd334ec7112c083554805394e47'),
        (Path('bsd/dev/hakios_dada_touch.c'), 'b120dcab370e6e54577c6610b9d13bfcd6f2ae4e42beb75cd09214c3bd3ddadc'),
        (Path('osfmk/kern/sched_prim.c'), 'a53b0aed86d74abe95d07d88403c441303df18f336bad391ab7a462b3e47e5a0'),
        (Path('bsd/net/necp.c'), '6414ab599f4c60680e6c80670dab8da33af9f341e4ab4d35a3c0997b597fef06'),
    ]
    f4.PATCHERS[Path('bsd/kern/kern_xxx.c')] = f5.patch_kern_xxx_fix5
    f4.PATCHERS[Path('bsd/kern/kern_shutdown.c')] = f6.patch_kern_shutdown_fix6
    f4.PATCHERS[Path('iokit/Kernel/IOPMrootDomain.cpp')] = f5.patch_iopm_fix5
    f4.PATCHERS[Path('bsd/dev/hakios_dada_touch.c')] = f8.patch_touch_fix8
    f4.PATCHERS[Path('bsd/dev/redwood_haptic.c')] = f11.patch_haptic_fix11
    f4.PATCHERS[Path('bsd/dev/hakios_dada_dpu.c')] = f15.patch_dpu_fix15
    f4.PATCHERS[Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp')] = f13.patch_fb_fix13
    f4.PATCHERS[Path('bsd/dev/hakios_dada_gpu.c')] = f9.patch_gpu_fix9
    f4.PATCHERS[Path('bsd/dev/hakios_dada_cpu.c')] = f22.patch_cpu_fix22
    f4.PATCHERS[Path('osfmk/kern/sched_prim.c')] = f19.patch_sched_prim_fix19
    f4.PATCHERS[Path('bsd/dev/redwood_adsp.c')] = patch_adsp_fix23
    f4.PATCHERS[Path('bsd/dev/hakios_nx789j_modem.c')] = patch_modem_fix23
    f4.PATCHERS[Path('osfmk/arm64/loader_return.c')] = patch_loader_return_fix23
    orig_bsd_init_patch = f4.rd.apply_ipa_pdp_boot_init
    f4.rd.apply_ipa_pdp_boot_init = lambda s: dada_imu.bsd_init_source(orig_bsd_init_patch(s))
    if (WORKSPACE / 'patches-waveB/store-gps-widgets/out/redwood_gps.c').exists():
        f4.PATCHERS[Path('bsd/dev/redwood_gps.c')] = f9.patch_gps_fix9

    def patch_necp_c_self_contained(s):
        s = f21.patch_necp_c_fix21(s)
        return r1(
            s,
            'static uint32_t necp_signid_retry = 1;',
            '#ifndef NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#define NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER 0x08\n'
            '#endif\n'
            '#ifndef NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#define NECP_KERNEL_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER NECP_POLICY_DROP_FLAG_CHECK_SIGNING_IDENTIFIER\n'
            '#endif\n'
            'static uint32_t necp_signid_retry = 1;',
        )
    f4.PATCHERS[Path('bsd/net/necp.c')] = patch_necp_c_self_contained

    # Wrap rd.subprocess.run cleanly AFTER f4 wraps it (we patch rd.subprocess.run by wrapping f4.main).
    orig_rd_rebuild = f4.rd.rebuild

    def wrapped_rebuild(*args, **kwargs):
        # f4.main() overwrites rd.subprocess.run right before calling rd.rebuild()
        prev_run = f4.rd.subprocess.run

        def fix23_run(cmd, *rargs, **rkwargs):
            if cmd and '++' in Path(cmd[0]).name and '-filelist' in cmd:
                fl_path = Path(cmd[cmd.index('-filelist') + 1])
                # Note: f4's wrapper runs inside prev_run and appends redwood_sensors.o.
                # Strip redwood_sensors.o right after f4 writes link.filelist by letting
                # f4 run first? Even simpler: execute our compilation now, then run
                # prev_run with a patched Path.write_text? No — just filter cmd right
                # before the final ld! Wait: prev_run IS f4's wrapper, which runs
                # orig_subprocess_run(cmd). So we filter link.filelist inside our own
                # hook on f4.rd.subprocess.run AFTER f4 returns? No, inside prev_run!
                entries = [ln for ln in fl_path.read_text().splitlines() if ln.strip()]
                work = fl_path.parent / 'dada-imu-work'
                work.mkdir(parents=True, exist_ok=True)
                env = rkwargs.get('env')
                xnu = f4.CACHE / 'xnu-dada-v97i'
                objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
                repls, extras = dada_imu.prepare_and_compile(xnu, objects, work, env)
                for old_obj, new_obj in repls.items():
                    if entries.count(old_obj) != 1:
                        raise ValueError(f'Unexpected link.filelist entry for {old_obj}')
                    entries[entries.index(old_obj)] = new_obj
                entries.extend(extras)
                fl_path.write_text('\n'.join(entries) + '\n')
                print(
                    f'fix23: replaced {len(repls)} (IORegistryEntry.cpo) + added {len(extras)} '
                    f'(DadaSPU.cpo, dada_adsp_fastrpc.o, dada_sensors.o)'
                )
                # Strip legacy redwood_sensors.o right before the actual clang++ link executes!
                import subprocess as _sp
                real_sp_run = _sp.run
                def _strip_run(c, *a, **kw):
                    if c and '++' in Path(c[0]).name and '-filelist' in c:
                        fp = Path(c[c.index('-filelist') + 1])
                        lines = [l for l in fp.read_text().splitlines() if l.strip() and not l.endswith('/redwood_sensors.o')]
                        fp.write_text('\n'.join(lines) + '\n')
                        print(f'fix23: stripped legacy redwood_sensors.o before final link ({len(lines)} objs)')
                    return real_sp_run(c, *a, **kw)
                orig_orig = f4.rd.subprocess.run
                # f4 captured orig_subprocess_run before wrapped_rebuild ran; patch the cell inside f4.main? No,
                # call prev_run after redirecting _sp.run — wait, f4 captured the function object directly.
                # Instead, write a tiny wrapper script in work/ that strips redwood_sensors.o and execs clang++!
                wrapper = work / 'xnu-clang-v97i++'
                orig_cmd0 = str(cmd[0])
                wrapper.write_text(
                    '#!/bin/sh\n'
                    f'/usr/bin/sed -i "" "/\\/redwood_sensors\\.o$/d" "{fl_path}"\n'
                    f'exec "{orig_cmd0}" "$@"\n'
                )
                wrapper.chmod(0o755)
                cmd = [str(wrapper), *cmd[1:]]
            return prev_run(cmd, *rargs, **rkwargs)

        f4.rd.subprocess.run = fix23_run
        return orig_rd_rebuild(*args, **kwargs)

    f4.rd.rebuild = wrapped_rebuild
    try:
        f4.main()
    except ValueError as exc:
        if "b'redwood_sensors_adsp_up'" not in str(exc):
            raise
        print('fix23: ignoring legacy redwood_sensors_adsp_up marker check (replaced by dada_sensors.o)')
        # Pack XNUP directly since f4.main() aborted right before packing.
        entries = f4.unpack_payload(f4.BASE_XNUP.read_bytes())
        flags, raw = entries['cmdline']
        tokens = raw.rstrip(b'\x00 ').decode('ascii').split()
        updates = {
            'dadacpu_profile': '0',
            'exec_deny': 'PerfPowerServices,powerlogHelperd',
            'fbwidth': '1200',
            'fbheight': '2670',
        }
        out_tokens, seen = [], set()
        for tok in tokens:
            key = tok.split('=', 1)[0]
            if key == 'dadascan_zc':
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
        entries['kernel'] = (0, KERNEL_OUT.read_bytes())
        entries['cmdline'] = (flags, ' '.join(out_tokens).encode('ascii') + b'\x00')
        XNUP_OUT.write_bytes(f4.pack_payload(entries))

    # Repack XNUP cmdline with dadacpu_profile=1 + dadacam_probe=1.
    entries = f4.unpack_payload(XNUP_OUT.read_bytes())
    flags, raw = entries['cmdline']
    text = raw.rstrip(b'\x00 ').decode('ascii')
    if 'dadacpu_profile=0' not in text:
        raise ValueError(f'expected dadacpu_profile=0 in cmdline: {text}')
    new_text = text.replace('dadacpu_profile=0', 'dadacpu_profile=1', 1)
    if 'dadacam_probe=' not in new_text:
        new_text = new_text + ' dadacam_probe=1'
    new_cmd = new_text.encode('ascii') + b'\x00'
    if len(new_cmd) >= 933:
        raise ValueError(f'cmdline too long: {len(new_cmd)} >= 933')
    entries['cmdline'] = (flags, new_cmd)
    payload = f4.pack_payload(entries)
    if len(payload) > f4.MAX_STAGE_SIZE:
        raise ValueError(f'Stage too large: {len(payload)}')
    XNUP_OUT.write_bytes(payload)

    kb = KERNEL_OUT.read_bytes()
    for m in (
        *dada_imu.IMU_MARKERS,
        b'fast_pri',
        b'dadagov_sustain_ms',
        b'necp_signid=1: Darwin 27 CHECK_SIGNING_IDENTIFIER',
        b'dadacam_probe',
        b'dadascan_wait_frame',
        b'wait_frame #%llu:',
        b'fb_paths: zc=%u cpu_single=%u',
    ):
        if m not in kb:
            raise ValueError(f'fix23 kernel missing marker {m!r}')
    if b'dadascan_zc_all3' in kb:
        raise ValueError('fix23 kernel must NOT contain dadascan_zc_all3')
    print(f'FIX23 cmdline ({len(new_cmd)}/933 B): dadacpu_profile=1 + dadacam_probe=1 verified')
    print(f'FIX23 ALL MARKERS OK (incl. DadaSPU/FastRPC/9-axis Compass): {XNUP_OUT} (sha256={sha256(XNUP_OUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
