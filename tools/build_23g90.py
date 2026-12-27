"""Build a local System candidate and a matching-profile V97i reference payload."""
import argparse
from argparse import Namespace
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from build_payload import reference, assemble, unpack
from build_system import IMAGES, build, extract, compile_stage, check_stage
from dada_apfs import ROOT, digest, require, new_output

AEA_SHA = '6656742e4fc1f5d16bcba016cfc6d864bfc2637b558643143d92477db3d8cb62'


def check(args):
    errors = []
    def need(value, label):
        if not value:
            errors.append(label)

    need(sys.version_info >= (3, 11), 'Python >= 3.11')
    need(args.daily.is_file(), str(args.daily))
    need(not os.path.lexists(args.output), 'output must be new')
    if args.stage0:
        need(args.stage0.is_file(), str(args.stage0))
    else:
        for env, default in [('CLANG', 'clang'), ('LD64', 'ld64')]:
            need(shutil.which(os.getenv(env, default)), default)
    if args.trees:
        for name in ('root', 'os', 'app', 'exclave'):
            need((args.trees / name).is_dir(), str(args.trees / name))
    else:
        need(shutil.which('apfs-fuse'), 'apfs-fuse')
        need(shutil.which('fusermount3') or shutil.which('fusermount'), 'fusermount3 or fusermount')
        if sys.platform.startswith('linux'):
            need(os.access('/dev/fuse', os.R_OK | os.W_OK), '/dev/fuse')
    if args.images:
        for name in IMAGES.values():
            path = args.images / name.removesuffix('.aea')
            need(path.is_file(), str(path))
    if args.ipsw:
        need(args.ipsw.is_file(), str(args.ipsw))
        need(args.aea and args.aea.is_file(), '--aea AEA-23G90.zip')
        need(args.keys and args.keys.is_dir(), '--keys <local directory>')
        if args.keys:
            for name in IMAGES.values():
                if name.endswith('.aea'):
                    key = args.keys / (name.split('.')[0] + '.txt')
                    need(key.is_file(), key.name)
        node = shutil.which('node')
        need(node and int(subprocess.check_output([node, '-p', 'process.versions.node.split(".")[0]'])) >= 22,
             'Node.js >= 22')
    if args.jobs:
        need(args.jobs.is_dir(), str(args.jobs))
    if errors:
        raise SystemExit('Missing or invalid inputs:\n  ' + '\n  '.join(errors))
    if args.ipsw:
        require(digest(args.aea) == AEA_SHA, 'wrong AEA-23G90.zip')
    if args.stage0:
        check_stage(args.stage0.read_bytes())
    reference(args.daily)
    print('Basic prerequisites checked. Decryption and builds have not run.')


def run(args):
    check(args)
    if args.check:
        return
    new_output(args.output)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        scratch = Path(temp)
        result = scratch / 'result'
        result.mkdir()
        stage = args.stage0 or compile_stage(scratch)
        raw = reference(args.daily)
        ram = scratch / 'daily.apfs'
        ram.write_bytes(unpack(raw)['ramdisk'])
        images = args.images
        if args.ipsw:
            with zipfile.ZipFile(args.aea) as z:
                z.extractall(scratch / 'aea')
            members, images = scratch / 'members', scratch / 'images'
            extract(args.ipsw, members)
            subprocess.run(['node', scratch / 'aea/decrypt.mjs', 'batch', members,
                            args.keys, images], check=True)
            app = IMAGES['Cryptex1,AppOS']
            (members / app).rename(images / app)
        build(Namespace(output=result / 'system.apfs', images=images, trees=args.trees,
                        ram=None if args.jobs else ram, jobs=args.jobs, stage0=stage))
        payload = result / ('dada97i-' + args.profile + '.bin')
        payload.write_bytes(assemble(raw, args.profile))
        image = result / 'system.apfs'
        image_hash = digest(image)
        hashes = f'{image_hash}  {image.name}\n{digest(payload)}  {payload.name}\n'
        if args.profile == 'dsu':
            archive = result / 'dsu-system-23G90.gz'
            subprocess.run([sys.executable, ROOT / 'early-build/prepare_dsu_install_archive.py',
                            image, archive, '--slot-gib', '20', '--sha256', image_hash], check=True)
            hashes += f'{digest(archive)}  {archive.name}\n'
        (result / 'SHA256SUMS.txt').write_text(hashes, encoding='ascii')
        require(not os.path.lexists(args.output), 'output already exists')
        result.rename(args.output)
        print('Local candidate only. No device changes.', args.output)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group(required=True)
    for key in ('ipsw', 'images', 'trees'):
        group.add_argument('--' + key, type=Path)
    for key in ('stage0', 'jobs', 'keys', 'aea', 'daily', 'output'):
        cli.add_argument('--' + key, type=Path, required=key in ('daily', 'output'))
    cli.add_argument('--profile', choices=('daily', 'dsu'), required=True)
    cli.add_argument('--check', action='store_true')
    run(cli.parse_args())
