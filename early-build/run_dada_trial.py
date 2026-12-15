"""Temporarily boot a verified dada payload and collect the loader's logs."""
import argparse
from hashlib import file_digest
from pathlib import Path
import subprocess
import sys
import time
from monitor_dada_boot import main as monitor


def cmd(exe, *args, timeout=15, check=True):
    p = subprocess.run([str(exe), *map(str, args)], capture_output=True, timeout=timeout)
    output = (p.stdout + p.stderr).decode('utf-8', 'replace')
    if check and p.returncode:
        raise RuntimeError(output)
    return output


def wait_for(exe, serial, seconds):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        entries = cmd(exe, 'devices', timeout=8).splitlines()
        if any(row.split()[:1] == [serial] for row in entries):
            return
        time.sleep(2)
    raise TimeoutError(f'{serial} did not enumerate')


def wait_for_transport(adb, fastboot, serial, seconds):
    deadline = time.monotonic() + seconds
    observed = 'no USB transport'
    while time.monotonic() < deadline:
        entries = cmd(fastboot, 'devices', timeout=8).splitlines()
        for row in entries:
            fields = row.split()
            if fields[:1] == [serial]:
                return
            if fields[:1] == ['xnuloader']:
                observed = 'resident loader still running or status unavailable'
                try:
                    info = cmd(fastboot, '-s', 'xnuloader', 'getvar', 'result', timeout=8)
                except (RuntimeError, subprocess.TimeoutExpired):
                    continue
                for line in info.splitlines():
                    status = line.split()
                    if len(status) >= 2 and status[0] == 'result:' and status[1] != 'running':
                        return
        for row in cmd(adb, 'devices', timeout=8).splitlines():
            fields = row.split()
            if len(fields) >= 2 and fields[0] == serial:
                observed = f'Android ADB state {fields[1]}'
                if fields[1] == 'device':
                    return
        time.sleep(2)
    raise TimeoutError(f'{serial}: {observed}')


def has_device(exe, serial):
    return any(row.split()[:1] == [serial] for row in cmd(exe, 'devices', timeout=8).splitlines())


def check_factory_product(fastboot, serial):
    result = cmd(fastboot, '-s', serial, 'getvar', 'product')
    if not any(line.split() == ['product:', 'dada'] for line in result.splitlines()):
        raise RuntimeError('Connected factory Fastboot device is not Xiaomi 15 (dada)')


def wait_for_android(adb, serial, seconds=140, recover_fastboot=None):
    deadline = time.monotonic() + seconds
    rebooted_factory = False
    observed = 'no USB transport'
    while time.monotonic() < deadline:
        try:
            states = [line.split()[1] for line in cmd(adb, 'devices', timeout=8).splitlines()
                      if line.split()[:1] == [serial] and len(line.split()) >= 2]
            if states:
                observed = f'ADB {states[0]}'
            if states == ['device']:
                product = cmd(adb, '-s', serial, 'shell', 'getprop', 'ro.product.device', check=False).strip()
                complete = cmd(adb, '-s', serial, 'shell', 'getprop', 'sys.boot_completed', check=False).strip()
                if product == 'dada' and complete == '1':
                    return
                observed = f'ADB {product or "unknown product"}, boot_completed={complete or "missing"}'
            elif recover_fastboot is not None and has_device(recover_fastboot, serial):
                observed = 'factory Fastboot'
                if not rebooted_factory:
                    check_factory_product(recover_fastboot, serial)
                    cmd(recover_fastboot, '-s', serial, 'reboot')
                    rebooted_factory = True
                    print('Factory Fastboot detected during Android return; retried normal reboot', flush=True)
        except subprocess.TimeoutExpired:
            observed = 'USB status query timed out'
        time.sleep(2)
    raise TimeoutError(f'Xiaomi 15 did not complete Android boot ({observed})')


def reboot_loader_to_android(fastboot):
    result = cmd(fastboot, '-s', 'xnuloader', 'getvar', 'result', timeout=8)
    states = [line.split()[1] for line in result.splitlines()
              if line.startswith('result:') and len(line.split()) >= 2]
    if len(states) != 1 or states[0] not in ('idle', 'staged', 'returned'):
        raise RuntimeError('Resident loader has no verified idle or returned state')
    cmd(fastboot, '-s', 'xnuloader', 'oem', 'reboot')


