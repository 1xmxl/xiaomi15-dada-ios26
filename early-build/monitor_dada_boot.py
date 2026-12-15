"""Capture resident-loader logs and optional screen snapshots in Windows."""
import argparse
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time
import zlib

from foreground_log_markers import restore_foreground_markers


def fastboot(exe, *args, timeout=12):
    proc = subprocess.run([str(exe), '-s', 'xnuloader', *map(str, args)],
                          capture_output=True, timeout=timeout)
    output = (proc.stdout + proc.stderr).decode('utf-8', 'replace')
    failed = bool(re.search(r'\bFAILED\s*\(', output))
    return proc.returncode or int(failed), output


def png(raw, output, width, height, stride):
    pixels = raw.read_bytes()
    if width <= 0 or height <= 0 or stride < width * 4 or len(pixels) != height * stride:
        raise ValueError('unexpected framebuffer size')
    rows = bytearray()
    for y in range(height):
        source = pixels[y * stride:y * stride + width * 4]
        rgb = bytearray(width * 3)
        rgb[::3], rgb[1::3], rgb[2::3] = source[2::4], source[1::4], source[::4]
        rows.append(0)
        rows.extend(rgb)

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))

    output.write_bytes(
        b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) +
        chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b'')
    )
    raw.unlink()


def screenshot(fastboot_exe, output):
    code, geometry = fastboot(fastboot_exe, 'getvar', 'screen')
    size = re.search(r'^screen: (\d+) (\d+) (\d+)', geometry, re.M)
    if code or not size or fastboot(fastboot_exe, 'oem', 'screenshot')[0]:
        return False
    temporary = output.with_suffix('.raw.part')
    try:
        if fastboot(fastboot_exe, 'get_staged', temporary, timeout=25)[0]:
            return False
        png(temporary, output, *map(int, size.groups()))
        return True
    finally:
        temporary.unlink(missing_ok=True)


def collect_log(fastboot_exe, output):
    temporary = output.with_suffix('.log.part')
    try:
        code, _ = fastboot(fastboot_exe, 'get_staged', temporary, timeout=18)
        if code or not temporary.is_file() or not temporary.stat().st_size:
            return False
        temporary.replace(output)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def collect_capture(fastboot_exe, output, shader_export=False):
    if fastboot(fastboot_exe, 'oem', 'recording')[0]:
        return False
    temporary = output.with_suffix('.raw.part')
    try:
        code, _ = fastboot(fastboot_exe, 'get_staged', temporary, timeout=120 if shader_export else 45)
        if code or not temporary.is_file():
            return False
        size = temporary.stat().st_size
        if size < 32:
            return False
        with temporary.open('rb') as data:
            if shader_export:
                magic, length, reserved = struct.unpack('<8sII', data.read(16))
                if magic != b'SHEXR001' or reserved or size != length + 16 or size > 128 * 1024 * 1024:
                    return False
            elif data.read(8) != b'RWREC003':
                return False
        temporary.replace(output)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def save_checkpoints(file, log, markers, prefixes):
    if not markers and not prefixes:
        return
    lines = log.replace(b'\0', b'\n').splitlines()
    foreground = {}
    if any(key.startswith(b'mesh_stress_') for key in prefixes):
        restored = restore_foreground_markers(log.replace(b'\0', b'\n'))
        foreground = restored.splitlines()
    for marker in set(lines).intersection(markers):
        shutil.copyfile(file, markers.pop(marker))
    for marker, target in tuple(prefixes.items()):
        if marker.startswith(b'mesh_stress_'):
            phase_lines = foreground
        else:
            phase_lines = lines
        # A serial write from another CPU can precede the capture footer on its line.
        if marker == b'dgpu: switch trace complete count=':
            found = any(marker in line.lower() for line in phase_lines)
        else:
            found = any(line.lstrip().lower().startswith(marker) for line in phase_lines)
        if found:
            if marker.startswith(b'mesh_stress_') and foreground != lines:
                target.write_bytes(restored)
            else:
                shutil.copyfile(file, target)
            del prefixes[marker]


