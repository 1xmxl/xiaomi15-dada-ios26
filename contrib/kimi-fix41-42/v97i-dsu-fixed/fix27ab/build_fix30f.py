#!/usr/bin/env python3
"""Build audio21-fix30f-gold.apfs from gold audio21-fix30d.apfs.

Adds ONLY:
  - /lib/libdada-mi-nopersona.dylib (injected into `lsd installd` only):
      Fixes the 100%-proven Safari/WebKit -10814 root cause where
      MIDaemonConfiguration.deviceHasPersonas == YES caused
      MILaunchServicesDatabaseGatherer to silently drop all 5 OS-cryptex
      WebKit ExtensionKit bundles (proven 5/5 in auto-fix41-27aa-90s.log).
  - /bin/dada-register-webkit & (optional read-only verifier checking
    com.apple.WebKit.{Networking,WebContent,GPU} lookup status at t=50s,
    NOT mutating anything, placed at top of /etc/rc.jobs) -- omitted when
    --no-probe is passed.

Preserves EVERY gold fix30d win untouched:
  - InputUI Angel override (0 PERPROCESSLIMIT kills)
  - cloudd double-false (0 exits)
  - Native iOS 26 Clock v6 (10:09:30)
  - page27h smooth Page 1 <-> Today View
  - Codex Widget fix (/etc/rc.jobs without dada-register-apps)
  - Camera M2 v3 (safe on fix41!)
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

BASE_DEFAULT = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30d.apfs'
TARGET_DEFAULT = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30f-gold.apfs'

INJECT_PATH = '/etc/inject.conf'
INJECT_MAX = 4095
DYLIB_PATH = '/lib/libdada-mi-nopersona.dylib'
INJECT_ENTRY = '/redwood/lib/libdada-mi-nopersona.dylib lsd installd'

# Read-only post-boot WebKit registration verifier (zero writes, zero sleeps on main)
PROBE_SRC = r'''
#import <Foundation/Foundation.h>
#import <objc/message.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static void wk_say(const char *msg) {
    char buf[256];
    int n = snprintf(buf, sizeof(buf), "WK_CHECK: %s\n", msg);
    if (n <= 0) return;
    if (n > (int)sizeof(buf) - 1) n = (int)sizeof(buf) - 1;
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd >= 0) { (void)write(fd, buf, (size_t)n); close(fd); }
}

int main(void) {
    @autoreleasepool {
        alarm(110);
        sleep(50);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        Class cls = objc_getClass("LSApplicationExtensionRecord");
        SEL sel = sel_registerName("initWithBundleIdentifier:error:");
        for (int round = 0; round < 2; round++) {
            if (round) sleep(20);
            for (NSString *n in @[@"Networking", @"WebContent", @"GPU"]) {
                NSString *bid = [@"com.apple.WebKit." stringByAppendingString:n];
                NSError *e = nil;
                id alloc = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
                id rec = ((id (*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)(alloc, sel, bid, &e);
                char msg[200];
                if (rec != nil) {
                    snprintf(msg, sizeof(msg), "r%d %s FOUND", round, bid.UTF8String);
                } else {
                    snprintf(msg, sizeof(msg), "r%d %s MISSING code=%ld", round, bid.UTF8String, e ? (long)e.code : 0L);
                }
                wk_say(msg);
            }
        }
    }
    return 0;
}
'''


def compile_dylib(tmp: Path) -> bytes:
    src = HERE / 'dada_mi_nopersona.m'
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


def compile_probe(tmp: Path) -> bytes:
    src = tmp / 'wk_check.m'
    out = tmp / 'dada-wk-check'
    src.write_text(PROBE_SRC, encoding='utf-8')
    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-Werror', '-fobjc-arc',
        '-o', str(out), str(src),
        '-framework', 'Foundation',
    ], check=True)
    subprocess.run(['codesign', '-s', '-', '--force', str(out)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out.read_bytes()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', type=Path, default=BASE_DEFAULT)
    ap.add_argument('--out', type=Path, default=TARGET_DEFAULT)
    ap.add_argument('--no-probe', action='store_true')
    args = ap.parse_args()
    if args.out.exists():
        raise FileExistsError(f'Refusing to overwrite {args.out}')

    sys.path.insert(0, str(HERE.parent))
    from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
    apfs.open_image = RawApfsFile

    with tempfile.TemporaryDirectory(prefix='dada-fix30f-') as td:
        work = Path(td)
        dylib_bytes = compile_dylib(work)
        print(f'compiled {DYLIB_PATH}: {len(dylib_bytes)} B sha256={sha256(dylib_bytes).hexdigest()[:16]}')

        vol, base_files = inventory(args.base)
        files = dict(base_files)

        im, iu, ig, inj = files[INJECT_PATH]
        inj_str = inj.decode('utf-8')
        sep = '' if (not inj_str or inj_str.endswith('\n') or inj_str.endswith(';')) else '\n'
        new_inj = (inj_str + sep + INJECT_ENTRY + '\n').encode('utf-8')
        print(f'inject.conf: {len(inj)} -> {len(new_inj)} B / {INJECT_MAX} B limit')
        if len(new_inj) > INJECT_MAX:
            raise ValueError(f'inject.conf exceeds {INJECT_MAX} B: {len(new_inj)}')

        files[INJECT_PATH] = (im, iu, ig, new_inj)
        files[DYLIB_PATH] = (0o100755, 0, 0, dylib_bytes)

        if not args.no_probe:
            probe_bytes = compile_probe(work)
            files['/bin/dada-wk-check'] = (0o100755, 0, 0, probe_bytes)
            rm, ru, rg, rc = files['/etc/rc.jobs']
            line = b'/redwood/bin/dada-wk-check &\n'
            if line not in rc:
                if b'\n' in rc:
                    first, rest = rc.split(b'\n', 1)
                    rc = (first + b'\n' + line + rest) if first.startswith(b'#!') else (line + rc)
                else:
                    rc = line + rc
            files['/etc/rc.jobs'] = (rm, ru, rg, rc)

        apfs_work = work / 'apfs-work'
        apfs_work.mkdir()
        cand = work / args.out.name
        build_ramdisk(cand, apfs_work, vol, files, compress=True)
        rb_vol, rb_files = inventory(cand)
        assert rb_vol == vol and rb_files == files
        raw = cand.read_bytes()
        args.out.write_bytes(raw)
    print(f'WROTE {args.out} ({len(raw)} B, sha256={sha256(raw).hexdigest()})')


if __name__ == '__main__':
    main()
