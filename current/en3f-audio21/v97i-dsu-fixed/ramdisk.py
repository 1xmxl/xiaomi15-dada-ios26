"""APFS helpers from the en3f build, using the repository's APFS tools."""
from contextlib import closing, nullcontext
from pathlib import Path
import sys
from tempfile import TemporaryFile

TOOLS = Path(__file__).resolve().parents[3] / 'base-dada/userland/tools/apfs'
sys.path.insert(0, str(TOOLS))
import apfs
import mkapfs


class RawApfsFile:
    def __init__(self, path):
        self.stream = open(path, 'rb')

    def read(self, offset, length):
        self.stream.seek(offset)
        return self.stream.read(length)

    def close(self):
        self.stream.close()


def inventory(image):
    with closing(apfs.Container(image)) as container:
        volume, = container.volumes()
        files = {}
        for path, _, ident, _ in apfs.walk(volume, apfs.ROOT_DIR_INO_NUM):
            inode = volume.inode(ident)
            if inode is None or not (inode.is_dir or inode.is_reg or inode.is_link):
                raise ValueError(f'Unexpected inode at {path}')
            supported_attrs = {apfs.SYMLINK_EA_NAME} if inode.is_link else (
                {apfs.DECMPFS_XATTR_NAME, apfs.RSRC_FORK_XATTR_NAME} if inode.is_reg else set())
            if set(inode.xattrs) - supported_attrs or (not inode.is_dir and inode.nlink != 1):
                raise ValueError(f'Cannot preserve all metadata at {path}')
            data = None if inode.is_dir else inode.contents()
            files[path] = (inode.mode, inode.owner, inode.group, data)
        return volume.volname, files


def build_ramdisk(target, workspace, name, files, *, compress=False, plain=()):
    root = mkapfs.Node('', 0o40755)
    directories = {'': root}
    for index, (path, (mode, owner, group, data)) in enumerate(sorted(files.items())):
        parent, _, leaf = path.rpartition('/')
        source = None
        link = data if mode & apfs.S_IFMT == apfs.S_IFLNK else None
        if mode & apfs.S_IFMT == apfs.S_IFREG:
            source = workspace / f'file-{index}'
            source.write_bytes(data)
        node = mkapfs.Node(leaf, mode, source=source, target=link)
        node.uid, node.gid = owner, group
        directories[parent].children[leaf] = node
        if mode & apfs.S_IFMT == apfs.S_IFDIR:
            directories[path] = node
    with (TemporaryFile(dir=workspace) if compress else nullcontext()) as spool:
        volume = mkapfs.Volume(0, name, root, compress, 1683900000 * 1000000000, spool, plain)
        container = mkapfs.Container([volume], 256, target.name)
        container.layout()
        container.write(target)
