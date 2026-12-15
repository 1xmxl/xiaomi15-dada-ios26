"""Build the dada scanout kernel from the existing arm64e XNU objects."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory


BASELINE = '9557138e2620f22fa9fc155172fea2f6066225c3943c292cbca6272d672250ac'
KERNEL = 'mach.development.bcm2837'
SOURCES = {
    Path('iokit/Kernel/MiniIOMobileFramebuffer.cpp'): 'iokit/DEVELOPMENT/MiniIOMobileFramebuffer.cpo',
    Path('bsd/dev/hakios_dada_dpu.c'): 'bsd/DEVELOPMENT/hakios_dada_dpu.o',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path, help='Mounted Linux build workspace')
    parser.add_argument('project', type=Path, help='Mounted iOS 26 project')
    parser.add_argument('destination', type=Path)
    parser.add_argument('--sparse-recording', action='store_true')
    parser.add_argument('--gpu-submit', action='store_true')
    parser.add_argument('--gpu-bandwidth', action='store_true')
    parser.add_argument('--gpu-wait', action='store_true')
    parser.add_argument('--touch-vsync-trace', action='store_true')
    parser.add_argument('--interaction-cpu-trace', action='store_true')
    parser.add_argument('--scanout-gpu-timeout-guard', action='store_true')
    parser.add_argument('--scanout-copy-audit', action='store_true')
    parser.add_argument('--scanout-cache-batch', action='store_true')
    parser.add_argument('--scanout-step-timing', action='store_true')
    parser.add_argument('--scanout-idle-probe', action='store_true')
    parser.add_argument('--gpu-completion-page', action='store_true')
    parser.add_argument('--governor-policy', action='store_true')
    parser.add_argument('--work-interval-observation', action='store_true')
    parser.add_argument('--cpu-fast-ramp', action='store_true')
    parser.add_argument('--k90-gpu-release', action='store_true')
    parser.add_argument('--gpu-kept-age-guard', action='store_true')
    parser.add_argument('--gpu-kept-best-fit', action='store_true')
    parser.add_argument('--gpu-map-segments', action='store_true')
    parser.add_argument('--gpu-expiry-unlock', action='store_true')
    parser.add_argument('--k90-gpu-governor', action='store_true')
    parser.add_argument('--gpu-shutdown-fence', action='store_true')
    parser.add_argument('--dada-rpmh-init', action='store_true')
    parser.add_argument('--k90-gpu-va-reclaim', action='store_true')
    parser.add_argument('--k90-cpu-touch-wake', action='store_true')
    args = parser.parse_args()
    if args.scanout_idle_probe and not (args.scanout_copy_audit and args.sparse_recording):
        parser.error('--scanout-idle-probe needs the display audit source layout')
    if args.scanout_copy_audit and not args.scanout_gpu_timeout_guard:
        parser.error('--scanout-copy-audit needs --scanout-gpu-timeout-guard')
    if args.scanout_step_timing and not args.scanout_cache_batch:
        parser.error('--scanout-step-timing needs the cache batching patch')
    if args.interaction_cpu_trace and not args.touch_vsync_trace:
        parser.error('--interaction-cpu-trace needs --touch-vsync-trace')
    if args.scanout_gpu_timeout_guard and not args.touch_vsync_trace:
        parser.error('--scanout-gpu-timeout-guard needs --touch-vsync-trace')
    if args.cpu_fast_ramp and not args.governor_policy:
        parser.error('--cpu-fast-ramp requires --governor-policy')
    if args.work_interval_observation and (
        not args.governor_policy or args.cpu_fast_ramp or args.k90_cpu_touch_wake or args.k90_gpu_governor
    ):
        parser.error('--work-interval-observation needs the stock dynamic governor source layout')
    if args.k90_gpu_governor and not args.governor_policy:
        parser.error('--k90-gpu-governor requires --governor-policy')
    if args.k90_cpu_touch_wake and (not args.governor_policy or args.cpu_fast_ramp or args.k90_gpu_governor or args.touch_vsync_trace):
        parser.error('--k90-cpu-touch-wake needs --governor-policy and a separate touch/governor comparison')
    if args.gpu_expiry_unlock and (not args.gpu_kept_age_guard or args.gpu_map_segments):
        parser.error('--gpu-expiry-unlock needs the age guard and an isolated buffer test')
    if args.gpu_map_segments and not args.gpu_kept_age_guard:
        parser.error('--gpu-map-segments needs the GPU buffer diagnostics source layout')
    if args.gpu_kept_age_guard and not args.k90_gpu_release:
        parser.error('--gpu-kept-age-guard needs --k90-gpu-release')
    if args.k90_gpu_va_reclaim and not args.k90_gpu_release:
        parser.error('--k90-gpu-va-reclaim requires --k90-gpu-release')
    if args.gpu_kept_best_fit and args.gpu_kept_age_guard:
        parser.error('Compare best-fit and the age guard in separate builds because both change the selection loop')
    base = args.work.resolve()
    source = base / 'sources/xnu-dada'
    objects = source / 'BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
    tools = base / 'sources/hakios-linux/base/xnu-deps/host/bin'
    toolchain = base / 'toolchain'
    if sha256((objects / KERNEL).read_bytes()).hexdigest() != BASELINE:
        raise ValueError('The linked arm64e kernel does not match the measured baseline')
    env = os.environ | {'PATH': f'{base}/kernel-tool-bin:{tools}:{toolchain}/bin:' + os.environ['PATH']}
    flags = shlex.split((objects / '.LDFLAGS').read_text().rstrip('\0\n'))
    flags[0] = str(tools / flags[0])
    archives = shlex.split((objects / f'{KERNEL}.link' / f'{KERNEL}.linkarchives').read_text())
    extra_objects = [objects / f'{name}.o' for name in ('lastkerneldataconst', 'lastkernelconstructor', 'nonlto', 'version')]
    sources = SOURCES.copy()
    patches = ['xnu-dada-parallel-scanout.patch', 'xnu-dada-scanout-timeout.patch', 'xnu-dada-scanout-latch.patch']
    if args.scanout_cache_batch:
        patches.append('xnu-dada-scanout-cache-batch.patch')
    if args.scanout_step_timing:
        patches.append('xnu-dada-scanout-step-timing.patch')
    if args.sparse_recording:
        patches.append('xnu-dada-sparse-recording.patch')
    if args.gpu_submit:
        sources[Path('iokit/Kernel/RedwoodGPU.cpp')] = 'iokit/DEVELOPMENT/RedwoodGPU.cpo'
        patches.append('xnu-dada-gpu-submit-inline.patch')
    if args.k90_gpu_release:
        sources[Path('iokit/Kernel/RedwoodGPU.cpp')] = 'iokit/DEVELOPMENT/RedwoodGPU.cpo'
        patches.append('xnu-dada-k90-gpu-release.patch')
    if args.gpu_kept_age_guard:
        patches.append('xnu-dada-gpu-kept-age.patch')
    if args.gpu_expiry_unlock:
        patches.append('xnu-dada-gpu-expiry-unlock.patch')
    if args.gpu_map_segments:
        patches.append('xnu-dada-gpu-map-segments.patch')
    if args.k90_gpu_va_reclaim:
        patches.append('xnu-dada-k90-gpu-va-reclaim.patch')
    if args.gpu_kept_best_fit:
        sources[Path('iokit/Kernel/RedwoodGPU.cpp')] = 'iokit/DEVELOPMENT/RedwoodGPU.cpo'
        patches.append('xnu-dada-gpu-kept-best-fit.patch')
    if args.gpu_wait:
        sources[Path('iokit/Kernel/RedwoodGPU.cpp')] = 'iokit/DEVELOPMENT/RedwoodGPU.cpo'
        patches.append('xnu-dada-gpu-wait-precision.patch')
    if args.governor_policy:
        sources[Path('bsd/dev/hakios_dada_cpu.c')] = 'bsd/DEVELOPMENT/hakios_dada_cpu.o'
        patches.append('xnu-dada-governor-policy.patch')
    if args.work_interval_observation:
        sources[Path('osfmk/kern/work_interval.c')] = 'osfmk/DEVELOPMENT/work_interval.o'
        patches.append('xnu-dada-work-interval-observation.patch')
    if args.k90_gpu_governor:
        patches.append('xnu-dada-k90-gpu-governor.patch')
    if args.cpu_fast_ramp:
        patches.append('xnu-dada-cpu-fast-ramp.patch')
    if args.gpu_completion_page:
        sources[Path('bsd/dev/hakios_dada_gpu.c')] = 'bsd/DEVELOPMENT/hakios_dada_gpu.o'
        patches.append('xnu-dada-gpu-completion-page.patch')
    if args.touch_vsync_trace:
        sources[Path('bsd/dev/redwood_input.c')] = 'bsd/DEVELOPMENT/redwood_input.o'
        patches.append('xnu-dada-touch-vsync-trace.patch')
    if args.interaction_cpu_trace:
        sources[Path('bsd/dev/hakios_cputop.c')] = 'bsd/DEVELOPMENT/hakios_cputop.o'
        patches.append('xnu-dada-interaction-cpu-trace.patch')
    if args.scanout_gpu_timeout_guard:
        patches.append('xnu-dada-scanout-gpu-timeout-guard.patch')
    if args.scanout_copy_audit:
        patches.append('xnu-dada-scanout-copy-audit.patch')
    if args.scanout_idle_probe:
        patches.append('xnu-dada-scanout-idle-probe.patch')
    if args.gpu_bandwidth:
        sources[Path('bsd/dev/hakios_dada_gpu.c')] = 'bsd/DEVELOPMENT/hakios_dada_gpu.o'
        patches.append('xnu-dada-gpu-bandwidth-floor.patch')
    if args.gpu_shutdown_fence:
        sources[Path('bsd/dev/hakios_dada_gpu.c')] = 'bsd/DEVELOPMENT/hakios_dada_gpu.o'
        sources[Path('bsd/dev/redwood_adreno.c')] = 'bsd/DEVELOPMENT/redwood_adreno.o'
        patches.append('xnu-dada-gpu-shutdown-fence.patch')
    if args.dada_rpmh_init:
        sources[Path('bsd/dev/redwood_adsp.c')] = 'bsd/DEVELOPMENT/redwood_adsp.o'
        patches.append('xnu-dada-rpmh-init.patch')
    if args.k90_cpu_touch_wake:
        sources[Path('bsd/dev/redwood_input.c')] = 'bsd/DEVELOPMENT/redwood_input.o'
        patches.append('xnu-dada-k90-cpu-touch-wake.patch')
    with TemporaryDirectory(prefix='dada-panel-') as temporary:
        work = Path(temporary)
        for relative in sources:
            destination = work / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes((source / relative).read_bytes())
        for patch_name in patches:
            subprocess.run(['git', 'apply', args.project.resolve() / 'build' / patch_name], cwd=work, check=True)
        members = (objects / 'link.filelist').read_text().splitlines()
        for relative, obj_name in sources.items():
            old_object = objects / obj_name
            recipe_text = old_object.with_suffix(old_object.suffix + '.json').read_text()
            recipe, _ = json.JSONDecoder().raw_decode(recipe_text)
            replacement = work / old_object.name
            command = recipe['arguments']
            command[command.index(str(source / relative))] = str(work / relative)
            command[command.index('-o') + 1] = str(replacement)
            command.extend(('-iquote', str((source / relative).parent)))
            for flag, suffix in (('-MF', '.d'), ('-MJ', '.json')):
                if flag in command:
                    command[command.index(flag) + 1] = str(replacement.with_suffix(suffix))
            subprocess.run(command, cwd=recipe['directory'], env=env, check=True)
            assert members.count(str(old_object)) == 1
            members[members.index(str(old_object))] = str(replacement)

        link_list = work / 'link.filelist'
        link_list.write_text('\n'.join(members) + '\n')
        raw, stripped = work / 'unstripped', work / 'stripped'
        subprocess.run([*flags, '-filelist', link_list, *extra_objects, '-o', raw, *archives], cwd=objects, env=env, check=True)
        strip = toolchain / 'darwin/bin/arm64-apple-darwin20.0.0-strip'
        subprocess.run([strip, '-S', raw, '-o', stripped], env=env, check=True)
        blob = stripped.read_bytes()
        assert all(needle in blob for needle in (b'fb_scanout_parallel\0', b'buffers still held', b'dadascan_latch_stride\0'))
        if args.scanout_cache_batch:
            assert b'fb_scanout_cache_batch\0' in blob
        if args.scanout_step_timing:
            assert b'fb_scanout_timing_stride\0' in blob
        if args.work_interval_observation:
            assert b'dadacpu_work_interval_trace\0' in blob
        if args.sparse_recording:
            assert b'rec_interval_ms\0' in blob
        if args.gpu_submit:
            assert b'gpu_submit_inline\0' in blob
        if args.k90_gpu_release:
            assert b'gpu_defer_release\0' in blob and b'gpu_compositor_pool_256\0' in blob
        if args.gpu_kept_age_guard:
            assert b'gpu_kept_age_guard\0' in blob
        if args.gpu_kept_best_fit:
            assert b'gpu_kept_best_fit\0' in blob
        if args.gpu_map_segments:
            assert b'gpu_map_segments\0' in blob
        if args.gpu_expiry_unlock:
            assert b'gpu_kept_expiry_outside_lock\0' in blob
        if args.gpu_wait:
            assert b'gpu_wait_precision\0' in blob
        if args.governor_policy:
            assert b'dadacpu_dynamic\0' in blob and b'dadagpu_dynamic\0' in blob
        if args.cpu_fast_ramp:
            assert b'dadacpu_fast_ramp\0' in blob
        if args.gpu_completion_page:
            assert b'dadagpu_fence_uncached\0' in blob
        if args.touch_vsync_trace:
            assert b'fb_vsync_trace\0' in blob and b'touch_boost_injected\0' in blob
        if args.interaction_cpu_trace:
            assert b'cputop_interaction\0' in blob
        if args.scanout_gpu_timeout_guard:
            assert b'fb_hold_on_gpu_timeout\0' in blob
        if args.scanout_copy_audit:
            assert b'fb_copy_audit_stride\0' in blob
        if args.scanout_idle_probe:
            assert b'fb_probe_idle_flip\0' in blob
        if args.gpu_bandwidth:
            assert b'dadagpu_bus_floor\0' in blob
        args.destination.write_bytes(blob)
        print(f'{sha256(blob).hexdigest()}  {args.destination.name}')


if __name__ == '__main__':
    main()
