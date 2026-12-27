"""Build preboot-fix kernel with keep=1 + bb_uim_prov=1 and QMI diagnostics.

Two changes over build_preboot_fix_kernel.py:
1. Allow the mode-5 bridge profile to combine mpss_keep=1 with
   bb_uim_prov=1 (the invalid-profile check rejected any non-zero keep).
   Give D97i a sane 55 s deadline instead of the keep=1 underflow.
2. Print bb_format_qmi_stats() in each D96j snapshot as "D96k qmi ...".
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
import build_preboot_fix_kernel as pf  # noqa: E402
import dada_camera  # noqa: E402
import dada_cellular  # noqa: E402
import dada_charging  # noqa: E402
import rebuild_display_kernel as base  # noqa: E402
from wave76_patch import KERNEL_MARKER, QMUX_SOURCE, QMUX_SOURCE_SHA256, patch_source  # noqa: E402

BB_SOURCE = Path('iokit/Kernel/HakiosBaseband.cpp')
BB_SHA = 'ab0867f4e8a01ef750ca759324eb445166a273b0a7f6c0ca27248debca23be43'

PROFILE_OLD = ('\tif (bb_bridge && uim_prov && (mode != 5U || m2_en || uim_prov != 1U ||\n'
               '\t    keep || ssr_max || timeout_s != 60U || !ipa_en)) {\n')
# Relax original (keep || ssr_max rejection): allow mpss_keep=1, bb_uim_prov=1 and mpss_ssr_max>0.
PROFILE_OLD = ('\tif (bb_bridge && uim_prov && (mode != 5U || m2_en || uim_prov != 1U ||\n'
               '\t    keep || ssr_max || timeout_s != 60U || !ipa_en)) {\n')
PROFILE_NEW = ('\tif (bb_bridge && uim_prov && (mode != 5U || m2_en || uim_prov != 1U ||\n'
               '\t    timeout_s != 60U || !ipa_en)) {\n')

DEADLINE_OLD = '\t\t\tif (ctx->d97i.enabled) ctx->d97i.deadline = bounded_deadline - 5000U;\n'
DEADLINE_NEW = ('\t\t\tif (ctx->d97i.enabled) ctx->d97i.deadline = (keep != 0U) ? '
                '(t_sess + 55000ULL) : (bounded_deadline - 5000U);\n')

SNAP_OLD = ('\t    __atomic_load_n(&g_bb->log_bb_reset, __ATOMIC_RELAXED), image, sahara);\n'
            '\tloader_log_line(line);\n'
            '}\n')
SNAP_NEW = ('\t    __atomic_load_n(&g_bb->log_bb_reset, __ATOMIC_RELAXED), image, sahara);\n'
            '\tloader_log_line(line);\n'
            '\t{\n'
            '\t\tchar qstats[768], qline[1024];\n'
            '\t\tsize_t qlen = bb_format_qmi_stats(qstats, sizeof(qstats));\n'
            '\t\tif (qlen > 0U) {\n'
            '\t\t\tsnprintf(qline, sizeof(qline), "D96k qmi phase=%u %s\\n", phase, qstats);\n'
            '\t\t\tloader_log_line(qline);\n'
            '\t\t}\n'
            '\t}\n'
            '}\n')


def modem_source(source):
    source = cl.modem_source(source)
    source = base.replace_once(source, PROFILE_OLD, PROFILE_NEW)
    return base.replace_once(source, DEADLINE_OLD, DEADLINE_NEW)


def bridge_source(source):
    return base.replace_once(source, SNAP_OLD, SNAP_NEW)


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
    with TemporaryDirectory(dir=output.parent, prefix='v97i-keep-prov-') as temp:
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
            (BB_SOURCE, BB_SHA, bridge_source),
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
        linked = work / 'xnu-keep-prov.unstripped'
        subprocess.run(
            [*linker, '-filelist', link_list, *auxiliary, '-o', linked, *archives],
            cwd=objects, env=environment, check=True,
        )
        stripped = work / 'xnu-keep-prov.macho'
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
            'base_kernel': 'xnu-dada-v97i-preboot-fix',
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
