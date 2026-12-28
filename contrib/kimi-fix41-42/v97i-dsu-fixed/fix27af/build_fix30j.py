#!/usr/bin/env python3
"""Build audio21-fix30j-gold.apfs from gold audio21-fix30d.apfs.

Clean single-change gold candidate:
  - Adds ONLY minimal /lib/libdada-mi-nopersona.dylib (v1, from fix27ab):
      swizzles -[MIDaemonConfiguration deviceHasPersonas] -> NO inside
      `lsd installd` only.
  - NO dada-wk-fix, NO regAppDict, NO _LSPrivateRebuild, NO entryForBundle hook.
  - Keeps inject.conf clean with `;` separator (3990 / 4095 B).
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

BASE = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30d.apfs'
TARGET = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30j-gold.apfs'

INJECT_PATH = '/etc/inject.conf'
INJECT_MAX = 4095
DYLIB_PATH = '/lib/libdada-mi-nopersona.dylib'
INJECT_ENTRY = '/redwood/lib/libdada-mi-nopersona.dylib lsd installd'


def compile_dylib(tmp: Path) -> bytes:
    src = HERE.parent / 'fix27ab/dada_mi_nopersona.m'
    out = tmp / 'libdada-mi-nopersona.dylib'
    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-Werror', '-fobjc-arc',
        '-dynamiclib', '-install_name', '/redwood/lib/libdada-mi-nopersona.dylib',
        '-o', str(out), str(src),
        '-framework', 'Foundation',
    ], check=True)
    subprocess.run(['codesign', '-s', '-', '--force', str(out)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out.read_bytes()


def main() -> None:
    if TARGET.exists():
        raise FileExistsError(f'Refusing to overwrite {TARGET}')
    sys.path.insert(0, str(HERE.parent))
    from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
    apfs.open_image = RawApfsFile

    with tempfile.TemporaryDirectory(prefix='dada-fix30j-') as td:
        work = Path(td)
        dylib_bytes = compile_dylib(work)
        vol, base_files = inventory(BASE)
        files = dict(base_files)

        im, iu, ig, inj = files[INJECT_PATH]
        inj_str = inj.decode('utf-8')
        sep = '' if (not inj_str or inj_str.endswith('\n') or inj_str.endswith(';')) else ';'
        new_inj = (inj_str + sep + INJECT_ENTRY).encode('utf-8')
        print(f'inject.conf: {len(inj)} -> {len(new_inj)} B / {INJECT_MAX} B limit')
        if len(new_inj) > INJECT_MAX:
            raise ValueError(f'inject.conf exceeds {INJECT_MAX} B: {len(new_inj)}')

        files[INJECT_PATH] = (im, iu, ig, new_inj)
        files[DYLIB_PATH] = (0o100755, 0, 0, dylib_bytes)

        apfs_work = work / 'apfs-work'
        apfs_work.mkdir()
        cand = work / TARGET.name
        build_ramdisk(cand, apfs_work, vol, files, compress=True)
        rb_vol, rb_files = inventory(cand)
        assert rb_vol == vol and rb_files == files
        raw = cand.read_bytes()
        TARGET.write_bytes(raw)
    print(f'WROTE {TARGET} ({len(raw)} B, sha256={sha256(raw).hexdigest()})')


if __name__ == '__main__':
    main()
