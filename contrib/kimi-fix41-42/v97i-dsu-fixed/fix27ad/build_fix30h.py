#!/usr/bin/env python3
"""Build audio21-fix30h-webkit.apfs from gold audio21-fix30d.apfs.

Adds:
  - /lib/libdada-mi-nopersona.dylib (v3: deviceHasPersonas -> NO + WebKit record details)
  - /bin/dada-wk-fix (v2: checks both initWithBundleIdentifier:error: and initWithURL:error:,
    calls _LSPrivateRebuild(Y,Y,Y) once if missing, AND tests registerBuiltinStandaloneExtension
    for com.apple.WebKit.GPU with its real MI data container + logs exact NSError cause).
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
TARGET = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30h-webkit.apfs'

INJECT_PATH = '/etc/inject.conf'
INJECT_MAX = 4095
DYLIB_PATH = '/lib/libdada-mi-nopersona.dylib'
INJECT_ENTRY = '/redwood/lib/libdada-mi-nopersona.dylib lsd installd com.apple.MobileInstallationHelperService'

ENT = {
    'platform-application': True,
    'com.apple.private.security.no-container': True,
    'com.apple.private.MobileContainerManager.allowed': True,
    'com.apple.private.security.container-manager': True,
    'com.apple.private.security.storage.AppDataContainers': True,
    'com.apple.private.security.storage.Cryptex': True,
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

@interface NSObject (WK30H)
+ (id)defaultWorkspace;
- (id)initWithBundleIdentifier:(id)bid error:(NSError **)e;
- (id)initWithURL:(id)url error:(NSError **)e;
- (id)initWithBundleURL:(id)url error:(NSError **)e;
- (id)bundleIdentifier;
- (id)extensionPointRecord;
- (id)identifier;
- (id)dataContainerCreatingIfNeeded:(BOOL)create forPersona:(id)p makeLive:(BOOL)live created:(BOOL *)cr error:(NSError **)e;
- (id)initWithAppExtensionBundle:(id)b inBundleIdentifier:(id)owner dataContainers:(id)c;
- (id)bundleRecordWithError:(NSError **)e;
- (BOOL)registerBuiltinStandaloneExtension:(id)r personaUniqueStrings:(id)p operationUUID:(id)u requestContext:(id)c saveObserver:(id)s registrationError:(NSError **)e;
- (BOOL)_LSPrivateRebuildApplicationDatabasesForSystemApps:(BOOL)sys internal:(BOOL)intl user:(BOOL)usr;
- (id)allApplications;
- (id)allPlugins;
- (id)entitlements;
- (id)containingBundleRecord;
- (BOOL)isPlaceholder;
@end

static void wk_say(const char *msg) {
    char buf[512];
    int n = snprintf(buf, sizeof(buf), "WK_H: %s\n", msg);
    if (n <= 0) return;
    if (n > (int)sizeof(buf) - 1) n = (int)sizeof(buf) - 1;
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd >= 0) { (void)write(fd, buf, (size_t)n); close(fd); }
}

static void wk_check_round(const char *tag) {
    Class cls = objc_getClass("LSApplicationExtensionRecord");
    for (NSString *n in @[@"Networking", @"WebContent", @"GPU"]) {
        NSString *bid = [@"com.apple.WebKit." stringByAppendingString:n];
        NSString *path = [NSString stringWithFormat:@"/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/%@Extension.appex", n];
        NSURL *url = [NSURL fileURLWithPath:path isDirectory:YES];
        NSError *eb = nil, *eu = nil;
        id rb = [[cls alloc] initWithBundleIdentifier:bid error:&eb];
        id ru = [[cls alloc] initWithURL:url error:&eu];
        id ep = ru && [ru respondsToSelector:@selector(extensionPointRecord)] ? [ru extensionPointRecord] : nil;
        NSString *epid = ep && [ep respondsToSelector:@selector(identifier)] ? [ep identifier] : nil;
        char msg[420];
        snprintf(msg, sizeof(msg), "%s %s byID=%s(%ld) byURL=%s(%ld) ep=%s ph=%d",
                 tag, bid.UTF8String,
                 rb ? "OK" : "NO", eb ? (long)eb.code : 0L,
                 ru ? "OK" : "NO", eu ? (long)eu.code : 0L,
                 epid ? epid.UTF8String : "-",
                 ru && [ru respondsToSelector:@selector(isPlaceholder)] ? ([ru isPlaceholder] ? 1 : 0) : -1);
        wk_say(msg);
    }
}

static void wk_check_ls_plugins(void) {
    Class wsCls = objc_getClass("LSApplicationWorkspace");
    id ws = wsCls ? [wsCls defaultWorkspace] : nil;
    if (!ws || ![ws respondsToSelector:@selector(allPlugins)]) return;
    NSArray *plugins = [ws allPlugins];
    int wk = 0;
    for (id p in plugins) {
        NSString *pid = [p respondsToSelector:@selector(bundleIdentifier)] ? [p bundleIdentifier] : nil;
        if (pid && [pid containsString:@"WebKit"]) {
            wk++;
            char msg[256];
            snprintf(msg, sizeof(msg), "allPlugins: %s", pid.UTF8String);
            wk_say(msg);
        }
    }
    char msg[128];
    snprintf(msg, sizeof(msg), "allPlugins total=%lu webkit=%d", (unsigned long)plugins.count, wk);
    wk_say(msg);
}

static void wk_try_direct_reg(const char *name) {
    @try {
        NSString *path = [NSString stringWithFormat:@"/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/%sExtension.appex", name];
        NSURL *url = [NSURL fileURLWithPath:path isDirectory:YES];
        NSError *e = nil;
        id b = [[objc_getClass("MIExtensionKitBundle") alloc] initWithBundleURL:url error:&e];
        if (!b) { wk_say("direct MIExtensionKitBundle nil"); return; }
        BOOL cr = NO;
        NSError *de = nil;
        id dc = [b dataContainerCreatingIfNeeded:NO forPersona:nil makeLive:NO created:&cr error:&de];
        NSArray *dcs = dc ? @[dc] : @[];
        id g = [[objc_getClass("MIInstalledInfoGatherer") alloc] initWithAppExtensionBundle:b inBundleIdentifier:nil dataContainers:dcs];
        NSError *re = nil;
        id r = [g bundleRecordWithError:&re];
        if (!r) {
            char msg[256];
            snprintf(msg, sizeof(msg), "direct %s rec=nil err=%s:%ld", name, re ? re.domain.UTF8String : "-", re ? (long)re.code : 0L);
            wk_say(msg);
            return;
        }
        id ws = [objc_getClass("LSApplicationWorkspace") defaultWorkspace];
        NSError *regErr = nil;
        BOOL ok = [ws registerBuiltinStandaloneExtension:r personaUniqueStrings:nil operationUUID:[NSUUID UUID] requestContext:nil saveObserver:nil registrationError:&regErr];
        NSError *u = regErr ? regErr.userInfo[NSUnderlyingErrorKey] : nil;
        char msg[440];
        snprintf(msg, sizeof(msg), "direct %s dc=%d ok=%d err=%s:%ld(%s) cause=%s:%ld",
                 name, dc ? 1 : 0, ok ? 1 : 0,
                 regErr ? regErr.domain.UTF8String : "-", regErr ? (long)regErr.code : 0L,
                 regErr ? regErr.localizedDescription.UTF8String : "",
                 u ? u.domain.UTF8String : "-", u ? (long)u.code : 0L);
        wk_say(msg);
    } @catch (NSException *ex) {
        char msg[256];
        snprintf(msg, sizeof(msg), "direct exc %s %s", ex.name.UTF8String, ex.reason ? ex.reason.UTF8String : "");
        wk_say(msg);
    }
}

int main(void) {
    @autoreleasepool {
        alarm(120);
        sleep(38);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary", RTLD_NOW);
        wk_check_round("pre");
        wk_check_ls_plugins();
        wk_try_direct_reg("GPU");
        wk_try_direct_reg("Networking");
        wk_try_direct_reg("WebContent");
        sleep(5);
        wk_check_round("post-direct");
        id ws = [objc_getClass("LSApplicationWorkspace") defaultWorkspace];
        if (ws && [ws respondsToSelector:@selector(_LSPrivateRebuildApplicationDatabasesForSystemApps:internal:user:)]) {
            BOOL ok = [ws _LSPrivateRebuildApplicationDatabasesForSystemApps:YES internal:YES user:YES];
            char msg[128];
            snprintf(msg, sizeof(msg), "rebuild(Y,Y,Y) -> %d", ok ? 1 : 0);
            wk_say(msg);
        }
        sleep(15);
        wk_check_round("post-rebuild");
    }
    return 0;
}
'''


def compile_dylib(tmp: Path) -> bytes:
    src = HERE / 'dada_mi_nopersona_v3.m'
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

    with tempfile.TemporaryDirectory(prefix='dada-fix30h-') as td:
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
