"""Build a separate Xiaomi 15 DSU image with reduced resources."""
import argparse
from collections import Counter
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


FOREIGN_ASSETS = ('System', 'Library', 'LinguisticData')
APPLE_FIRMWARE = (
    ('usr', 'standalone', 'firmware'), ('usr', 'standalone', 'update'),
    ('usr', 'share', 'firmware'),
)
KEEP_APPS = ('Preferences.app', 'MobileSafari.app', 'RedwoodTriangle.app')
OPTIONAL_APPS = frozenset(('AppleVisionPro.app', 'Books.app', 'Podcasts.app', 'Stocks.app'))
REQUIRED = (
    'sbin/launchd', 'sbin/launchd.ios', 'usr/libexec/backboardd',
    'System/Library/CoreServices/SpringBoard.app/SpringBoard',
    'System/Library/LaunchDaemons/com.apple.SpringBoard.plist',
    'System/Library/LaunchDaemons/com.apple.backboardd.plist',
    'System/Library/LaunchDaemons/com.apple.nsurlsessiond.plist',
    'System/Library/LaunchDaemons/com.apple.dmd.plist',
    'System/Library/Extensions/RedwoodMetal.bundle',
    'System/Cryptexes/OS/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64e',
    'System/Cryptexes/App/usr/libexec/browserkitd',
    'private/preboot/Cryptexes/ExclaveOS/System/ExclaveKit/System/Library/Frameworks/'
    'SILManagerComponent.framework/secureindicatorassets/cursor.bin',
)


def retained_language(value):
    normalized = value.casefold().replace('_', '-')
    return normalized in {'base', 'english', 'root', 'latn', 'cyrl'} or (
        normalized.split('-', 1)[0] in {'en', 'zh', 'yue'}
    )


def exclusion(path):
    parts = path.parts
    if parts[:2] == ('private', 'preboot'):
        return None
    if len(parts) >= 2 and parts[0] == 'Applications' and parts[1] in OPTIONAL_APPS:
        return 'optional-apps'
    if any(parts[:len(prefix)] == prefix for prefix in APPLE_FIRMWARE):
        return 'apple-hardware-firmware'
    if path.name.startswith('dyld_shared_cache_') and path.suffix == '.symbols':
        return 'dyld-debug-symbols'
    if any(name.endswith('.lproj') and not retained_language(name[:-6]) for name in parts):
        return 'foreign-localizations'
    if parts[:3] == FOREIGN_ASSETS and len(parts) > 3:
        item = parts[3]
        if item.startswith('RequiredAssets_') and item.endswith('.bundle'):
            if not retained_language(item.removeprefix('RequiredAssets_').removesuffix('.bundle')):
                return 'foreign-linguistic-assets'
        elif item.islower() and len(item) in (2, 3) and not retained_language(item):
            return 'foreign-linguistic-assets'
    if parts[:3] == ('System', 'Library', 'ImagingNetworks') or path.suffix.casefold() == '.hwx':
        return 'apple-neural-accelerator'
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('mkapfs', type=Path)
    args = parser.parse_args()
    source, manifest, workspace, destination, mkapfs = (
        args.source, args.manifest, args.workspace, args.destination, args.mkapfs
    )
    assert source.is_dir() and manifest.is_file()
    assert not destination.exists() and not workspace.exists()
    destination.parent.mkdir(parents=True, exist_ok=True)
    workspace.mkdir()
    tree = workspace / 'system'
    counts = Counter()
    sizes = Counter()

    def collect(path, reason):
        info = path.lstat()
        if stat.S_ISREG(info.st_mode):
            counts[reason] += 1
            sizes[reason] += info.st_size
        elif stat.S_ISDIR(info.st_mode):
            for child in path.iterdir():
                collect(child, reason)

    def ignore(folder, names):
        parent = Path(folder).relative_to(source)
        omitted = []
        for name in names:
            relative = parent / name
            reason = exclusion(relative)
            if reason is not None:
                collect(source / relative, reason)
                omitted.append(name)
        return omitted

    for name in REQUIRED:
        assert os.path.lexists(source / name) and exclusion(Path(name)) is None, name
    shutil.copytree(source, tree, symlinks=True, copy_function=os.link, ignore=ignore)
    for name in REQUIRED:
        assert os.path.lexists(tree / name), name
    for app in KEEP_APPS:
        assert (tree / 'Applications' / app / 'Info.plist').is_file(), app
    lean_manifest = workspace / 'system.manifest'
    with manifest.open('rb') as original, lean_manifest.open('wb') as filtered:
        for line in original:
            fields = line.rstrip(b'\n').split(b'\t')
            if len(fields) >= 4 and exclusion(Path(os.fsdecode(fields[3]))) is None:
                filtered.write(line)
    report = destination.parent / 'removed-resources.tsv'
    with report.open('w') as file:
        file.write('category\tfiles\tbytes\n')
        for reason in sorted(counts):
            file.write(f'{reason}\t{counts[reason]}\t{sizes[reason]}\n')
        file.write(f'total\t{sum(counts.values())}\t{sum(sizes.values())}\n')
    print(report.read_text(), flush=True)
    temporary = destination.with_suffix('.apfs.building')
    assert not temporary.exists() and not temporary.with_suffix('.building.spool').exists()
    subprocess.run([sys.executable, str(mkapfs), '-z', '-o', str(temporary),
                    f'System={tree},manifest={lean_manifest}'], check=True)
    temporary.replace(destination)
    print(destination, destination.stat().st_size, flush=True)


if __name__ == '__main__':
    main()