def enter_factory_via_android(adb, fastboot, serial, reset_factory=False):
    returned_from_loader = False
    if has_device(fastboot, 'xnuloader'):
        reboot_loader_to_android(fastboot)
        returned_from_loader = True
    elif has_device(fastboot, serial):
        check_factory_product(fastboot, serial)
        if not reset_factory:
            return
        cmd(fastboot, '-s', serial, 'reboot')
    wait_for_android(adb, serial, recover_fastboot=fastboot if returned_from_loader else None)
    if reset_factory:
        # Mirror the settling time used by the earlier cold GPU controls.
        time.sleep(18)
        try:
            battery = cmd(adb, '-s', serial, 'shell', 'dumpsys', 'battery', timeout=5, check=False)
        except subprocess.TimeoutExpired:
            battery = ''
        fields = dict(map(str.strip, line.split(':', 1)) for line in battery.splitlines() if ':' in line)
        level, temperature = fields.get('level', ''), fields.get('temperature', '')
        if level.isdecimal() and temperature.lstrip('-').isdecimal():
            print(f'Android before Fastboot: battery={level}% battery_temp={int(temperature) / 10:.1f}C', flush=True)
    cmd(adb, '-s', serial, 'reboot', 'bootloader')
    wait_for(fastboot, serial, 75)
    check_factory_product(fastboot, serial)


