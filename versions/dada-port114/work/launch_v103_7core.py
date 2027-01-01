"""Launch V114 in 7-core live-log mode (bootcpu=2, bootdiag=1) via temporary USB XNULoader boot."""
from pathlib import Path
import argparse
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
OUT = HERE if (HERE / 'SHA256SUMS.txt').exists() else Path('F:/15ios/V114')
BOOT_IMG = OUT / 'dada92-usb.img'
FB = shutil.which('fastboot.exe') or r'E:\Android\Sdk\platform-tools\fastboot.exe'
sys.path.insert(0, str(OUT))
from build_autoboot_rom import pack_xnup, unpack_xnup, update_cmdline, require


def pack_kernel_xnup(kernel_bytes: bytes, cmdline_str: str) -> bytes:
    parts = [
        ('kernel', kernel_bytes),
        ('cmdline', cmdline_str.encode('ascii') + b'\0'),
    ]
    body = bytearray()
    for name, data in parts:
        body += struct.pack('<16sII', name.encode('ascii'), len(data), 0)
        body += data
        body += bytes(-len(data) % 16)
    body += bytes(24)
    return struct.pack('<4sI', b'XNUP', len(body)) + body


def run(args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess:
    print('>', ' '.join(args), flush=True)
    return subprocess.run(args, check=True, timeout=timeout)


def devices():
    lines = subprocess.check_output([FB, 'devices'], text=True, timeout=10).splitlines()
    return [line.split()[0] for line in lines if line.strip()]


def collect_logs(directory):
    start = time.monotonic()
    for sec in (8, 16, 24, 33, 45, 65, 90):
        time.sleep(max(0, start + sec - time.monotonic()))
        path = directory / f'boot-{sec:02d}s.log'
        try:
            if devices() != ['xnuloader']:
                print('XNULoader unavailable, ending capture.')
                return
            run([FB, '-s', 'xnuloader', 'oem', 'log'], timeout=8)
            run([FB, '-s', 'xnuloader', 'get_staged', str(path)], timeout=8)
        except subprocess.SubprocessError as exc:
            print('Log capture failed:', exc)
            continue
        from flow_report import memory_report, growth_report, ring_report
        log = path.read_bytes().decode('utf-8', 'replace')
        for name, write_report in [('memory', memory_report), ('growth', growth_report), ('rings', ring_report)]:
            try:
                with path.with_suffix(f'.{name}.csv').open('w',encoding='utf8',newline='') as out:
                    write_report(log,out)
            except OSError as exc:
                print('Could not save',name,exc)
        for line in log.splitlines():
            if any(k in line for k in ('cam-selftest:', 'gpu-owner:', 'gpu-kb:', 'gpu-large:', 'memory-gpu:', 'skipped shader preload', 'capture failed', 'mem-guard denied')):
                print(line[:250].encode('ascii', 'replace').decode())


def monitor_flow(directory):
    from flow_report import EVENT, report, shutdown_seen, memory_report, growth_report, ring_report
    start = time.monotonic()
    safe = False
    last = None
    log = ''
    try:
        time.sleep(32)
        while time.monotonic() - start < 115:
            if devices() != ['xnuloader']:
                raise RuntimeError('Expected one xnuloader, flow interrupted')
            path = directory / 'flow.log'
            run([FB, '-s', 'xnuloader', 'oem', 'log'], timeout=8)
            run([FB, '-s', 'xnuloader', 'get_staged', str(path)], timeout=8)
            log = path.read_bytes().decode('utf8','ignore')
            events = EVENT.findall(log)
            if 'panic(' in log:
                raise RuntimeError('Kernel panic during UI flow')
            if events:
                current = events[-1]
                if current != last:
                    print('Flow', *current, flush=True)
                    last = current
                step, action, _, flags = current
                safe = not (int(flags) & 2) and shutdown_seen(log)
                if action == 'abort':
                    if not any(e[1]=='camera-tap' for e in events) and events[0][1]=='start' and not (int(flags)&2):
                        safe = True
                    raise RuntimeError('Flow aborted at step '+step)
                if action == 'done':
                    with (directory/'flow.csv').open('w', encoding='utf8', newline='') as out:
                        report(log, out, trace=True)
                    print('Flow complete, confirmed camera stopped and powered down.')
                    return
            time.sleep(1.65)
        raise TimeoutError('UI flow did not complete within 115 seconds')
    finally:
        if not safe:
            print('Camera shutdown unconfirmed. Checking loader before stop.', flush=True)
            try:
                if devices() == ['xnuloader']:
                    run([FB, '-s', 'xnuloader', 'oem', 'stop'], timeout=8)
                    print('Loader stop requested, verify device state.')
                else:
                    print('Loader unavailable or ambiguous, unable to stop.')
            except (OSError, subprocess.SubprocessError) as exc:
                print('Stop failed:', exc)
        # Keep the last available evidence even on a partial UI run. Never
        # let an output error block the camera shutdown fallback above.
        if log:
            for name,write_report in [('growth',growth_report),('memory',memory_report),('rings',ring_report)]:
                try:
                    with (directory/f'flow.{name}.csv').open('w',encoding='utf8',newline='') as out:
                        write_report(log,out)
                except OSError as exc:
                    print('Could not save',name,exc)



def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    ext = parser.add_mutually_exclusive_group()
    ext.add_argument('--extra-ram', action='store_true', help='Request the high ranges only')
    ext.add_argument('--extra-ram-10g', action='store_true', help='Also request the optional low range')
    ab = parser.add_mutually_exclusive_group()
    ab.add_argument('--dadabatt-src', type=int, choices=(0,1,2), help='CPU battery source: 0 MCA, 1 bounded USB (default), 2 controlled BQ comparison')
    ab.add_argument('--dadagov-sustain-ms', type=int, choices=(0,3000), help='F21 comparison: 0 disabled, 3000 default')
    parser.add_argument('--sample',action='store_true',help='Enable periodic user thread stack sampling with real TIDs')
    parser.add_argument('--sensors-v2',type=int,choices=(0,1,2),default=1,help='0 legacy, 1 still coalescing, 2 full rate')
    parser.add_argument('--diag', action='store_true', help='Enable CPU top sampling')
    parser.add_argument('--prefer-gmem', action='store_true', help='Restore the V106b tile memory preference')
    tests = parser.add_mutually_exclusive_group()
    tests.add_argument('--scene-backoff-off',action='store_true',help='Use stock SpringBoard scene reactivation')
    tests.add_argument('--legacy-display', action='store_true', help='Use the old display worker priority, timeout and polling')
    tests.add_argument('--legacy-clock', action='store_true', help='Explicitly disable display completion timestamps (default)')
    parser.add_argument('--frame-info', action='store_true', help='Enable V104 display completion timestamps for comparison')
    tests.add_argument('--legacy-scheduler', action='store_true', help='Use Dada fix16 instead of the RedMagic idle picker')
    parser.add_argument('--adsp-ssc-2ms',action='store_true',help='Allow guarded 2ms polling for asynchronous SSC only')
    parser.add_argument('--gpu-llcc',action='store_true',help='Experimental GPU SCID 9 only. Broadcast MMIO may fault on untested firmware.')
    queues = parser.add_mutually_exclusive_group()
    queues.add_argument('--dual-ring', action='store_true', help='Use the V114 default compositor queue')
    queues.add_argument('--single-ring', action='store_true', help='Restore the V106c shared GPU queue')
    tests.add_argument('--camst', action='store_true', help='Request four raw frames from each camera on boot')
    tests.add_argument('--camera-ui', action='store_true', help='Lab only: rear, front, rear preview, then lock and stop')
    tests.add_argument('--ui-flow', '--ui-bench', action='store_true', help='Automatic home, camera, home, Settings and horizontal swipes')
    tests.add_argument('--desktop-only', action='store_true', help='One desktop swipe series after two opposite horizontal swipes')
    tests.add_argument('--ui-soak', action='store_true', help='Two desktop series after two opposite horizontal swipes')
    parser.add_argument('--check', action='store_true', help='Validate the payload offline and exit')
    parser.add_argument('--logs', action='store_true', help='Collect boot logs for 90 seconds')
    parser.add_argument('--log-dir',type=Path,help='New directory for --logs')
    args = parser.parse_args(argv)
    if args.frame_info and (args.legacy_clock or args.legacy_display or args.legacy_scheduler):
        parser.error('--frame-info can be combined with camera and UI flows only')
    if args.log_dir and not args.logs:
        parser.error('--log-dir requires --logs')
    return args


def make_cmdline(orig_cmd, args, mode):
    extra = [f'epoch={int(time.time())}']
    if mode: extra.append(f'xram={mode}')
    if args.diag: extra.append('cputop=15')
    if not args.sample: extra.append('sample=0')
    elif args.diag: extra.append('s2=1')
    if args.adsp_ssc_2ms: extra.append('ap2=2')
    if args.sensors_v2!=1: extra.append(f'sv={args.sensors_v2}')
    if args.dadabatt_src is not None: extra.append(f'dadabatt_src={args.dadabatt_src}')
    if args.dadagov_sustain_ms is not None: extra.append(f'dadagov_sustain_ms={args.dadagov_sustain_ms}')
    test_mode = 5 if args.ui_flow else 4 if args.ui_soak else 3 if args.desktop_only else 2 if args.camera_ui else int(args.camst)
    if args.prefer_gmem:
        extra.append('tu-autotune=4')
    if args.legacy_display:
        extra.extend(('fb85=0', 'dpu_us=1000'))
    if args.legacy_clock:
        extra.append('fbfi=0')
    elif args.frame_info:
        extra.append('fbfi=1')
    if args.legacy_scheduler:
        extra.append('fast_pri=37')
    if args.single_ring:
        extra.append('dadagpu_preempt=0')
    if test_mode:
        extra.append(f'camst={test_mode}')
    live_cmd = update_cmdline(orig_cmd, remove_keys=('sbo','sample','s2','ap2','adsp_ssc_poll_ms','sv','sensors_v2_mode','gl','dadagpu_llcc','gq','camst','xram','cputop','dadabatt_src','dadagov_sustain_ms'), add_args=extra)
    if args.scene_backoff_off: live_cmd += ' sbo=1'
    if args.gpu_llcc: live_cmd += ' dadagpu_llcc=1'
    key='dadagpu_preempt'
    if (args.scene_backoff_off or args.gpu_llcc or args.sensors_v2!=1 or args.adsp_ssc_2ms) and len(live_cmd)>920:
        key='gq'
        live_cmd=' '.join(v.replace('dadagpu_preempt=','gq=',1) if v.startswith('dadagpu_preempt=') else v for v in live_cmd.split())
    if (args.scene_backoff_off or args.sensors_v2!=1 or args.adsp_ssc_2ms) and args.gpu_llcc and len(live_cmd)>920:
        live_cmd=live_cmd.replace(' dadagpu_llcc=1',' gl=1')
    tokens = live_cmd.split()
    require([t for t in tokens if t.startswith('sbo=')]==(['sbo=1'] if args.scene_backoff_off else []),'scene token')
    require([v for v in tokens if v.startswith('s2=')]==(['s2=1'] if args.diag and args.sample else []),'sample gate')
    require([v for v in tokens if v.startswith(('ap2=','adsp_ssc_poll_ms='))]==(['ap2=2'] if args.adsp_ssc_2ms else []),'SSC mode')
    require([v for v in tokens if v.startswith(('sv=','sensors_v2_mode='))]==
            ([] if args.sensors_v2==1 else [f'sv={args.sensors_v2}']), 'bad sensor tokens')
    require([v for v in tokens if v.startswith('sample=')]==([] if args.sample else ['sample=0']), 'bad sample tokens')
    require([v.split('=')[1] for v in tokens if v.startswith(('dadagpu_llcc=','gl='))] ==
            (['1'] if args.gpu_llcc else []), 'Unexpected LLCC request')
    require([v for v in tokens if v.startswith(('dadagpu_preempt=','gq='))] ==
            [f'{key}={int(not args.single_ring)}'], 'Unexpected GPU queue mode')
    require(sorted(t for t in tokens if t.startswith('caenv=')) ==
            ['caenv=CA_DISABLE_FILTER_MERGING=1', 'caenv=CA_DISABLE_INLINE_SDFS=1'] and
            not any(t.startswith('m2v-dyn-fb=') for t in tokens), 'Unexpected display overrides')
    require([v for v in tokens if v.startswith('tu-autotune=')] ==
            ['tu-autotune=4' if args.prefer_gmem else 'tu-autotune=0'], 'GPU mode mismatch')
    prefix = b'debug=0x8 serial=3 lowdma=0xffffffff lowdma_mb=128 ufs_shared_pa=0x0000000000000000 '
    margin = 1024 - 1 - len(prefix) - len(live_cmd.encode('ascii'))
    require(margin >= 19 and 'cpus=8' in tokens and 'rd=md0' in tokens and
            'battery=1' not in tokens, 'Loader prefix budget exceeded or unaccounted prefix')
    require(len(live_cmd.encode('ascii')) <= 920 and all(t in tokens for t in
            ('bootcpu=2', 'bootdiag=1', 'cam=5', 'dada_imu_orient=1', 'fbwidth=1206', 'fbheight=0'))
            and 'ufs_native_only=1' not in tokens, 'Invalid USB command line')
    return live_cmd, margin, test_mode


def main():
    args = parse_args()
    src_bin = OUT / 'v103-dual32-cell-7core.bin'
    sums = {name: digest for digest, name in (line.split(maxsplit=1) for line in
            (OUT / 'SHA256SUMS.txt').read_text().splitlines() if line.strip())}
    blob = src_bin.read_bytes()
    require(hashlib.sha256(blob).hexdigest() == sums[src_bin.name], '7-core payload checksum mismatch')
    mode = 2 if args.extra_ram_10g else int(args.extra_ram)
    loader = OUT / 'dada108-extra.img' if mode else BOOT_IMG
    require(hashlib.sha256(loader.read_bytes()).hexdigest() == sums[loader.name], 'Loader checksum mismatch')
    if mode:
        print('Requested up to', 10519 if mode==2 else 10119, 'MiB, subject to firmware allocations')
    live_parts = unpack_xnup(blob)
    if mode:
        require(hashlib.sha256(live_parts['kernel']).hexdigest() ==
                '3a0180f44f89f924002ca68314a0a3463576438800a2c7f5b7fc1911d5809e5f',
                'Extra RAM requires the checked V114 kernel and its bootstrap page tables')
    orig_cmd = live_parts['cmdline'].rstrip(b'\0').decode('ascii')
    live_cmd, margin, test_mode = make_cmdline(orig_cmd, args, mode)
    live_parts['cmdline'] = live_cmd.encode('ascii') + b'\0'
    live_blob = pack_xnup(live_parts)
    require(unpack_xnup(live_blob) == live_parts, 'USB payload round trip failed')
    print(f'V114 USB OK, {len(live_blob)} bytes, cmdline {len(live_cmd)}/920, prefix_margin={margin}, xram={mode}, diag={int(args.diag)}, llcc={int(args.gpu_llcc)}, camst={test_mode}, preempt={int(not args.single_ring)}', flush=True)
    if args.check:
        return
    require(devices() == ['DADA_DEVICE_SERIAL'], 'Connect only Xiaomi 15 (DADA_DEVICE_SERIAL) in Fastboot mode.')
    if args.logs:
        logs = args.log_dir or (OUT / 'logs' / time.strftime('%Y%m%d-%H%M%S'))
        logs.mkdir(parents=True, exist_ok=False)
        print('Logs:', logs)
    with tempfile.TemporaryDirectory() as td:
        out_bin = Path(td) / 'dada-usb.bin'
        out_bin.write_bytes(live_blob)
        run([FB, '-s', 'DADA_DEVICE_SERIAL', 'boot', str(loader)], timeout=30)
        for _ in range(30):
            time.sleep(1)
            if devices() == ['xnuloader']:
                break
        else:
            raise RuntimeError('Timed out waiting for xnuloader')
        stage(out_bin, live_blob, live_parts, live_cmd)
    run([FB, '-s', 'xnuloader', 'oem', 'run'], timeout=30)
    print('V114 launch requested.', flush=True)
    if args.logs:
        if args.ui_flow:
            monitor_flow(logs)
        else:
            collect_logs(logs)
    elif args.ui_flow:
        with tempfile.TemporaryDirectory() as directory:
            monitor_flow(Path(directory))


def stage(out_bin, live_blob, live_parts, live_cmd):
    gv = subprocess.run([FB, '-s', 'xnuloader', 'getvar', 'max-download-size'], capture_output=True, text=True, timeout=10)
    gv_text = (gv.stdout + '\n' + gv.stderr).strip()
    print('xnuloader getvar:', gv_text, flush=True)

    use_single = False
    for line in gv_text.splitlines():
        if 'max-download-size:' in line:
            val_s = line.split(':', 1)[1].strip()
            try:
                max_dl = int(val_s, 16) if val_s.startswith('0x') else int(val_s)
                use_single = max_dl >= len(live_blob)
                print(f'max_dl={max_dl:,} B vs live_blob={len(live_blob):,} B -> single={use_single}', flush=True)
            except ValueError:
                pass

    if use_single:
        run([FB, '-s', 'xnuloader', 'stage', str(out_bin)], timeout=90)
    else:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            ram_p = td_p / 'v103-7core-ramdisk.apfs'
            kern_p = td_p / 'v103-7core-kernel.xnup'
            ram_p.write_bytes(live_parts['ramdisk'])
            kern_p.write_bytes(pack_kernel_xnup(live_parts['kernel'], live_cmd))
            run([FB, '-s', 'xnuloader', 'oem', 'ramdisk'], timeout=20)
            run([FB, '-s', 'xnuloader', 'stage', str(ram_p)], timeout=90)
            run([FB, '-s', 'xnuloader', 'stage', str(kern_p)], timeout=60)


if __name__ == '__main__':
    main()
