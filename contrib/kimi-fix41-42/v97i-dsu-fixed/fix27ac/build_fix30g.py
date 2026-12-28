#!/usr/bin/env python3
"""Build audio21-fix30g-webkit.apfs from gold audio21-fix30d.apfs.

Adds:
  - /lib/libdada-mi-nopersona.dylib (v2, injected into lsd, installd, and
    com.apple.MobileInstallationHelperService).
  - /bin/dada-wk-fix (runs in background from /etc/rc.jobs):
      At t=35s checks WebKit.{Networking,WebContent,GPU}; if any is -10814,
      triggers LSApplicationWorkspace._LSPrivateRebuildApplicationDatabasesForSystemApps:internal:user:(Y,Y,Y)
      ONCE so installd/lsd re-gather OS-cryptex ExtensionKit bundles with
      deviceHasPersonas == NO, then logs WK_CHECK r1 (+15s) and r2 (+35s).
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
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

BASE = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30d.apfs'
TARGET = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30g-webkit.apfs'

INJECT_PATH = '/etc/inject.conf'
INJECT_MAX = 4095
DYLIB_PATH = '/lib/libdada-mi-nopersona.dylib'
INJECT_ENTRY = '/redwood/lib/libdada-mi-nopersona.dylib lsd installd com.apple.MobileInstallationHelperService'

ENT = {
    'platform-application': True,
    'com.apple.private.security.no-container': True,
    'com.apple.lsapplicationworkspace.rebuildappdatabases': True,
    'com.apple.private.coreservices.canmanagecryptexes': True,
}

FIX_SRC = r'''
#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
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

static int wk_check_round(const char *tag) {
    Class cls = objc_getClass("LSApplicationExtensionRecord");
    SEL sel = sel_registerName("initWithBundleIdentifier:error:");
    int missing = 0;
    for (NSString *n in @[@"Networking", @"WebContent", @"GPU"]) {
        NSString *bid = [@"com.apple.WebKit." stringByAppendingString:n];
        NSError *e = nil;
        id alloc = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
        id rec = ((id (*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)(alloc, sel, bid, &e);
        char msg[200];
        if (rec != nil) {
            snprintf(msg, sizeof(msg), "%s %s FOUND", tag, bid.UTF8String);
        } else {
            missing++;
            snprintf(msg, sizeof(msg), "%s %s MISSING code=%ld", tag, bid.UTF8String, e ? (long)e.code : 0L);
        }
        wk_say(msg);
    }
    return missing;
}

int main(void) {
    @autoreleasepool {
        alarm(120);
        sleep(35);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        int miss0 = wk_check_round("pre");
        if (miss0 > 0) {
            Class wsCls = objc_getClass("LSApplicationWorkspace");
            id ws = wsCls ? ((id (*)(Class, SEL))objc_msgSend)(wsCls, sel_registerName("defaultWorkspace")) : nil;
            SEL rebSel = sel_registerName("_LSPrivateRebuildApplicationDatabasesForSystemApps:internal:user:");
            if (ws && [ws respondsToSelector:rebSel]) {
                BOOL ok = ((BOOL (*)(id, SEL, BOOL, BOOL, BOOL))objc_msgSend)(ws, rebSel, YES, YES, YES);
                char msg[128];
                snprintf(msg, sizeof(msg), "rebuild(Y,Y,Y) -> %d", ok ? 1 : 0);
                wk_say(msg);
            } else {
                wk_say("rebuild selector missing");
            }
            sleep(15);
            (void)wk_check_round("r1");
            sleep(20);
            (void)wk_check_round("r2");
        }
    }
    return 0;
}
'''


def compile_dylib(tmp: Path) -> bytes:
    src = HERE / 'dada_mi_nopersona_v2.m'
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


def compile_fix(tmp: Path) -> bytes:
    src = tmp / 'wk_fix.m'
    ent = tmp / 'ent.plist'
    out = tmp / 'dada-wk-fix'
    src.write_text(FIX_SRC, encoding='utf-8')
    ent.write_bytes(plistlib.dumps(ENT))
    subprocess.run([
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-Werror', '-fobjc-arc',
        '-o', str(out), str(src),
        '-framework', 'Foundation',
    ], check=True)
    subprocess.run(['codesign', '-s', '-', '--force', '--entitlements', str(ent), str(out)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out.read_bytes()


def main() -> None:
    if TARGET.exists():
        raise FileExistsError(f'Refusing to overwrite {TARGET}')
    sys.path.insert(0, str(HERE.parent))
    from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
    apfs.open_image = RawApfsFile

    with tempfile.TemporaryDirectory(prefix='dada-fix30g-') as td:
        work = Path(td)
        dylib_bytes = compile_dylib(work)
        fix_bytes = compile_fix(work)
        print(f'compiled {DYLIB_PATH}: {len(dylib_bytes)} B')
        print(f'compiled /bin/dada-wk-fix: {len(fix_bytes)} B')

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
        files['/bin/dada-wk-fix'] = (0o100755, 0, 0, fix_bytes)

        rm, ru, rg, rc = files['/etc/rc.jobs']
        line = b'/redwood/bin/dada-wk-fix &\n'
        if line not in rc:
            if b'\n' in rc:
                first, rest = rc.split(b'\n', 1)
                rc = (first + b'\n' + line + rest) if first.startswith(b'#!') else (line + rc)
            else:
                rc = line + rc
        files['/etc/rc.jobs'] = (rm, ru, rg, rc)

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
