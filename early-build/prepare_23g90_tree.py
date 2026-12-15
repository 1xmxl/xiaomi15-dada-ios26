"""Materialize iOS 26 build inputs and a source APFS metadata manifest."""

import argparse
import os
from pathlib import Path
import shutil
import stat


DYLD = Path('System/Library/Caches/com.apple.dyld')


def manifest(source, destination):
    count = 0
    with destination.open('w', encoding='utf-8', errors='surrogateescape') as output:
        for folder, dirs, files in os.walk(source, followlinks=False):
            for name in sorted(dirs + files):
                path = Path(folder) / name
                info = path.lstat()
                relative = path.relative_to(source).as_posix()
                fields = [f'{info.st_mode:o}', str(info.st_uid), str(info.st_gid), relative]
                if stat.S_ISLNK(info.st_mode):
                    fields.append(os.readlink(path))
                if any('\t' in field or '\n' in field for field in fields):
                    raise ValueError(f'Path cannot be represented in the APFS manifest: {relative!r}')
                output.write('\t'.join(fields) + '\n')
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('cryptex', type=Path)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--reuse-root', action='store_true',
                        help='reuse a previous rootfs copy that finished successfully')
    args = parser.parse_args()
    assert (args.root / 'sbin/launchd').is_file()
    system_cache = args.cryptex / DYLD
    caches = sorted(system_cache.glob('dyld_shared_cache_arm64e*'))
    assert len(caches) >= 86 and all(cache.stat().st_size for cache in caches)
    manifest_path = args.workspace / 'system.manifest'
    if manifest_path.exists():
        raise FileExistsError(manifest_path)
    manifest_part = manifest_path.with_suffix('.partial')
    root = args.workspace / 'rootfs'
    cryptex = args.workspace / 'cryptex'
    cache = args.workspace / 'cache-v53ap'
    if args.reuse_root:
        assert root.is_dir() and manifest_part.is_file()
    else:
        print('Source metadata entries:', manifest(args.root, manifest_part), flush=True)
        shutil.copytree(args.root, root, symlinks=True)
        print('Copied', root, flush=True)
    shutil.copytree(args.cryptex, cryptex, symlinks=True)
    print('Copied', cryptex, flush=True)
    cache.mkdir()
    for item in caches:
        path = (cryptex / DYLD) / item.name
        assert path.stat().st_size == item.stat().st_size
        os.link(path, cache / item.name)
    for name in ('sbin/launchd', 'System/Library/CoreServices/SystemVersion.plist'):
        assert (root / name).stat().st_size == (args.root / name).stat().st_size
    manifest_part.replace(manifest_path)
    print(f'Prepared {len(caches)} arm64e dyld cache files and root metadata', flush=True)


if __name__ == '__main__':
    main()
