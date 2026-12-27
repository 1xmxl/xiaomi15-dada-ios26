"""Offline APFS helpers for trusted, local build inputs. Never create host symlinks."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import stat
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'base-dada/userland/tools/apfs'))
import apfs
import mkapfs as mk


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(file):
    h = sha256()
    with file.open('rb') as stream:
        for block in iter(lambda: stream.read(4 << 20), b''):
            h.update(block)
    return h.hexdigest()


def new_output(path):
    require(not os.path.lexists(path), f'output already exists: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def volume(path):
    container = apfs.Container(path)
    try:
        require(container.nx['block_count'] * container.block_size == container.image.size,
                'expected an unpadded APFS container')
        vol, = container.volumes()
        yield vol
    finally:
        container.close()


def inode(vol, path):
    hit = vol.lookup(path)
    require(hit, 'missing APFS path: ' + path)
    return vol.inode(hit[0])


def directory(name):
    return mk.Node(name, stat.S_IFDIR | 0o755)


def put(root, path, node):
    *parents, name = path.strip('/').split('/')
    for part in parents:
        root = root.children.setdefault(part, directory(part))
        require(stat.S_ISDIR(root.mode), f'not a directory: {part}')
    node.name = name
    root.children[name] = node


def materialize(vol, path, scratch):
    """Store file bytes under numeric IDs. Paths, symlinks and owners stay in memory."""
    def copy(name, oid, parents):
        require(oid not in parents, 'cyclic APFS tree')
        src = vol.inode(oid)
        dst = mk.Node(name, src.mode)
        dst.uid, dst.gid = src.owner, src.group
        if src.is_reg:
            dst.source = scratch / str(oid)
            if not dst.source.exists():
                data = src.contents()
                require(len(data) == src.size, 'short APFS file: ' + name)
                dst.source.write_bytes(data)
        elif src.is_dir:
            for child, fid, _ in vol.dir_entries(oid):
                require(child not in ('', '.', '..') and '/' not in child and child not in dst.children,
                        'invalid or duplicate directory entry')
                dst.children[child] = copy(child, fid, parents | {oid})
        elif src.is_link:
            dst.target = src.symlink_target_bytes()
            require(dst.target, 'empty link: ' + name)
        else:
            raise ValueError('unsupported APFS record: ' + name)
        return dst
    return copy('', inode(vol, path).obj_id, set())


def write_image(root, name, output, check, compress=False, plain=()):
    new_output(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        image = Path(tmp) / output.name
        with tempfile.TemporaryFile(dir=tmp) as spool:
            v = mk.Volume(0, name, root, compress, 1683900000000000000, spool, plain)
            c = mk.Container([v], 256, output.name)
            c.layout()
            c.write(str(image))
        with volume(image) as vol:
            require(vol.volname == name, 'unexpected APFS volume')
            check(vol)
        os.link(image, output)
    print(digest(output), output)


def read_tree(path, name=''):
    """Read an already mounted input. Retain uid/gid, never descend through links."""
    st = path.lstat()
    if stat.S_ISDIR(st.st_mode):
        result = directory(name)
        result.mode = st.st_mode
        for item in path.iterdir():
            child = read_tree(item, item.name)
            if child is not None:
                result.children[item.name] = child
    else:
        result = mk.read_tree(path, name)
    if result is not None:
        result.uid, result.gid = st.st_uid, st.st_gid
    return result
