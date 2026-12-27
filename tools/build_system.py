"""Build a 23G90 System candidate from four local volumes, without modifying any input."""
import argparse
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import zipfile

from check_v97i import REF
from dada_apfs import (ROOT, apfs, digest, directory, inode, materialize, mk,
                       new_output, put, read_tree, require, volume, write_image)

sys.path.insert(0, str(ROOT / 'early-build'))
import download_ipsw

IMAGES = {'OS': '094-95416-090.dmg.aea', 'Cryptex1,SystemOS': '094-97238-092.dmg.aea',
          'Cryptex1,AppOS': '094-96441-094.dmg', 'Ap,ExclaveOS': '094-96450-093.dmg.aea'}
NAMES = ('root', 'os', 'app', 'exclave')
DYLD = 'System/Library/Caches/com.apple.dyld'
CACHE = 'dyld_shared_cache_arm64e'
SUFFIX = {33: '.dylddata', 34: '.dyldreadonly', 35: '.dyldlinkedit',
          70: '.dylddata', 71: '.dyldreadonly', 72: '.dyldlinkedit',
          81: '.dylddata', 82: '.dyldreadonly', 83: '.dyldlinkedit'}
REQUIRED = {CACHE, CACHE + '.atlas'} | {
    f'{CACHE}.{n:02d}' + SUFFIX.get(n, '') for n in range(1, 84)}
VERSION = 'System/Library/CoreServices/SystemVersion.plist'
CURSOR = 'System/ExclaveKit/System/Library/Frameworks/SILManagerComponent.framework/secureindicatorassets/cursor.bin'
JOBS = 'System/Library/LaunchDaemons'
GRAFTS = ('System/Cryptexes/OS', 'System/Cryptexes/App', 'private/preboot/Cryptexes/ExclaveOS')
LINKS = {'System/Library/Extensions/RedwoodMetal.bundle': b'/redwood/lib/RedwoodMetal.bundle',
         'System/Library/Audio/Plug-Ins/HAL/RedwoodAudio.driver': b'/redwood/lib/RedwoodAudio.driver'}
USERLAND = ROOT / 'base-dada/userland/userland'


def validate_ipsw(path):
    require(path.stat().st_size == download_ipsw.SIZE and digest(path) == download_ipsw.SHA256,
            'IPSW length or SHA-256 mismatch')
    with zipfile.ZipFile(path) as z:
        m = plistlib.loads(z.read('BuildManifest.plist'))
        require(m['ProductBuildVersion'] == '23G90' and m['SupportedProductTypes'] == ['iPhone18,1'],
                'expected iPhone18,1 23G90')
        ident, = [i for i in m['BuildIdentities'] if i['Info']['DeviceClass'] == 'v53ap'
                  and i['Info']['Variant'] == 'Customer Erase Install (IPSW)']
        for key, expected in IMAGES.items():
            path = ident['Manifest'][key]['Info']['Path']
            require(path == expected and z.getinfo(path).file_size, 'unexpected member: ' + key)
            print(key, expected, z.getinfo(path).file_size)


