"""Build an offline DSU candidate without the unavailable UWB Mach services."""

import argparse
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path
import plistlib
import shutil
import struct
import sys
import zlib


BASE = 'ac5b51b6bacbafb31e8407cdbebc8d05a71993abd3d77dc7dca8fd58504dd241'
JOB = '/System/Library/LaunchDaemons/com.apple.nearbyd.plist'
JOB_SHA256 = 'f94880730e86e79c37ab9bb9ac55469823298d107d6212c18158ae9074dbb015'
MACH_SERVICES_DICTIONARY = 281


@dataclass(frozen=True)
class BlockEdit:
    byte_offset: int
    before: bytes
    after: bytes


class Raw:
    def __init__(self, path):
        self.file = path.open('rb')
        self.size = self.file.seek(0, 2)

    def read(self, offset, length):
        self.file.seek(offset)
        return self.file.read(length)

    def close(self):
        self.file.close()


def disable_mach_activation(original):
    if sha256(original).hexdigest() != JOB_SHA256:
        raise ValueError('Unexpected iOS launchd service configuration')
    job = plistlib.loads(original)
    if (job.get('Label') != 'com.apple.nearbyd' or any(name in job for name in
            ('RunAtLoad', 'KeepAlive', 'LaunchEvents', 'Sockets', 'LaunchOnlyOnce'))):
        raise ValueError('Unexpected launchd activation options')
    p = MACH_SERVICES_DICTIONARY
    if original[p] != 0xD7:
        raise ValueError('Expected a dictionary of seven Mach services')
    updated = original[:p] + b'\xd0' + original[p + 1:]
    if plistlib.loads(updated) != {**job, 'MachServices': {}}:
        raise ValueError('Unexpected plist difference')
    return updated


def compressed_job(original, updated, levels=(1,)):
    # Leave the APFS record and inode sizes intact. Match the source's inline
    # xattr length using a valid zlib stream including its checksum.
    size = len(original) - 16
    for level in levels:
        for split in range(len(updated)):
            compressor = zlib.compressobj(level)
            packed = compressor.compress(updated[:split])
            if split:
                packed += compressor.flush(zlib.Z_SYNC_FLUSH)
            packed += compressor.compress(updated[split:]) + compressor.flush()
            if len(packed) == size:
                if zlib.decompress(packed) != updated:
                    raise ValueError('Compressed plist round-trip failed')
                return original[:16] + packed
    raise ValueError('No exact-size inline compression was found')


def prepare(apfs, image, path, transform, levels):
    container = apfs.Container(image)
    try:
        volume, = container.volumes()
        if volume.sealed or not volume.lookup(path):
            raise ValueError('Expected the unsealed DSU System volume')
        inode = volume.inode(volume.lookup(path)[0])
        if not inode.is_reg or inode.nlink != 1 or inode.bsd_flags != 0x20 or inode.protection_class:
            raise ValueError('Unexpected launchd job inode')
        attr_flags, attr = inode.xattrs['com.apple.decmpfs']
        original = inode.contents()
        if (attr_flags != apfs.XATTR_DATA_EMBEDDED or
                struct.unpack_from('<IIQ', attr) != (apfs.DECMPFS_MAGIC, 3, len(original))):
            raise ValueError('Expected the inline zlib launchd job')
        updated = transform(original)
        if len(updated) != len(original):
            raise ValueError('The inline record keeps the original uncompressed size')
        replacement = compressed_job(attr, updated, levels)
        (key, value), = volume.records(inode.obj_id, apfs.TYPE_XATTR)
        node = volume.tree.root
        want = (inode.obj_id, apfs.TYPE_XATTR)
        while not node.is_leaf:
            index = 0
            for j in range(node.nkeys):
                word, = struct.unpack_from('<Q', node.key(j), 0)
                if (word & apfs.OBJ_ID_MASK, word >> apfs.OBJ_TYPE_SHIFT) < want:
                    index = j
                else:
                    break
            node = volume.tree.child(node, index)
        if not any(node.entry(i) == (key, value) for i in range(node.nkeys)):
            raise ValueError('The pinned launchd xattr is not in its expected leaf')
        if value[4:] != attr or node.blk.count(value) != 1:
            raise ValueError('Unexpected inline launchd record layout')
        changed = bytearray(node.blk.replace(value, value[:4] + replacement, 1))
        struct.pack_into('<Q', changed, 0, apfs.fletcher64(changed[8:]))
        return BlockEdit(node.addr * container.block_size, node.blk, bytes(changed)), updated
    finally:
        container.close()


def build_candidate(description, path, transform, levels=(1,)):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('apfs_tools', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    if args.candidate.exists() or args.candidate.resolve() == args.source.resolve():
        parser.error('candidate already exists')
    sys.path.insert(0, str(args.apfs_tools))
    import apfs
    apfs.open_image = Raw
    with args.source.open('rb') as inp:
        if file_digest(inp, 'sha256').hexdigest() != BASE:
            raise ValueError('This candidate needs the exact installed DSU source')
    edit, updated = prepare(apfs, args.source, path, transform, levels)
    staging = args.candidate.with_suffix('.apfs.building')
    with args.source.open('rb') as inp, staging.open('xb') as out:
        shutil.copyfileobj(inp, out, 8 << 20)
    with staging.open('r+b') as out:
        out.seek(edit.byte_offset)
        if out.read(len(edit.before)) != edit.before:
            raise ValueError('Copied APFS block did not match original')
        out.seek(edit.byte_offset)
        out.write(edit.after)
    test = apfs.Container(staging)
    try:
        volume, = test.volumes()
        if volume.inode(volume.lookup(path)[0]).contents() != updated:
            raise ValueError('Patched launchd job did not read back')
    finally:
        test.close()
    original = sha256()
    patched = sha256()
    changed = False
    with args.source.open('rb') as a, staging.open('rb') as b:
        index = 0
        while left := a.read(1 << 20):
            right = b.read(1 << 20)
            original.update(left)
            patched.update(right)
            if left != right:
                at = edit.byte_offset - index
                if (changed or not 0 <= at <= len(left) - len(edit.before) or
                        left[at:at + len(edit.before)] != edit.before or
                        right != left[:at] + edit.after + left[at + len(edit.before):]):
                    raise ValueError('Unexpected change outside the selected APFS block')
                changed = True
            index += len(left)
        if b.read(1) or original.hexdigest() != BASE or not changed:
            raise ValueError('Unexpected image differences')
    staging.replace(args.candidate)
    print(f'{patched.hexdigest()}  {args.candidate.name}')
    print(f'Only one APFS block changed, offset={edit.byte_offset:#x}, MiB={edit.byte_offset >> 20}')


if __name__ == '__main__':
    build_candidate(__doc__, JOB, disable_mach_activation)
