"""Build the Dada 97i clock-XO kernel with deferred CommCenter binding,
Wave76 NAS translation and resident-run diagnostics.

Base composition matches xnu-dada-v97i-clock-xo.macho:
playback + charging + torch + warsaw + cellular_data + status_bar_layout.
Additions:
  - deferred CommCenter bridge (bblate=1) on top of the cellular modem source
  - Wave76 NAS 0x0033 TLV translation in hakios_bb_qmux.c
  - periodic D96j/D97i snapshot (phase 5) while mpss_keep=1
  - D96f preflight no longer rejects mpss_probe_again=1 (diagnostic override)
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

import dada_camera
import dada_cellular
import dada_charging
import rebuild_display_kernel as base
from wave76_patch import KERNEL_MARKER, QMUX_SOURCE, QMUX_SOURCE_SHA256, patch_source

WAVE76_SRC = HERE.parent / 'dada-wave76-baseband' / 'src' / 'dada_wave76_nas.h'
TORCH_SOURCE = HERE / 'dada_torch.c'


def modem_source(source):
    source = dada_cellular.modem_source(source, base.replace_once)
    source = base.deferred_bridge_source(source)
    source = base.replace_once(source, '|| fake || again || old ||', '|| fake || old ||')
    source = base.replace_once(
        source,
        'uint32_t assign_en = 1U, rails_en = 1U, allow_again = 0U, dadawifi = 0U, dadampss = 0U;',
        'uint32_t assign_en = 1U, rails_en = 1U, allow_again = 1U, dadawifi = 0U, dadampss = 0U;',
    )
    anchor = (
        '\t\t\tif (ctx->d97i.enabled) ctx->d97i.deadline = bounded_deadline - 5000U;\n'
        '\t\t\twhile (__atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) == 0U && !glp->broken) {\n'
        '\t\t\t\tuint64_t now = now_ms();\n'
        '\t\t\t\tbool did_work = false;'
    )
    replacement = (
        '\t\t\tif (ctx->d97i.enabled) ctx->d97i.deadline = bounded_deadline - 5000U;\n'
        '\t\t\tuint64_t last_diag_snap = 0ULL;\n'
        '\t\t\twhile (__atomic_load_n(&mpss_m1_stop_req, __ATOMIC_ACQUIRE) == 0U && !glp->broken) {\n'
        '\t\t\t\tuint64_t now = now_ms();\n'
        '\t\t\t\tif (keep != 0U && ctx->bb_bridge_active && now - last_diag_snap >= 15000ULL) {\n'
        '\t\t\t\t\tlast_diag_snap = now;\n'
        '\t\t\t\t\td97i_status(ctx, 5U);\n'
        '\t\t\t\t\td96j_bridge_snapshot(5U);\n'
        '\t\t\t\t}\n'
        '\t\t\t\tbool did_work = false;'
    )
    return base.replace_once(source, anchor, replacement)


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
    with TemporaryDirectory(dir=output.parent, prefix='v97i-cclate-') as temp:
        work = Path(temp)
        (work / 'dada_wave76_nas.h').write_bytes(WAVE76_SRC.read_bytes())

        def adsp_source(source):
            source = dada_charging.adsp_source(source, base.replace_once, usb_telemetry=True)
            return dada_cellular.rpmh_source(source, base.replace_once)

        def torch_source(_source):
            return '#define DADA_TORCH_DEFAULT_MODE 3u\n' + TORCH_SOURCE.read_text()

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
        linked = work / 'xnu-cclate.unstripped'
        subprocess.run(
            [*linker, '-filelist', link_list, *auxiliary, '-o', linked, *archives],
            cwd=objects, env=environment, check=True,
        )
        stripped = work / 'xnu-cclate.macho'
        subprocess.run(
            [tools / 'strip', '-S', linked, '-o', stripped],
            cwd=objects, env=environment, check=True,
        )
        assembly = objects / 'osfmk/DEVELOPMENT/machine_routines_asm.o'
        data = base.repair_vectors(stripped.read_bytes(), assembly.read_bytes())

        markers = (
            b'boot framebuffer: native stride',
            base.STATUS_BAR_LAYOUT_MARKER,
            b'playback queue %u frames',
            b'dada_cellular_state',
            b'Dada cellular: registered and IPA ready; starting IPv4 data',
            b'Dada MPSS: XO boot clock %s',
            b'Dada CommCenter bridge bound after MPSS READY',
            b'bblate',
            KERNEL_MARKER,
            b'dada battery sample=%u',
            b'torch: dada ready mask=',
            b'OVX9100 %s standby preview:',
            b'D96f rejected inconsistent modem configuration',
        )
        missing = [m for m in markers if m not in data]
        if missing:
            raise ValueError(f'Compiled kernel is missing markers: {missing!r}')
        if data.count(b'|| fake || again || old ||') != 0:
            raise ValueError('D96f again override not applied')
        with output.open('xb') as stream:
            stream.write(data)
        digest = sha256(data).hexdigest()
        output.with_suffix(output.suffix + '.json').write_text(json.dumps({
            'kernel_sha256': digest,
            'kernel_size': len(data),
            'base_kernel_sha256': base.BASE_KERNEL_SHA,
            'qmux_source_sha256': QMUX_SOURCE_SHA256,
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