def verify(path, expected):
    with path.open('rb') as file:
        if file_digest(file, 'sha256').hexdigest() != expected:
            raise ValueError(f'SHA-256 mismatch for {path.name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('adb', type=Path)
    parser.add_argument('fastboot', type=Path)
    parser.add_argument('serial')
    parser.add_argument('image', type=Path)
    parser.add_argument('payload', type=Path)
    parser.add_argument('payload_sha256')
    parser.add_argument('log_prefix', type=Path)
    parser.add_argument('--seconds', type=int, default=155)
    parser.add_argument('--wait-device', type=int, default=0,
                        help='Seconds to wait for idle loader, factory Fastboot or authorized Android ADB')
    screenshots = parser.add_mutually_exclusive_group()
    screenshots.add_argument('--final-snapshot-only', action='store_true')
    screenshots.add_argument('--logs-only', action='store_true',
                             help='Skip loader screenshots while collecting live and final logs')
    parser.add_argument('--latest-log', action='store_true')
    parser.add_argument('--require-clean', action='store_true')
    parser.add_argument('--cold-android-cycle', action='store_true',
                        help='Restart through complete Android boot before the temporary loader')
    parser.add_argument('--return-factory-fastboot', action='store_true',
                        help='On normal return, use Android ADB to return to factory Fastboot')
    parser.add_argument('--require-checkpoints', action='store_true')
    capture = parser.add_mutually_exclusive_group()
    capture.add_argument('--recording', action='store_true')
    capture.add_argument('--shader-export', action='store_true')
    capture.add_argument('--render-trace', action='store_true')
    parser.add_argument('--require-capture', action='store_true')
    parser.add_argument('--require-pipeline-journal', action='store_true',
                        help='Require PID-matched pipeline records and their aligned UI windows')
    parser.add_argument('--require-pipeline-descriptors', action='store_true')
    parser.add_argument('--repeat-search', action='store_true')
    parser.add_argument('--shader-store', type=Path)
    parser.add_argument('--shader-identity', type=Path)
    parser.add_argument('--require-shader-import', type=int)
    parser.add_argument('--interaction-checkpoints', action='store_true',
                        help='Retain all marked UI actions and the hardware suite milestones')
    parser.add_argument('--desktop-checkpoint', action='store_true')
    parser.add_argument('--sustained-checkpoints', action='store_true')
    parser.add_argument('--checkpoint-marker', action='append', default=[])
    parser.add_argument('--checkpoint-prefix', action='append', default=[])
    args = parser.parse_args()
    if bool(args.shader_store) != bool(args.shader_identity) or (args.shader_store and not args.shader_export):
        parser.error('--shader-store and --shader-identity require --shader-export')
    if args.require_shader_import is not None and (not args.shader_store or args.require_shader_import <= 0):
        parser.error('--require-shader-import needs a positive entry count and --shader-store')
    if args.require_capture and not (args.recording or args.shader_export or args.render_trace):
        parser.error('--require-capture needs --recording, --shader-export or --render-trace')
    if args.require_pipeline_descriptors and not args.require_pipeline_journal:
        parser.error('--require-pipeline-descriptors needs --require-pipeline-journal')
    if args.require_pipeline_journal:
        if not args.render_trace:
            parser.error('--require-pipeline-journal needs --render-trace')
        sys.path.insert(0, str(Path(__file__).resolve().parent / 'native-mesh'))
        from summarize_pipeline_journal import ACTIONS, SEARCH_ACTIONS
        actions = SEARCH_ACTIONS if args.repeat_search else ACTIONS
        args.checkpoint_marker.extend(f'UI_{action}_END' for action in actions)
    if args.interaction_checkpoints:
        sys.path.insert(0, str(Path(__file__).resolve().parent / 'native-mesh'))
        from interaction_replay import GESTURES, SEARCH_REPEATS
        gestures = (*GESTURES, *SEARCH_REPEATS) if args.repeat_search else GESTURES
        args.checkpoint_marker = list(dict.fromkeys((
            *args.checkpoint_marker, *(f'UI_{gesture.name}_END' for gesture in gestures), 'UI_REPLAY_COMPLETE',
            'CPU_REPLAY_END', 'STREAM_END',
        )))
        args.checkpoint_prefix = list(dict.fromkeys((
            *args.checkpoint_prefix, 'MESH_STRESS_SCENE', 'MESH_STRESS_END', 'GPU_COPY_PASS', 'GPU_COMPUTE_PASS',
        )))
    # A long foreground run can rotate its initial phase markers out of the final log.
    if 'MESH_STRESS_SCENE' in args.checkpoint_prefix:
        args.checkpoint_prefix = list(dict.fromkeys((
            *args.checkpoint_prefix, *(f'MESH_STRESS_PHASE phase={n}' for n in range(1, 5)),
        )))
    if args.require_checkpoints and not (args.checkpoint_marker or args.checkpoint_prefix):
        parser.error('--require-checkpoints needs marker or prefix criteria')

    verify(args.image, 'f83fc0765fa5ae2fc3789e95efcaa1f8083aff47caa3486b395f34c30596903b')
    verify(args.payload, args.payload_sha256)
    if args.wait_device:
        wait_for_transport(args.adb, args.fastboot, args.serial, args.wait_device)
    if args.cold_android_cycle:
        enter_factory_via_android(args.adb, args.fastboot, args.serial, reset_factory=True)
    entries = cmd(args.fastboot, 'devices').splitlines()
    if not any(row.split()[:1] == ['xnuloader'] for row in entries):
        if not any(row.split()[:1] == [args.serial] for row in entries):
            product = cmd(args.adb, '-s', args.serial, 'shell', 'getprop', 'ro.product.device').strip()
            if product != 'dada':
                raise RuntimeError(f'Expected dada, got {product!r}')
            cmd(args.adb, '-s', args.serial, 'reboot', 'bootloader')
        wait_for(args.fastboot, args.serial, 50)
        check_factory_product(args.fastboot, args.serial)
        print(cmd(args.fastboot, '-s', args.serial, 'boot', args.image), flush=True)
        wait_for(args.fastboot, 'xnuloader', 75)
    stage_timeout = max(18, 5 + args.payload.stat().st_size // (2 * 1024 * 1024))
    print(cmd(args.fastboot, '-s', 'xnuloader', 'stage', args.payload, timeout=stage_timeout), flush=True)
    print(cmd(args.fastboot, '-s', 'xnuloader', 'oem', 'run'), flush=True)
    sys.argv = [sys.argv[0], str(args.fastboot), str(args.log_prefix), '--seconds', str(args.seconds),
                '--android-adb', str(args.adb), '--android-serial', args.serial]
    if not args.logs_only:
        sys.argv.append('--final-snapshot' if args.final_snapshot_only else '--snapshot')
    if args.latest_log:
        sys.argv.append('--latest-log')
    if args.require_clean:
        sys.argv.append('--require-clean')
    if args.require_checkpoints:
        sys.argv.append('--require-checkpoints')
    if args.recording:
        sys.argv.append('--recording')
    if args.shader_export:
        sys.argv.append('--shader-export')
    if args.render_trace:
        sys.argv.append('--render-trace')
    if args.require_capture:
        sys.argv.append('--require-capture')
    if args.require_pipeline_journal:
        sys.argv.append('--require-pipeline-journal')
    if args.require_pipeline_descriptors:
        sys.argv.append('--require-pipeline-descriptors')
    if args.repeat_search:
        sys.argv.append('--repeat-search')
    if args.shader_store:
        sys.argv.extend(['--shader-store', str(args.shader_store), '--shader-identity', str(args.shader_identity)])
    if args.require_shader_import is not None:
        sys.argv.extend(['--require-shader-import', str(args.require_shader_import)])
    if args.desktop_checkpoint:
        sys.argv.append('--desktop-checkpoint')
    if args.sustained_checkpoints:
        sys.argv.append('--sustained-checkpoints')
    for marker in args.checkpoint_marker:
        sys.argv.extend(['--checkpoint-marker', marker])
    for prefix in args.checkpoint_prefix:
        sys.argv.extend(['--checkpoint-prefix', prefix])
    monitor()
    if args.return_factory_fastboot:
        enter_factory_via_android(args.adb, args.fastboot, args.serial)
        print('Verified factory Fastboot for Xiaomi 15 (dada)', flush=True)


if __name__ == '__main__':
    sys.stdout.reconfigure(errors='backslashreplace')
    main()

