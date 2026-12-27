"""Build the CommCenter-late kernel with the D97c preboot link decoupled from
the "System" volume check.

In the current APFS source d97c_preboot() is only reachable through
d96_system_jobs(), which returns early unless the volume is named "System".
The device DSU root volume is named "LuckG23G90.V53OS", so the
/private/preboot/726564... link is never installed.  Restore the older
behaviour: allocate the synthetic table inside d97c_preboot() if needed and
call it from apfs_mount_common() for every mounted volume that carries
/private/preboot.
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
import dada_camera  # noqa: E402
import dada_cellular  # noqa: E402
import dada_charging  # noqa: E402
import rebuild_display_kernel as base  # noqa: E402
from wave76_patch import KERNEL_MARKER, QMUX_SOURCE, QMUX_SOURCE_SHA256, patch_source  # noqa: E402

APFS_SOURCE = Path('bsd/miscfs/apfs/apfs_vfsops.c')
APFS_SHA = 'c01d8dd90b7ee7967976832d2a09dbbb566c9cc6cf3bd9e5d6e79228f0114c16'

APFS_OLD = '\tif (!PE_parse_boot_argn("bb", &bridge, sizeof(bridge)) || bridge != 1 ||\n' \
    '\t    !PE_parse_boot_argn("mpss_probe", &probe, sizeof(probe)) || probe != 5 ||\n' \
    '\t    !am->am_synth || am->am_nsynth != D96_CC_COUNT || am->am_nsynth >= APFS_SYNTH_MAX)\n' \
    '\t\treturn;\n'

APFS_NEW = '''\tif (!PE_parse_boot_argn("bb", &bridge, sizeof(bridge)) || bridge != 1 ||
\t    !PE_parse_boot_argn("mpss_probe", &probe, sizeof(probe)) || probe != 5)
\t\treturn;
\tif (am->am_synth == NULL) {
\t\tloader_log_line("D97c preboot standalone check\\n");
\t\tam->am_synth = kalloc_data(APFS_SYNTH_MAX * sizeof(*am->am_synth), Z_WAITOK | Z_ZERO);
\t\tif (am->am_synth == NULL)
\t\t\treturn;
\t\tam->am_nsynth = 0;
\t}
\tif (am->am_nsynth >= APFS_SYNTH_MAX)
\t\treturn;
'''

JOBS_OLD = '\tam->am_nsynth=D96_CC_COUNT;\n\td97c_preboot(am);\n\tloader_log_line("D96e System CommCenter jobs=4 ro\\n");\n'
JOBS_NEW = '\tam->am_nsynth=D96_CC_COUNT;\n\tloader_log_line("D96e System CommCenter jobs=4 ro\\n");\n'

MOUNT_OLD = '\tapfs_lock(am);\n\td96_system_jobs(am);\n\tapfs_unlock(am);\n'
MOUNT_NEW = '\tapfs_lock(am);\n\td96_system_jobs(am);\n\td97c_preboot(am);\n\tapfs_unlock(am);\n'


def apfs_source(source):
    source = base.replace_once(source, APFS_OLD, APFS_NEW)
    source = base.replace_once(source, JOBS_OLD, JOBS_NEW)
    return base.replace_once(source, MOUNT_OLD, MOUNT_NEW)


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
    with TemporaryDirectory(dir=output.parent, prefix='v97i-prebootfix-') as temp:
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
            (base.MODEM_SOURCE, base.MODEM_SHA, cl.modem_source),
            (Path('bsd/dev/redwood_adsp.c'), dada_charging.ADSP_SHA, adsp_source),
            (Path('bsd/dev/hakios_dada_gauge.c'), dada_charging.GAUGE_SHA,
             lambda source: base.gauge_source(source, True, True)),
            (base.TORCH_SOURCE, base.TORCH_SHA, torch_source),
            (base.EXEC_SOURCE, base.EXEC_SHA, exec_source),
            (Path('bsd/dev/hakios_dada_camera.c'), dada_camera.CAMERA_SHA,
             lambda source: dada_camera.camera_source(source, base.replace_once)),
            (QMUX_SOURCE, QMUX_SOURCE_SHA256, patch_source),
            (APFS_SOURCE, APFS_SHA, apfs_source),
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
        linked = work / 'xnu-prebootfix.unstripped'
        subprocess.run(
            [*linker, '-filelist', link_list, *auxiliary, '-o', linked, *archives],
            cwd=objects, env=environment, check=True,
        )
        stripped = work / 'xnu-prebootfix.macho'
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
            'base_kernel': 'xnu-dada-v97i-commcenter-late',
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
