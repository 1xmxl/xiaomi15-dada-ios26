#!/usr/bin/env python3
"""Build audio21-fix27y-safari.apfs from clean Codex baseline audio21-fix27x-safari.apfs.

Changes ONLY /bin/dada-register-webkit to `register_y.m`, which:
  1. Logs MIDaemonConfiguration.deviceHasPersonas + MIUserManagement.multiPersonaSADAppBundleIDsWithError:.
  2. Compares MIFileManager.realPathForURL:ifChildOfURL: for /System/Cryptexes/OS vs /private/preboot/Cryptexes/OS.
  3. Performs read-only dataContainerCreatingIfNeeded:NO checks on all 5 WebKit extensions.
  4. Invokes +[MILaunchServicesDatabaseGatherer entryForBundle:inContainer:forPersona:withError:]
     (which 27x skipped when needsDataContainer==YES) to expose the exact NSError/underlying cause.
  5. Preserves audio21-fix27x-safari.apfs (ef0cd499...) untouched; zero DRM/anisette changes.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
BASE = WORKSPACE / 'codex-baseline-20261227/ramdisks/audio21-fix27x-safari.apfs'
TARGET = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27y-safari.apfs'
BASE_SHA = 'ef0cd4991bbcff1f8cfaa07bc3e454d5f6fad7377039bc856947f0a0e875c624'


def compile_helper(tmp: Path) -> bytes:
    src = HERE / 'register_y.m'
    ent = tmp / 'ent.plist'
    out = tmp / 'dada-register-webkit'
    ent.write_bytes(plistlib.dumps({}))
    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-Werror', '-fobjc-arc',
        '-o', str(out), str(src),
        '-framework', 'Foundation', '-framework', 'CoreFoundation',
    ], check=True)
    subprocess.run([
        'codesign', '-s', '-', '--force', '--entitlements', str(ent), str(out),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out.read_bytes()


def main() -> None:
    if sha256(BASE.read_bytes()).hexdigest() != BASE_SHA:
        raise ValueError(f'Unexpected base SHA-256: {BASE}')
    if TARGET.exists():
        raise FileExistsError(f'Refusing to overwrite {TARGET}')

    sys.path.insert(0, str(HERE.parent))
    from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
    apfs.open_image = RawApfsFile

    with tempfile.TemporaryDirectory(prefix='dada-fix27y-') as td:
        work = Path(td)
        helper_bytes = compile_helper(work)
        print(f'compiled /bin/dada-register-webkit: {len(helper_bytes)} B sha256={sha256(helper_bytes).hexdigest()[:16]}')

        vol, base_files = inventory(BASE)
        files = dict(base_files)
        m, u, g, _old = files['/bin/dada-register-webkit']
        files['/bin/dada-register-webkit'] = (m, u, g, helper_bytes)
        assert {k for k in files if files[k] != base_files[k]} == {'/bin/dada-register-webkit'}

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