def extract(path, out):
    require(not os.path.lexists(out), 'use a new extraction directory')
    validate_ipsw(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / 'members'
        subprocess.run([sys.executable, ROOT / 'early-build/extract_23g90.py', path, folder], check=True)
        folder.rename(out)


def check_stage(data):
    require(len(data) >= 32, 'empty stage0')
    magic, cpu, subtype, kind, count, size, flags, _ = struct.unpack_from('<8I', data)
    require((magic, cpu, subtype & 0xffffff, kind) == (0xfeedfacf, 0x100000c, 2, 2)
            and not flags & 4 and size <= len(data)-32, 'expected static arm64e executable')
    offset, commands = 32, set()
    for _ in range(count):
        cmd, length = struct.unpack_from('<II', data, offset)
        require(length >= 8 and offset + length <= size + 32, 'bad Mach-O load command')
        commands.add(cmd)
        offset += length
    require(offset == 32 + size and 5 in commands and 14 not in commands and
            b'/redwood/sbin/init\0' in data, 'expected static stage0, not stage0dsu or a dynamic executable')


def compile_stage(folder):
    objects = []
    for source in ('libmini/mini.c', 'libmini/start.S', 'src/stage0.c'):
        obj = folder / (Path(source).stem + '.o')
        subprocess.run([os.getenv('CLANG', 'clang'), '--target=arm64e-apple-ios16.5', '-Os',
                        '-ffreestanding', '-fno-stack-protector', '-fno-builtin',
                        '-I', USERLAND / 'libmini', '-c', USERLAND / source, '-o', obj], check=True)
        objects.append(obj)
    dest = folder / 'stage0'
    subprocess.run([os.getenv('LD64', 'ld64'), '-arch', 'arm64e', '-static', '-e', '_start',
                    '-pagezero_size', '0x100000000', '-o', dest, *objects], check=True)
    check_stage(dest.read_bytes())
    return dest


@contextmanager
def mounted(image, unmount):
    require(image.is_file(), 'missing ' + str(image))
    target = Path(tempfile.mkdtemp(prefix='dada-fuse-'))
    try:
        subprocess.run(['apfs-fuse', str(image.resolve()), str(target)], check=True)
        for _ in range(100):
            if os.path.ismount(target):
                break
            time.sleep(0.1)
        require(os.path.ismount(target), 'mount failed: ' + str(image))
        yield target / 'root' if (target / 'root').is_dir() else target
    finally:
        if os.path.ismount(target):
            subprocess.run([unmount, '-u', str(target)], check=True)
        target.rmdir()


def version(data):
    info = plistlib.loads(data)
    require((info.get('ProductVersion'), info.get('ProductBuildVersion')) == ('26.6.2', '23G90'),
            'wrong SystemVersion.plist')


def child(root, path):
    for part in path.split('/'):
        require(part in root.children, 'missing component: ' + path)
        root = root.children[part]
    return root


def verify(vol):
    require(vol.volname == 'System', 'expected System, not a RAM disk')
    version(inode(vol, VERSION).contents())
    check_stage(inode(vol, 'sbin/launchd').contents())
    for path in ('sbin/launchd.ios', GRAFTS[0] + '/' + DYLD + '/dyld_shared_cache_arm64e',
                 GRAFTS[1] + '/usr/libexec/browserkitd', GRAFTS[2] + '/' + CURSOR):
        file = inode(vol, path)
        require(file.is_reg and file.size, 'empty or invalid: ' + path)
    for path, target in LINKS.items():
        require(inode(vol, path).symlink_target_bytes() == target, 'wrong link: ' + path)
    jobs = vol.dir_entries(inode(vol, JOBS).obj_id)
    caches = vol.dir_entries(inode(vol, GRAFTS[0] + '/' + DYLD).obj_id)
    valid = {name for name, oid, _ in caches if name in REQUIRED and vol.inode(oid).size}
    require(not REQUIRED - valid, f'missing caches: {sorted(REQUIRED - valid)}')
    require(jobs, 'empty job list')
    print('23G90 System checked, jobs:', len(jobs), 'required dyld files:', len(valid))


def compose(paths, stage, jobs):
    base, osvol, app, ex = paths
    version((base / VERSION).read_bytes())
    check_stage(stage.read_bytes())
    for file in (base / 'sbin/launchd', osvol / DYLD / 'dyld_shared_cache_arm64e',
                 app / 'usr/libexec/browserkitd', ex / CURSOR):
        require(file.is_file() and file.stat().st_size, 'missing ' + str(file))
    for name in REQUIRED:
        path = osvol / DYLD / name
        require(path.is_file() and path.stat().st_size, 'missing cache: ' + name)
    require(jobs.children and all(stat.S_ISREG(n.mode) and n.name.endswith('.plist')
                                 for n in jobs.children.values()), 'invalid LaunchDaemons')
    root = read_tree(base)
    sbin = child(root, 'sbin').children
    require('launchd.ios' not in sbin, 'input already modified')
    launchd = sbin.pop('launchd')
    require(stat.S_ISREG(launchd.mode), 'expected regular launchd')
    put(root, 'sbin/launchd.ios', launchd)
    put(root, 'sbin/launchd', mk.Node('launchd', 0o100755, source=stage))
    lib = child(root, 'System/Library').children
    for key in ('NanoLaunchDaemons', 'LaunchAngels'):
        lib.pop(key, None)
    if 'xpc' in lib:
        lib['xpc'].children.pop('launchd.plist', None)
    put(root, JOBS, jobs)
    for path in ('redwood', 'System/Volumes/iOS'):
        put(root, path, directory(''))
    var = child(root, 'private').children.get('var')
    if var and 'staged_system_apps' in var.children:
        apps = child(root, 'Applications').children
        staged = var.children['staged_system_apps'].children
        for key in list(staged):
            require(key not in apps, 'duplicate application: ' + key)
            apps[key] = staged.pop(key)
        # Keep the directory skeleton and links that the old manifest restored.
        def prune(node):
            for key, sub in list(node.children.items()):
                if stat.S_ISDIR(sub.mode):
                    prune(sub)
                elif not stat.S_ISLNK(sub.mode):
                    del node.children[key]
        prune(var)
    for path, target in LINKS.items():
        put(root, path, mk.Node('', 0o120777, target=target))
    for path, source in zip(GRAFTS, paths[1:]):
        put(root, path, read_tree(source))
    child(root, GRAFTS[0] + '/' + DYLD).children.pop(CACHE + '.symbols', None)
    return root


def build(args):
    new_output(args.output)
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=args.output.parent)))
        stage = args.stage0 or compile_stage(tmp)
        check_stage(stage.read_bytes())
        if args.ram:
            require(digest(args.ram) == REF['payloads']['daily']['ramdisk'], 'wrong V97i RAM disk')
            with volume(args.ram) as vol:
                jobs = materialize(vol, '/LaunchDaemons', tmp)
            print('Using V97i RAM jobs. This differs from the historical System jobs.')
        else:
            jobs = read_tree(args.jobs)
            jobs.uid = jobs.gid = 0
            for job in jobs.children.values():
                job.uid = job.gid = 0
        if args.trees:
            paths = [args.trees / name for name in NAMES]
        else:
            unmount = shutil.which('fusermount3') or shutil.which('fusermount')
            require(shutil.which('apfs-fuse') and unmount, 'need apfs-fuse and fusermount3 or --trees')
            paths = [stack.enter_context(mounted(args.images / n.removesuffix('.aea'), unmount))
                     for n in IMAGES.values()]
        for path in paths:
            require(path.is_dir() and not path.is_symlink(), 'invalid volume root: ' + str(path))
            require(not args.output.resolve().is_relative_to(path.resolve()), 'output inside an input')
        root = compose(paths, stage, jobs)
        write_image(root, 'System', args.output, verify)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest='action', required=True)
    subs.add_parser('inspect').add_argument('ipsw', type=Path)
    ex = subs.add_parser('extract')
    ex.add_argument('ipsw', type=Path)
    ex.add_argument('out', type=Path)
    subs.add_parser('verify').add_argument('image', type=Path)
    b = subs.add_parser('build')
    inputs = b.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--images', type=Path, help='directory of four plaintext DMGs')
    inputs.add_argument('--trees', type=Path, help='parent of mounted root, os, app and exclave')
    jobs = b.add_mutually_exclusive_group(required=True)
    jobs.add_argument('--ram', type=Path, help='original daily RAM disk, experimental job set')
    jobs.add_argument('--jobs', type=Path, help='prepared System LaunchDaemons directory')
    b.add_argument('--stage0', type=Path, help='precompiled static stage0, otherwise use clang + ld64')
    b.add_argument('output', type=Path)
    args = cli.parse_args()
    if args.action == 'inspect':
        validate_ipsw(args.ipsw)
    elif args.action == 'extract':
        extract(args.ipsw, args.out)
    elif args.action == 'verify':
        with volume(args.image) as vol:
            verify(vol)
    else:
        build(args)


if __name__ == '__main__':
    main()
