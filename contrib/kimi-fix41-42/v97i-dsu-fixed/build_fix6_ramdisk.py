"""Build audio21-fix6.apfs on top of proven-stable audio21-fix5.apfs:
- Keeps fix5's lean Jetsam limits (0 SB restarts, 0 WRM loops, 35.1C idle!).
- Adds 09-widgets' codesign-verified libredwood26_chrono.dylib (PassbookLockedWidgets + DockKit).
"""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
PATCHES = WORKSPACE / 'patches-overnight'
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix5.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix6.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    chrono_new = (PATCHES / '09-widgets/build/libredwood26_chrono.dylib').read_bytes()
    cm, cu, cg, _ = files['/lib/libredwood26_chrono.dylib']
    files['/lib/libredwood26_chrono.dylib'] = (cm, cu, cg, chrono_new)
    print(f'updated libredwood26_chrono.dylib ({len(chrono_new)} B, sha256={sha256(chrono_new).hexdigest()})')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix6-ramdisk-') as temp:
        build_ramdisk(OUTPUT, Path(temp), volume_name, files, compress=True)
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={sha256(OUTPUT.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
