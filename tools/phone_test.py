"""Local V97i development loop for an already provisioned Xiaomi 15 (dada)."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from build_payload import assemble, reference, repack, unpack
from dada_apfs import digest, inode, new_output, require, volume

LOADER = '5993bb645712f9aa42b2f0bd4f319125a8d050f6a448e1932c9dd7d0cd89b656'
DSU = 'bfeb69c8346824628bb9d5e1831dfad005f464f5eea255bb3af2765b45ab93bc'


def verify(payload, baseline, changed):
    parts, expected = unpack(payload), unpack(baseline)
    require(parts.keys() == expected.keys() and parts['cmdline'] == expected['cmdline'],
            'wrong storage profile or unexpected boot arguments')
    require(parts['kernel'][:16] == expected['kernel'][:16] and len(parts['kernel']) >= 32,
            'invalid kernel header')
    if not changed:
        require(payload == baseline, 'modified reference payload')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'check.apfs'
        path.write_bytes(parts['ramdisk'])
        with volume(path) as vol:
            require(not vol.lookup('/sbin/launchd.ios'), 'System provided in place of RAM')
            for name in ('/sbin/launchd', '/sbin/init'):
                node = inode(vol, name)
                require(node.is_reg and node.size and node.mode & 0o111, 'missing executable ' + name)


def fastboot(exe, *args):
    proc = subprocess.run([exe, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=100, text=True, errors='replace')
    require(proc.returncode == 0 and 'FAILED' not in proc.stdout, proc.stdout or 'fastboot failed')
    return proc.stdout


def boot(exe, loader, payload, profile, allow_writes):
    require(profile in ('daily', 'dsu'), 'select a storage profile')
    require(profile != 'daily' or allow_writes, 'daily enables writes, read the guide first')
    def devices():
        return [row.split()[0] for row in fastboot(exe, 'devices').splitlines() if row.strip()]
    ids = devices()
    require(len(ids) == 1 and ids[0] != 'xnuloader', 'connect exactly one phone in bootloader Fastboot')
    dev = ids[0]
    product = fastboot(exe, '-s', dev, 'getvar', 'product')
    require(re.findall(r'(?m)^\s*(?:\(bootloader\)\s*)?product:\s*(\S+)\s*$', product) == ['dada'],
            'expected Xiaomi 15 (dada)')
    require(devices() == [dev], 'device list changed')
    fastboot(exe, '-s', dev, 'boot', loader)
    end = time.monotonic() + 75
    while time.monotonic() < end:
        ids = devices()
        if ids == ['xnuloader']:
            break
        require(not ids or ids == [dev], 'unexpected fastboot device')
        time.sleep(1)
    else:
        raise TimeoutError('xnuloader did not appear')
    fastboot(exe, '-s', 'xnuloader', 'stage', payload)
    require(devices() == ['xnuloader'], 'loader disconnected')
    fastboot(exe, '-s', 'xnuloader', 'oem', 'run')
    print('Run request sent. Check the screen and device log for actual startup.')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--assets', type=Path, default=Path('.'))
    cli.add_argument('--fastboot', default='fastboot')
    cli.add_argument('--profile', choices=['dsu', 'daily'], required=True)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument('--edit-jobs', type=Path, help='export editable rc.jobs to a new file')
    modes.add_argument('--build', type=Path, help='produce a new local XNUP file')
    modes.add_argument('--payload', type=Path, help='use your own trusted build')
    cli.add_argument('--replace', action='append', default=[], metavar='/path=file')
    cli.add_argument('--kernel', type=Path)
    cli.add_argument('--boot', action='store_true')
    cli.add_argument('--allow-darwin-writes', action='store_true')
    args = cli.parse_args()
    if (args.replace or args.kernel) and not args.build:
        cli.error('--replace and --kernel require --build')
    if args.boot and (args.edit_jobs or args.build):
        cli.error('build offline first, then use --payload with --boot')
    if args.allow_darwin_writes and (args.profile != 'daily' or not args.boot):
        cli.error('write acknowledgement is only for daily boot')
    loader = args.assets / 'dada92-usb.img'
    require(digest(loader) == LOADER, 'loader SHA-256 mismatch')
    raw = reference(args.assets / 'dada97i-daily.bin')
    baseline = assemble(raw, args.profile)
    if args.profile == 'dsu':
        require(sha256(baseline).hexdigest() == DSU, 'DSU digest mismatch')
    print('V97i', args.profile, 'loader and reference verified')
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        ram = work / 'daily.apfs'
        ram.write_bytes(unpack(raw)['ramdisk'])
        if args.edit_jobs:
            with volume(ram) as vol:
                data = inode(vol, '/etc/rc.jobs').contents()
            with args.edit_jobs.open('xb') as f:
                f.write(data)
            print('Edit as UTF-8 with LF:', args.edit_jobs)
            return
        if args.build:
            new_output(args.build)
            custom = None
            if args.replace:
                custom = work / 'rebuilt.apfs'
                repack(ram, custom, args.replace)
            data = assemble(raw, args.profile, args.kernel, custom)
        else:
            data = args.payload.read_bytes() if args.payload else baseline
        verify(data, baseline, bool(args.build or args.payload))
        print('Payload SHA-256', sha256(data).hexdigest())
        if args.build:
            with args.build.open('xb') as f:
                f.write(data)
            print('Built', args.build)
        if not args.boot:
            print('Offline only. No phone accessed.')
            return
        staged = work / 'chosen.bin'
        staged.write_bytes(data)
        boot(args.fastboot, loader.resolve(), staged, args.profile, args.allow_darwin_writes)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
