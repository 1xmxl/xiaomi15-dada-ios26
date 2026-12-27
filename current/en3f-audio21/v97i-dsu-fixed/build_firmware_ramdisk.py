"""Build the current statusbar/telephony RAM disk with the Mav25 firmware tree.

The statusbar RAM disks (60 MB) were rebuilt from a baseline that dropped the
`/726564776F6F64.../usr/local/standalone/firmware/Baseband/Mav25` tree, so
CommCenter never finds the baseband firmware.  The 193 MB wave76 package RAM
disk still carries that tree.  Merge the current userland files (telephony
jobs, updated abm-helper plist, inject.conf, statusbar/cellular dylibs) on top
of the package RAM disk and keep the firmware tree.
"""
import argparse
from hashlib import sha256
import os
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ramdisk import RawApfsFile, apfs, build_ramdisk, inventory

HASH_PREFIX = '726564776F6F64'


def merge(telephony_ramdisk, package_ramdisk, output):
    apfs.open_image = RawApfsFile
    report = output.with_suffix(output.suffix + '.json')
    for target in (output, report):
        if target.exists():
            raise FileExistsError(target)
    tele_name, current = inventory(telephony_ramdisk)
    name, base = inventory(package_ramdisk)
    if name != tele_name:
        raise ValueError(f'Volume names differ: {name!r} vs {tele_name!r}')
    firmware = [path for path in base if path.startswith('/' + HASH_PREFIX)]
    if not any(path.endswith('/usr/local/standalone/firmware/Baseband/Mav25/Info.plist')
               for path in firmware):
        raise ValueError('Package RAM disk has no Mav25 firmware tree')
    if any(path.startswith('/' + HASH_PREFIX) for path in current):
        raise ValueError('Current RAM disk already contains a Mav25 firmware tree')
    files = dict(base)
    replaced = {}
    for path, entry in current.items():
        if path not in files or files[path] != entry:
            replaced[path] = sha256(entry[3] or b'').hexdigest()
        files[path] = entry
    with TemporaryDirectory(dir=output.parent, prefix='firmware-ramdisk-') as temporary:
        work = Path(temporary)
        image = work / output.name
        build_ramdisk(image, work, name, files, compress=True)
        if inventory(image) != (name, files):
            raise ValueError('The merged APFS image did not preserve the expected files')
        os.link(image, output)
    proof = {
        'volume_name': name,
        'ramdisk_sha256': sha256(output.read_bytes()).hexdigest(),
        'ramdisk_size': output.stat().st_size,
        'firmware_entries': len(firmware),
        'replaced_from_current': replaced,
        'sources': {
            'telephony_ramdisk': telephony_ramdisk.name,
            'telephony_sha256': sha256(telephony_ramdisk.read_bytes()).hexdigest(),
            'package_ramdisk': package_ramdisk.name,
            'package_sha256': sha256(package_ramdisk.read_bytes()).hexdigest(),
        },
    }
    with report.open('x', encoding='utf-8') as stream:
        print(json.dumps(proof, indent=2), file=stream)
    print(f'{output} | {len(files)} APFS nodes | {len(firmware)} firmware nodes | '
          f'{proof["ramdisk_sha256"]}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for name in ('telephony_ramdisk', 'package_ramdisk', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    merge(args.telephony_ramdisk.resolve(), args.package_ramdisk.resolve(), args.output.resolve())
