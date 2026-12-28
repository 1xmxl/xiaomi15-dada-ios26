#!/usr/bin/env python3
"""Build audio21-fix27z-safari.apfs from clean Codex baseline audio21-fix27x-safari.apfs.

Same `register_y.m` checks, PLUS the exact MobileContainerManager / LaunchServices
entitlements copied from `/bin/dada-register-apps` so `containermanagerd` no longer
rejects the probe with MIContainerManagerErrorDomain:55 (NOT_ENTITLED_FOR_OPERATION).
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
TARGET = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76/statusbar-telephony-firmware-wave76-net-hap-audio21-fix27z-safari.apfs'
BASE_SHA = 'ef0cd4991bbcff1f8cfaa07bc3e454d5f6fad7377039bc856947f0a0e875c624'

ENT = {
    'platform-application': True,
    'com.apple.private.security.no-container': True,
    'com.apple.private.MobileContainerManager.allowed': True,
    'com.apple.private.security.container-manager': True,
    'com.apple.private.security.storage.AppDataContainers': True,
    'com.apple.private.security.storage.Cryptex': True,
    'com.apple.lsapplicationworkspace.rebuildappdatabases': True,
    'com.apple.private.mobileinstall.allowedSPI': [
        'InstallForLaunchServices',
        'UninstallForLaunchServices',
    ],
}


def compile_helper(tmp: Path) -> bytes:
    src = HERE.parent / 'fix27y/register_y.m'
    ent = tmp / 'ent.plist'
    out = tmp / 'dada-register-webkit'
    ent.write_bytes(plistlib.dumps(ENT))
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

    with tempfile.TemporaryDirectory(prefix='dada-fix27z-') as td:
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
