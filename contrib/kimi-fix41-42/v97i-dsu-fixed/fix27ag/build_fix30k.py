#!/usr/bin/env python3
"""Build audio21-fix30k-safari.apfs from gold audio21-fix30d.apfs.

Adds unified /lib/libdada-wk.dylib (injected into lsd, installd, MobileSafari,
extensionkitservice, runningboardd; inject.conf ~4026 / 4095 B):
  1. lsd/installd: MIDaemonConfiguration.deviceHasPersonas -> NO
  2. MobileSafari/extensionkitservice/runningboardd/lsd:
     LSApplicationExtensionRecord initWithBundleIdentifier:error: fallback to
     initWithURL:error: for the 5 com.apple.WebKit.* cryptex bundles.
Zero changes to SpringBoard, backboardd, WidgetRenderer, chronod, or camera.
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
TARGET = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30k-safari.apfs'

INJECT_PATH = '/etc/inject.conf'
INJECT_MAX = 4095
DYLIB_PATH = '/lib/libdada-wk.dylib'
INJECT_ENTRY = '/redwood/lib/libdada-wk.dylib lsd installd MobileSafari extensionkitservice runningboardd'


def compile_dylib(tmp: Path) -> bytes:
    src = HERE / 'dada_wk.m'
    out = tmp / 'libdada-wk.dylib'
    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-Werror', '-fno-objc-arc',
        '-dynamiclib', '-install_name', '/redwood/lib/libdada-wk.dylib',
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

    with tempfile.TemporaryDirectory(prefix='dada-fix30k-') as td:
        work = Path(td)
        dylib_bytes = compile_dylib(work)
        print(f'compiled {DYLIB_PATH}: {len(dylib_bytes)} B')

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