def android_enumerated(adb, serial):
    try:
        result = subprocess.run([str(adb), '-s', serial, 'get-state'],
                                capture_output=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == b'device'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fastboot', type=Path)
    parser.add_argument('prefix', type=Path)
    parser.add_argument('--seconds', type=int, default=170)
    parser.add_argument('--snapshot', action='store_true')
    parser.add_argument('--final-snapshot', action='store_true')
    capture = parser.add_mutually_exclusive_group()
    capture.add_argument('--recording', action='store_true')
    capture.add_argument('--shader-export', action='store_true')
    capture.add_argument('--render-trace', action='store_true')
    parser.add_argument('--require-capture', action='store_true',
                        help='Fail if the selected recording or export is missing')
    parser.add_argument('--require-pipeline-journal', action='store_true',
                        help='Require PID-matched pipeline records and their aligned UI windows')
    parser.add_argument('--require-pipeline-descriptors', action='store_true')
    parser.add_argument('--repeat-search', action='store_true', help='Validate additional marked search cycles')
    parser.add_argument('--shader-store', type=Path, help='Register the collected shader snapshot after verification')
    parser.add_argument('--shader-identity', type=Path, help='Exact image identity for automatic shader reuse')
    parser.add_argument('--require-shader-import', type=int,
                        help='Require a complete var.pack import before publishing its refreshed export')
    parser.add_argument('--latest-log', action='store_true')
    parser.add_argument('--android-adb', type=Path, help='Detect a verified return to Android before final log collection')
    parser.add_argument('--android-serial', help='Android ADB serial paired with --android-adb')
    parser.add_argument('--require-checkpoints', action='store_true',
                        help='Require all explicitly requested log checkpoints')
    parser.add_argument('--require-clean', action='store_true',
                        help='Return failure after saving any final kernel panic log')
    parser.add_argument('--desktop-checkpoint', action='store_true')
    parser.add_argument('--sustained-checkpoints', action='store_true')
    parser.add_argument('--checkpoint-marker', action='append', default=[],
                        help='Save the first live log containing this hello_dyn marker. May be repeated.')
    parser.add_argument('--checkpoint-prefix', action='append', default=[],
                        help='Save the first live log containing a line that starts with this literal prefix.')
    args = parser.parse_args()
    if bool(args.android_adb) != bool(args.android_serial):
        parser.error('--android-adb and --android-serial must be supplied together')
    if bool(args.shader_store) != bool(args.shader_identity) or (args.shader_store and not args.shader_export):
        parser.error('--shader-store and --shader-identity must be supplied together with --shader-export')
    if args.require_shader_import is not None and (not args.shader_store or args.require_shader_import <= 0):
        parser.error('--require-shader-import needs a positive entry count and --shader-store')
    if args.require_capture and not (args.recording or args.shader_export or args.render_trace):
        parser.error('--require-capture needs --recording, --shader-export or --render-trace')
    if args.require_pipeline_descriptors and not args.require_pipeline_journal:
        parser.error('--require-pipeline-descriptors needs --require-pipeline-journal')
    if args.render_trace:
        sys.path.insert(0, str(Path(__file__).resolve().parent / 'native-mesh'))
        from summarize_render_trace import read_trace_bundle, verify_boot_snapshot
    if args.require_pipeline_journal:
        if not args.render_trace:
            parser.error('--require-pipeline-journal needs --render-trace')
        from summarize_pipeline_journal import ACTIONS, SEARCH_ACTIONS, write_report
        journal_actions = SEARCH_ACTIONS if args.repeat_search else ACTIONS
        journal_markers = [f'UI_{action}_END' for action in journal_actions]
        args.checkpoint_marker = list(dict.fromkeys([*args.checkpoint_marker, *journal_markers]))
    if args.require_checkpoints and not (args.checkpoint_marker or args.checkpoint_prefix):
        parser.error('--require-checkpoints needs marker or prefix criteria')
    if args.shader_store:
        sys.path.insert(0, str(Path(__file__).resolve().parent / 'native-mesh'))
        from shader_cache_pack import identity_key, publish_export, read_identity
        shader_tag = f'dada_shader_build={identity_key(read_identity(args.shader_identity))}'.encode('ascii')
    prefix = args.prefix
    started = time.monotonic()
    snapshot_times = [35, 70, 105, 140, 175] if args.snapshot else []
    desktop_log = prefix.with_name(prefix.name + '-desktop.log')
    desktop_captured = False
    checkpoints = {}
    for name in args.checkpoint_marker:
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
            parser.error(f'invalid checkpoint marker: {name!r}')
        suffix = 'checkpoint' if len(args.checkpoint_marker) == 1 else f'checkpoint-{name.lower()}'
        checkpoints[f'argv[1] = {name}'.encode()] = prefix.with_name(f'{prefix.name}-{suffix}.log')
    journal_paths = []
    if args.require_pipeline_journal:
        journal_paths = [checkpoints[f'argv[1] = {name}'.encode()] for name in journal_markers]
    phase_checkpoints = {}
    render_snapshot = prefix.with_name(prefix.name + '-checkpoint-frame_trace_ready.log')
    if args.render_trace:
        phase_checkpoints[b'frame_trace_ready bytes='] = render_snapshot
    for name in args.checkpoint_prefix:
        if not re.fullmatch(r'[a-zA-Z0-9_.=:-]+(?: [a-zA-Z0-9_.=:-]+)*', name):
            parser.error(f'invalid checkpoint prefix: {name!r}')
        suffix = re.sub(r'[:. =]+', '-', name.lower()).rstrip('-')
        phase_checkpoints[name.lower().encode()] = prefix.with_name(f'{prefix.name}-checkpoint-{suffix}.log')
    sustained_saved = set()
    with prefix.with_name(prefix.name + '-monitor.txt').open('a', encoding='utf-8') as report:
        while (elapsed := time.monotonic() - started) < args.seconds:
            try:
                code, info = fastboot(args.fastboot, 'getvar', 'result', timeout=8)
                match = re.search(r'^result:[ \t]*([^\r\n]*)', info, flags=re.M)
                if code == 0 and match:
                    state = match.group(1).strip()
                    line = f'{elapsed:.0f}s {state or "result unavailable"}'
                    print(line, flush=True)
                    print(line, file=report, flush=True)
                    if state and not state.startswith('running'):
                        file = prefix.with_name(prefix.name + '-final.log')
                        if not collect_log(args.fastboot, file):
                            if fastboot(args.fastboot, 'oem', 'log')[0] or not collect_log(args.fastboot, file):
                                raise RuntimeError('final loader log transfer failed')
                        log = file.read_bytes()
                        save_checkpoints(file, log, checkpoints, phase_checkpoints)
                        panic = re.search(rb'^\s*(?:== PANIC\b|panic\(cpu)', log, re.M | re.I)
                        if args.require_clean and (panic or not state.startswith('returned')):
                            reason = 'kernel panic' if panic else f'loader state {state}'
                            error = f'{elapsed:.0f}s {reason} recorded in {file}'
                            print(error, flush=True)
                            print(error, file=report, flush=True)
                            raise SystemExit(3)
                        if args.final_snapshot:
                            try:
                                captured = screenshot(args.fastboot, prefix.with_name(prefix.name + '-final.png'))
                                if not captured:
                                    print('final screenshot unavailable', file=report, flush=True)
                            except (OSError, subprocess.TimeoutExpired, ValueError) as failure:
                                print(f'final screenshot: {failure}', file=report, flush=True)
                        if args.recording or args.shader_export or args.render_trace:
                            suffix = 'render.m2vexp' if args.render_trace else 'shaders.m2vexp' if args.shader_export else 'frames.raw'
                            try:
                                output = prefix.with_name(f'{prefix.name}-{suffix}')
                                captured = collect_capture(args.fastboot, output, args.shader_export or args.render_trace)
                                if captured and args.render_trace:
                                    events, count, pid, raw_journal = read_trace_bundle(output)
                                    final_text = log.decode('utf-8', errors='replace').replace('\0', '\n')
                                    if render_snapshot.is_file():
                                        final_text += '\n' + render_snapshot.read_bytes().decode(
                                            'utf-8', errors='replace').replace('\0', '\n')
                                    verify_boot_snapshot(final_text, count, pid)
                                if not captured:
                                    print(f'{suffix} unavailable', file=report, flush=True)
                            except (OSError, subprocess.TimeoutExpired, ValueError) as failure:
                                captured = False
                                print(f'{suffix}: {failure}', file=report, flush=True)
                            if (args.require_capture or args.require_pipeline_journal) and not captured:
                                print(f'{suffix} unavailable', flush=True)
                                raise SystemExit(5)
                            if args.require_pipeline_journal:
                                try:
                                    windows = [path.read_bytes().decode('utf-8', errors='replace').replace('\0', '\n')
                                               for path in journal_paths if path.is_file()]
                                    rows = write_report(final_text, windows, events, count, pid, prefix,
                                                        raw_journal=raw_journal,
                                                        require_descriptors=args.require_pipeline_descriptors,
                                                        actions=journal_actions)
                                except (OSError, ValueError) as failure:
                                    message = f'Pipeline journal unavailable: {failure}'
                                    print(message, file=report, flush=True)
                                    print(message, flush=True)
                                    raise SystemExit(6) from failure
                                message = f'PIPELINE_JOURNAL_VERIFIED pid={pid} rows={rows} actions={len(journal_actions)}'
                                print(message, file=report, flush=True)
                                print(message, flush=True)
                        if args.require_checkpoints and (checkpoints or phase_checkpoints):
                            missing = ', '.join(key.decode('ascii')
                                                for key in (*checkpoints, *phase_checkpoints))
                            error = f'{elapsed:.0f}s missing checks: {missing}'
                            print(error, flush=True)
                            print(error, file=report, flush=True)
                            raise SystemExit(4)
                        if args.shader_store:
                            try:
                                command = re.search(rb'^cmdline:[ \t]*([^\r\n\x00]*)', log, re.M)
                                if not captured or panic or not state.startswith('returned'):
                                    raise ValueError('A clean shader export was not collected')
                                if command is None or shader_tag not in command[1].split():
                                    raise ValueError('Loader build tag does not match shader identity')
                                if args.require_shader_import is not None:
                                    imports = {(int(applied), int(expected)) for applied, expected in re.findall(
                                        rb'\bvar\.pack: (\d+) of (\d+) files\b', log)}
                                    expected = args.require_shader_import
                                    if imports != {(expected, expected)}:
                                        raise ValueError(f'Shader cache seed did not import all {expected} requested entries')
                                count, size = publish_export(output, args.shader_identity,
                                                             output.with_suffix('.pack'), args.shader_store)
                            except (OSError, KeyError, ValueError) as failure:
                                print(str(failure), file=report, flush=True)
                                print(str(failure), flush=True)
                                raise SystemExit(5) from failure
                            print(f'Stored {count} shader cache entries, {size} bytes', file=report, flush=True)
                        return
                    stamp = int(elapsed)
                    if fastboot(args.fastboot, 'oem', 'log')[0] == 0:
                        suffix = 'latest' if args.latest_log else f'{stamp:03d}s'
                        file = prefix.with_name(f'{prefix.name}-{suffix}.log')
                        if not collect_log(args.fastboot, file):
                            print(f'{stamp}s live log transfer failed', file=report, flush=True)
                        elif (checkpoints or phase_checkpoints or (args.desktop_checkpoint and not desktop_captured) or
                              args.sustained_checkpoints):
                            log = file.read_bytes()
                            save_checkpoints(file, log, checkpoints, phase_checkpoints)
                            if args.desktop_checkpoint and not desktop_captured and b'argv[1] = DESKTOP_WARM_END' in log:
                                shutil.copyfile(file, desktop_log)
                                desktop_captured = True
                            if args.sustained_checkpoints:
                                for sample in re.finditer(rb'argv\[1\] = SUSTAINED_END_(\d\d)', log):
                                    number = sample[1]
                                    if number in sustained_saved:
                                        continue
                                    suffix = number.decode('ascii')
                                    start = log.rfind(b'argv[1] = SUSTAINED_BEGIN_' + number, 0, sample.start())
                                    if start < 0:
                                        continue
                                    target = prefix.with_name(f'{prefix.name}-sample-{suffix}.log')
                                    target.write_bytes(log[start:sample.end()] + b'\n')
                                    sustained_saved.add(number)
                    if snapshot_times and elapsed >= snapshot_times[0]:
                        snapshot_times.pop(0)
                        if not screenshot(args.fastboot, prefix.with_name(f'{prefix.name}-{stamp:03d}s.png')):
                            print(f'{stamp}s screenshot unavailable', file=report, flush=True)
            except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as failure:
                print(f'{elapsed:.0f}s {failure}', file=report, flush=True)
            if args.android_adb and elapsed > 25 and android_enumerated(args.android_adb, args.android_serial):
                line = f'{elapsed:.0f}s device returned to Android before final loader log; retained live checkpoints'
                print(line, flush=True)
                print(line, file=report, flush=True)
                raise SystemExit(5)
            time.sleep(5)
    raise SystemExit(2)


if __name__ == '__main__':
    main()

