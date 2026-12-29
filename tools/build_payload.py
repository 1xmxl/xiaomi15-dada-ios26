"""Reassemble the V97i reference or a local development XNUP. No device operations."""
import argparse
from copy import copy
from hashlib import sha256
from pathlib import Path
import stat
import struct
import tempfile

from build_v97i_dsu import build as dsu
from check_v97i import REF, unpack
from dada_apfs import digest, inode, materialize, new_output, require, volume, write_image


def reference(file):
    raw = file.read_bytes()
    require(sha256(raw).hexdigest() == REF['payloads']['daily']['sha256'], 'wrong daily XNUP')
    return raw


def assemble(raw, profile, kernel=None, ram=None):
    require(profile in ('daily', 'dsu'), 'unknown storage profile')
    template = dsu(raw) if profile == 'dsu' else raw
    parts = unpack(template)
    if kernel:
        data = kernel.read_bytes()
        require(data[:16] == parts['kernel'][:16] and len(data) >= 32, 'expected raw arm64e kernel')
        parts['kernel'] = data
    if ram:
        with volume(ram) as vol:
            require(not vol.lookup('/sbin/launchd.ios'), 'expected RAM disk, not System')
            for path in ('/sbin/init', '/sbin/launchd'):
                item = inode(vol, path)
                require(item.is_reg and item.size and item.mode & 0o111, 'invalid ' + path)
        parts['ramdisk'] = ram.read_bytes()
    body = bytearray()
    for name, data in parts.items():
        body += struct.pack('<16sII', name.encode('ascii'), len(data), 0)
        body += data
        body += bytes(-len(data) % 16)
    body += bytes(24)
    result = struct.pack('<4sI', b'XNUP', len(body)) + body
    require(unpack(result) == parts, 'XNUP round trip failed')
    if not kernel and not ram:
        require(result == template, 'reference round trip failed')
    return result


def repack(ram, output, replacements, *, library_copies=()):
    new_output(output)
    require(digest(ram) == REF['payloads']['daily']['ramdisk'], 'wrong daily RAM disk')
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        with volume(ram) as vol:
            root = materialize(vol, '/', Path(tmp))
            label = vol.volname
        for entry in replacements:
            dest, sep, src = entry.partition('=')
            require(sep and dest.startswith('/') and Path(src).is_file(), 'use /path=local-file')
            item = root
            for part in dest[1:].split('/'):
                require(part in item.children, 'unknown RAM path: ' + dest)
                item = item.children[part]
            require(stat.S_ISREG(item.mode), 'expected regular RAM file')
            item.source = Path(src)

        for original, short in library_copies:
            libs = root.children["lib"].children
            require(original in libs and stat.S_ISREG(libs[original].mode) and
                    short not in libs and short.endswith(".dylib") and short[:-6].isalnum(),
                    "invalid library copy")
            libs[short] = copy(libs[original])
            libs[short].name = short

        def check(vol):
            def compare(node, oid):
                actual = vol.inode(oid)
                require((node.mode, node.uid, node.gid) == (actual.mode, actual.owner, actual.group),
                        'metadata mismatch: ' + node.name)
                if actual.is_dir:
                    entries = {name: fid for name, fid, _ in vol.dir_entries(oid)}
                    require(entries.keys() == node.children.keys(), 'directory mismatch')
                    for name, fid in entries.items():
                        compare(node.children[name], fid)
                else:
                    data = node.target if actual.is_link else Path(node.source).read_bytes()
                    require(actual.contents() == data, 'content mismatch: ' + node.name)
            compare(root, inode(vol, '/').obj_id)
        write_image(root, label, output, check, compress=True, plain=('fw',))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest='action', required=True)
    split = subs.add_parser('split')
    split.add_argument('daily', type=Path)
    split.add_argument('directory', type=Path)
    ram = subs.add_parser('ram')
    ram.add_argument('original', type=Path)
    ram.add_argument('output', type=Path)
    ram.add_argument('--replace', action='append', default=[])
    pack = subs.add_parser('pack')
    pack.add_argument('daily', type=Path)
    pack.add_argument('output', type=Path)
    pack.add_argument('--profile', choices=['daily', 'dsu'], required=True)
    pack.add_argument('--kernel', type=Path)
    pack.add_argument('--ram', type=Path)
    args = cli.parse_args()
    if args.action == 'ram':
        repack(args.original, args.output, args.replace)
    elif args.action == 'split':
        parts = unpack(reference(args.daily))
        args.directory.mkdir(parents=True)
        for key, filename in [('kernel', 'kernel'), ('ramdisk', 'daily.apfs')]:
            with (args.directory / filename).open('xb') as stream:
                stream.write(parts[key])
    else:
        new_output(args.output)
        result = assemble(reference(args.daily), args.profile, args.kernel, args.ram)
        with args.output.open('xb') as stream:
            stream.write(result)
        print(digest(args.output), args.output)


if __name__ == '__main__':
    main()
