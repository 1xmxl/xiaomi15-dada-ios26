"""Build audio21-fix22.apfs on top of audio21-fix21.apfs.

Fixes the Apple logo hang regression caught on fix27 + fix21:
- Removes `/redwood/lib/libhakios-mad.dylib` from `/etc/inject.conf` (and deletes
  `/lib/libhakios-mad.dylib`), which caused `mobileactivationd` to crash with SIGABRT
  every 10 s (125-135 ms lifetime) and blocked SpringBoard past the Apple logo.
- Keeps ALL verified fix21 wins intact: `libdada-ca-filter.dylib` (CA_DISABLE_FILTER_MERGING=1),
  `redwood-metal-primer`, `AegirPoster` XR10->BGRA8 fix, `libdada-anim-ease.dylib`,
  `SBRendererService` 400/400/192 prio=120, ARC-safe `lsfix`, `mobile`-owned `m2v` cache dirs,
  `_rw_schedule_samples` ret, `+14 nofp`, 5 plist cleanups, 9-axis compass + auto-rotation + level.
"""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SOURCE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix21.apfs'
OUTPUT = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix22.apfs'

sys.path.insert(0, str(HERE))
from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402


def main():
    if OUTPUT.exists():
        OUTPUT.unlink()
    apfs.open_image = RawApfsFile
    volume_name, files = inventory(SOURCE)

    files.pop('/lib/libhakios-mad.dylib', None)

    ic_path = '/etc/inject.conf'
    im, iu, ig, iraw = files[ic_path]
    entries = [e for e in iraw.decode('utf-8').rstrip('\n').split(';') if e.strip()]
    kept = [e for e in entries if not e.startswith('/redwood/lib/libhakios-mad.dylib')]
    assert len(kept) == len(entries) - 1, 'expected exactly one libhakios-mad.dylib entry'
    ic_out = (';'.join(kept) + '\n').encode('utf-8')
    files[ic_path] = (im, iu, ig, ic_out)
    print(f'removed libhakios-mad.dylib from {ic_path} ({len(iraw)} -> {len(ic_out)} B)')

    with TemporaryDirectory(dir=OUT_DIR, prefix='fix22-ramdisk-') as temp:
        apfs_work = Path(temp) / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(OUTPUT, apfs_work, volume_name, files, compress=True)

    _, out_files = inventory(OUTPUT)
    assert '/lib/libhakios-mad.dylib' not in out_files
    assert 'libhakios-mad.dylib' not in out_files[ic_path][3].decode('utf-8')
    assert '/lib/libdada-ca-filter.dylib' in out_files
    assert '/lib/libdada-anim-ease.dylib' in out_files
    assert '/bin/redwood-metal-primer' in out_files

    out_sha = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f'WROTE {OUTPUT} ({OUTPUT.stat().st_size} bytes, sha256={out_sha})')


if __name__ == '__main__':
    main()
