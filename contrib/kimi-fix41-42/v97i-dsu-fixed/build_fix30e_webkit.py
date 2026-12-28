#!/usr/bin/env python3
"""Build audio21-fix30e.apfs from gold audio21-fix30d.apfs.

Adds ONLY a tiny non-blocking root helper `/redwood/bin/dada-register-webkit` launched
in the background from `/etc/rc.jobs` so it registers the 3 OS-cryptex WebKit ExtensionKit
bundles directly with `lsd` (without restoring the old `dada-register-apps` full scan
that slowed down widgets).

Preserves every gold fix30d win untouched:
  - InputUI Angel override (0 PERPROCESSLIMIT kills)
  - cloudd double-false (0 exits)
  - Native iOS 26 Clock v6 (10:09:30)
  - page27h smooth Page 1 <-> Today View
  - Codex Widget fix (/etc/rc.jobs without dada-register-apps)
  - Camera M2 v3
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'

BASE = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30d.apfs'
TARGET = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30e.apfs'

sys.path.insert(0, str(HERE))
import patch_safari_webkit as ps  # noqa: E402

HELPER_SRC = r'''
#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static void wk_log(const char *msg) {
    char buf[512];
    int n = snprintf(buf, sizeof(buf), "DADA_WEBKIT: %s\n", msg);
    if (n <= 0) return;
    if (n > (int)sizeof(buf) - 1) n = (int)sizeof(buf) - 1;
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd >= 0) {
        (void)write(fd, buf, (size_t)n);
        close(fd);
    }
}

static long wk_lookup(const char *bid) {
    Class cls = objc_getClass("LSApplicationExtensionRecord");
    if (cls == Nil) return -1;
    SEL sel = sel_registerName("initWithBundleIdentifier:error:");
    if (![cls instancesRespondToSelector:sel]) return -2;
    @autoreleasepool {
        NSError *err = nil;
        id alloc = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
        id rec = ((id (*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)(
            alloc, sel, [NSString stringWithUTF8String:bid], &err);
        if (rec != nil) return 0;
        return err ? (long)[err code] : -3;
    }
}

int main(int argc, char **argv) {
    (void)argc; (void)argv;
    static const struct { const char *bid; const char *path; } kExts[] = {
        { "com.apple.WebKit.WebContent",
          "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/WebContentExtension.appex" },
        { "com.apple.WebKit.Networking",
          "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/NetworkingExtension.appex" },
        { "com.apple.WebKit.GPU",
          "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/GPUExtension.appex" },
    };

    /* Wait briefly for lsd to come up without delaying boot. */
    Class wsCls = Nil;
    id ws = nil;
    for (int i = 0; i < 30; i++) {
        wsCls = objc_getClass("LSApplicationWorkspace");
        if (wsCls != Nil) {
            ws = ((id (*)(Class, SEL))objc_msgSend)(wsCls, sel_registerName("defaultWorkspace"));
            if (ws != nil) break;
        }
        usleep(500000);
    }
    if (ws == nil) {
        wk_log("LSApplicationWorkspace unavailable");
        return 1;
    }

    sleep(8); /* Let lsd finish cold launch before querying. */

    SEL regAppSel = sel_registerName("registerApplication:");
    SEL regDictSel = sel_registerName("registerApplicationDictionary:");
    SEL rebSel = sel_registerName("_LSPrivateRebuildApplicationDatabasesForSystemApps:internal:user:");
    int need_rebuild = 0;

    for (size_t i = 0; i < 3; i++) {
        @autoreleasepool {
            long before = wk_lookup(kExts[i].bid);
            int reg_ok = -1;
            int dict_ok = -1;
            if (before != 0) {
                need_rebuild = 1;
                id url = ((id (*)(Class, SEL, id))objc_msgSend)(
                    objc_getClass("NSURL"), sel_registerName("fileURLWithPath:"),
                    [NSString stringWithUTF8String:kExts[i].path]);
                if ([ws respondsToSelector:regAppSel]) {
                    reg_ok = ((BOOL (*)(id, SEL, id))objc_msgSend)(ws, regAppSel, url) ? 1 : 0;
                }
                if ([ws respondsToSelector:regDictSel]) {
                    NSString *plistPath = [[NSString stringWithUTF8String:kExts[i].path]
                        stringByAppendingPathComponent:@"Info.plist"];
                    NSMutableDictionary *d = [NSMutableDictionary dictionaryWithContentsOfFile:plistPath];
                    if (d != nil) {
                        d[@"Path"] = [NSString stringWithUTF8String:kExts[i].path];
                        d[@"ApplicationType"] = @"PluginKitPlugin";
                        dict_ok = ((BOOL (*)(id, SEL, id))objc_msgSend)(ws, regDictSel, d) ? 1 : 0;
                    }
                }
            }
            long after = wk_lookup(kExts[i].bid);
            char msg[320];
            snprintf(msg, sizeof(msg), "%s before=%ld regApp=%d regDict=%d after=%ld",
                     kExts[i].bid, before, reg_ok, dict_ok, after);
            wk_log(msg);
        }
    }

    if (need_rebuild && [ws respondsToSelector:rebSel]) {
        BOOL ok = ((BOOL (*)(id, SEL, BOOL, BOOL, BOOL))objc_msgSend)(ws, rebSel, YES, YES, YES);
        char msg[256];
        snprintf(msg, sizeof(msg), "root _LSPrivateRebuild(Y,Y,Y) -> %d", ok ? 1 : 0);
        wk_log(msg);
        if (ok) {
            sleep(3);
            for (size_t i = 0; i < 3; i++) {
                long after2 = wk_lookup(kExts[i].bid);
                snprintf(msg, sizeof(msg), "%s post-rebuild=%ld", kExts[i].bid, after2);
                wk_log(msg);
            }
        }
    }
    return 0;
}
'''

ENTITLEMENTS = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>platform-application</key><true/>
    <key>com.apple.private.security.no-container</key><true/>
    <key>com.apple.lsapplicationworkspace.rebuildappdatabases</key><true/>
    <key>com.apple.private.coreservices.canmanagecryptexes</key><true/>
</dict>
</plist>
'''


def compile_helper(tmp: Path) -> bytes:
    src = tmp / 'dada_register_webkit.m'
    ent = tmp / 'ent.plist'
    out = tmp / 'dada-register-webkit'
    src.write_text(HELPER_SRC, encoding='utf-8')
    ent.write_text(ENTITLEMENTS, encoding='utf-8')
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
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', type=Path, default=BASE)
    ap.add_argument('--out', type=Path, default=TARGET)
    args = ap.parse_args()
    base, target = args.base, args.out
    if not base.exists():
        raise FileNotFoundError(base)
    if target.exists():
        raise FileExistsError(f'Refusing to overwrite {target}')

    with tempfile.TemporaryDirectory(prefix='dada-reg-wk-') as td:
        helper_bytes = compile_helper(Path(td))
    print(f'compiled /bin/dada-register-webkit: {len(helper_bytes)} B sha256={sha256(helper_bytes).hexdigest()[:16]}')

    from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402
    apfs.open_image = RawApfsFile

    volume_name, base_files = inventory(base)
    files = dict(base_files)
    m, u, g, rc = files['/etc/rc.jobs']
    assert b'/redwood/bin/dada-register-apps\n' not in rc, 'Base must not run dada-register-apps!'
    line = b'/redwood/bin/dada-register-webkit &\n'
    if line not in rc:
        if b'\n' in rc:
            first, rest = rc.split(b'\n', 1)
            rc = (first + b'\n' + line + rest) if first.startswith(b'#!') else (line + rc)
        else:
            rc = line + rc
    files['/etc/rc.jobs'] = (m, u, g, rc)
    files['/bin/dada-register-webkit'] = (0o100755, 0, 0, helper_bytes)

    with tempfile.TemporaryDirectory(prefix='dada-fix30e-apfs-') as td:
        work = Path(td)
        cand = work / target.name
        apfs_work = work / 'apfs-work'
        apfs_work.mkdir()
        build_ramdisk(cand, apfs_work, volume_name, files, compress=True)
        rb_vol, rb_files = inventory(cand)
        assert rb_vol == volume_name and rb_files == files
        raw = cand.read_bytes()
        target.write_bytes(raw)
    print(f'WROTE {target} ({len(raw)} B, sha256={sha256(raw).hexdigest()})')


if __name__ == '__main__':
    main()
