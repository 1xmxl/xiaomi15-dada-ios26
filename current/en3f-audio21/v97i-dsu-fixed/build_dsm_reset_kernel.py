"""Build keep-prov kernel with stale modem-shared-memory hygiene on every boot.

Two additions over build_keep_provision_kernel.py:
1. Zero DSM1/DSM2 (MSS-owned shared regions) right after assigning them to
   MSS_MSA on every boot, so garbage left by an abrupt power cut cannot
   crash the modem firmware before it publishes SMP2P.
2. Zero the stale GLINK SMEM descriptor on boot #0 too (was only done for
   attempt > 0, i.e. SSR retries), removing stale OUR_HEAD after a hard reset.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'dada-wave76-baseband'))

import build_commcenter_late_kernel as cl  # noqa: E402
import build_keep_provision_kernel as kp  # noqa: E402
import build_preboot_fix_kernel as pf  # noqa: E402
import dada_camera  # noqa: E402
import dada_cellular  # noqa: E402
import dada_charging  # noqa: E402
import rebuild_display_kernel as base  # noqa: E402
from wave76_patch import KERNEL_MARKER, QMUX_SOURCE, QMUX_SOURCE_SHA256, patch_source  # noqa: E402

BB_SOURCE = Path('iokit/Kernel/HakiosBaseband.cpp')
BB_SHA = kp.BB_SHA

DSM_OLD = ('\t\treturn false;\n'
           '\t}\n'
           '\treturn true;\n'
           '}\n\n'
           'static __attribute__((noinline)) bool\n'
           'mpss_dsm_unassign_to_hlos')
DSM_NEW = ('\t\treturn false;\n'
           '\t}\n'
           '\t{\n'
           '\t\tstatic const uint32_t z_src[1] = { MPSS_VMID_MSS_MSA };\n'
           '\t\tstatic const uint32_t z_dst[1] = { MPSS_VMID_HLOS };\n'
           '\t\tconst uint64_t z_base[2] = { MPSS_DSM1_BASE, MPSS_DSM2_BASE };\n'
           '\t\tconst uint64_t z_size[2] = { MPSS_DSM1_SIZE, MPSS_DSM2_SIZE };\n'
           '\t\tuint32_t z_zeroed = 0U;\n'
           '\t\tfor (uint32_t i = 0U; i < 2U; i++) {\n'
           '\t\t\tstruct mpss_iomap zmap;\n'
           '\t\t\tif (mpss_assign_mem_ex(stage_base, z_base[i], z_size[i],\n'
           '\t\t\t    z_src, 1U, z_dst, perm, 1U, "dsm-zero->hlos") != 0) {\n'
           '\t\t\t\tcontinue;\n'
           '\t\t\t}\n'
           '\t\t\tif (mpss_iomap_open(&zmap, z_base[i], (vm_size_t)z_size[i], VM_WIMG_WCOMB)) {\n'
           '\t\t\t\tio_zero_wcomb(zmap.va, (size_t)z_size[i]);\n'
           '\t\t\t\tdsb_sy();\n'
           '\t\t\t\tmpss_iomap_close(&zmap);\n'
           '\t\t\t\tz_zeroed++;\n'
           '\t\t\t}\n'
           '\t\t\tif (mpss_assign_mem_ex(stage_base, z_base[i], z_size[i],\n'
           '\t\t\t    src, 1U, dst, perm, 1U, "dsm-zero->mss") != 0) {\n'
           '\t\t\t\tsay("mpss-m1:   DSM%u zero: re-assign->mss failed\\n", i + 1U);\n'
           '\t\t\t\treturn false;\n'
           '\t\t\t}\n'
           '\t\t}\n'
           '\t\tsay("mpss-m1:   DSM1/DSM2 zeroed while HLOS-owned then handed to MSS (%u/2)\\n", z_zeroed);\n'
           '\t}\n'
           '\treturn true;\n'
           '}\n\n'
           'static __attribute__((noinline)) bool\n'
           'mpss_dsm_unassign_to_hlos')

GDESC_OLD = ('/* Reset existing GLINK SMEM descriptor before boot #1+ PAS_AUTH_AND_RESET (no stale OUR_HEAD!) */\n'
             '\t\tif (attempt > 0U) {')
GDESC_NEW = ('/* Reset existing GLINK SMEM descriptor on every boot (no stale OUR_HEAD after hard reset!) */\n'
             '\t\tif (1) {')


def modem_source(source):
    source = kp.modem_source(source)
    source = base.replace_once(source, DSM_OLD, DSM_NEW)
    return base.replace_once(source, GDESC_OLD, GDESC_NEW)


def rebuild(cache, output):
    xnu = cache / 'xnu-dada-v97i'
    objects = xnu / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
    if sha256((objects / base.KERNEL_NAME).read_bytes()).hexdigest() != base.BASE_KERNEL_SHA:
        raise ValueError('The original V97i build cache does not match')
    if output.exists():
        raise FileExistsError(output)
    tools = cache / 'kernel-build/xnu-deps/host/bin'
    environment = os.environ.copy()
    environment['DADA_XNU_HOST_TOOLS'] = str(tools)
    with TemporaryDirectory(dir=output.parent, prefix='v97i-dsm-reset2-') as temp:
        work = Path(temp)
        (work / 'dada_wave76_nas.h').write_bytes(cl.WAVE76_SRC.read_bytes())

        def adsp_source(source):
            source = dada_charging.adsp_source(source, base.replace_once, usb_telemetry=True)
            return dada_cellular.rpmh_source(source, base.replace_once)

        def torch_source(_source):
            return '#define DADA_TORCH_DEFAULT_MODE 3u\n' + cl.TORCH_SOURCE.read_text()

        def exec_source(source):
            return base.replace_once(
                source, 'static char exec_inject_conf[512];', 'static char exec_inject_conf[4096];')

        replacements = [
            (base.SOURCE, base.SOURCE_SHA, base.display_source),
            (base.FRAMEBUFFER_SOURCE, base.FRAMEBUFFER_SHA, base.status_bar_layout_source),
            (base.AUDIO_SOURCE, base.AUDIO_SHA, base.playback_source),
            (base.MODEM_SOURCE, base.MODEM_SHA, modem_source),
            (Path('bsd/dev/redwood_adsp.c'), dada_charging.ADSP_SHA, adsp_source),
            (Path('bsd/dev/hakios_dada_gauge.c'), dada_charging.GAUGE_SHA,
             lambda source: base.gauge_source(source, True, True)),
            (base.TORCH_SOURCE, base.TORCH_SHA, torch_source),
            (base.EXEC_SOURCE, base.EXEC_SHA, exec_source),
            (Path('bsd/dev/hakios_dada_camera.c'), dada_camera.CAMERA_SHA,
             lambda source: dada_camera.camera_source(source, base.replace_once)),
            (QMUX_SOURCE, QMUX_SOURCE_SHA256, patch_source),
            (BB_SOURCE, BB_SHA, kp.bridge_source),
            (pf.APFS_SOURCE, pf.APFS_SHA, pf.apfs_source),
        ]

        entries = (objects / 'link.filelist').read_text().splitlines()
        changed = []
        for relative, digest, transform in replacements:
            old, new = base.compile_replacement(
                xnu, objects, work, relative, digest, transform, environment
            )
            if entries.count(old) != 1:
                raise ValueError(f'Unexpected linker file list for {old}')
            entries[entries.index(old)] = new
            changed.append(str(relative))

        link_list = work / 'link.filelist'
        link_list.write_text('\n'.join(entries) + '\n')
        linker = shlex.split((objects / '.LDFLAGS').read_text().rstrip('\0\n '))
        archives = shlex.split(
            (objects / f'{base.KERNEL_NAME}.link/{base.KERNEL_NAME}.linkarchives').read_text()
        )
        auxiliary = ('lastkerneldataconst.o', 'lastkernelconstructor.o', 'nonlto.o', 'version.o')
        linked = work / 'xnu-dsm-reset2.unstripped'
        subprocess.run(
            [*linker, '-filelist', link_list, *auxiliary, '-o', linked, *archives],
            cwd=objects, env=environment, check=True,
        )
        stripped = work / 'xnu-dsm-reset2.macho'
        subprocess.run(
            [tools / 'strip', '-S', linked, '-o', stripped],
            cwd=objects, env=environment, check=True,
        )
        assembly = objects / 'osfmk/DEVELOPMENT/machine_routines_asm.o'
        data = base.repair_vectors(stripped.read_bytes(), assembly.read_bytes())

        markers = (
            b'D97c preboot standalone check',
            b'D97c preboot link installed',
            b'Dada MPSS: XO boot clock %s',
            b'Dada CommCenter bridge bound after MPSS READY',
            b'D96k qmi phase=%u %s',
            b'DSM1/DSM2 zeroed while HLOS-owned then handed to MSS',
            KERNEL_MARKER,
        )
        missing = [m for m in markers if m not in data]
        if missing:
            raise ValueError(f'Compiled kernel is missing markers: {missing!r}')
        if data.count(b'D97c preboot link installed') != 1:
            raise ValueError('Unexpected duplicate D97c log strings')
        with output.open('xb') as stream:
            stream.write(data)
        digest = sha256(data).hexdigest()
        output.with_suffix(output.suffix + '.json').write_text(json.dumps({
            'kernel_sha256': digest,
            'kernel_size': len(data),
            'base_kernel': 'xnu-dada-v97i-keep-prov + dsm zero in HLOS ownership + glink reset',
            'changed_sources': changed,
            'markers': [m.decode('ascii', errors='replace') for m in markers],
        }, indent=2) + '\n', encoding='utf-8')
    print(f'{output} SHA-256 {digest}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('cache', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    rebuild(args.cache.resolve(), args.output.resolve())
