#!/usr/bin/env python3
"""Build audio21-fix30i-webkit.apfs from gold audio21-fix30d.apfs.

Keeps libdada-mi-nopersona.dylib (v3) in lsd/installd/MIHS, and upgrades
/bin/dada-wk-fix to pinpoint in ONE boot:
  1. All 24 keys + key flags of WebKit GPU ICLAppExtensionRecord (incl.
     respondsToSelector(isSecuredSystemContent), value, NSExtension/EX keys,
     and exact URL / realpath / bundleIdentifier).
  2. Why initWithURL: returns OK while initWithBundleIdentifier: returns -10814
     (prints class, description, bundleIdentifier, URL, extPt, recordID,
     and LSApplicationExtensionRecord enumeratorWithOptions: count & WebKit hits).
  3. Whether registerBuiltinStandaloneExtension: -54 is caused by:
     - isSecuredSystemContent == NO (tests read-only first, then local swizzle!)
     - csstore path / permissions (stats /var/db/lsd, /private/var/db/lsd)
     - calling from process without cryptex/lsd privilege vs XPC error.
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
TARGET = OUT / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix30i-webkit.apfs'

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
#include <sys/stat.h>
#include <unistd.h>

@interface NSObject (WK30I)
+ (id)defaultWorkspace;
+ (id)enumeratorWithOptions:(unsigned long long)opts;
- (id)initWithBundleIdentifier:(id)bid error:(NSError **)e;
- (id)initWithURL:(id)url error:(NSError **)e;
- (id)initWithBundleURL:(id)url error:(NSError **)e;
- (id)bundleIdentifier;
- (NSURL *)URL;
- (NSURL *)bundleURL;
- (NSURL *)executableURL;
- (id)extensionPointRecord;
- (id)containingBundleRecord;
- (id)identifier;
- (BOOL)isSecuredSystemContent;
- (BOOL)isSystemPlaceholder;
- (BOOL)isPlaceholder;
- (BOOL)isRegistered;
- (BOOL)isOnCryptex;
- (NSDictionary *)legacyRecordDictionary;
- (id)dataContainerCreatingIfNeeded:(BOOL)create forPersona:(id)p makeLive:(BOOL)live created:(BOOL *)cr error:(NSError **)e;
- (id)initWithAppExtensionBundle:(id)b inBundleIdentifier:(id)owner dataContainers:(id)c;
- (id)bundleRecordWithError:(NSError **)e;
- (BOOL)registerBuiltinStandaloneExtension:(id)r personaUniqueStrings:(id)p operationUUID:(id)u requestContext:(id)c saveObserver:(id)s registrationError:(NSError **)e;
- (BOOL)registerApplicationDictionary:(id)d;
@end

static void wk_say(const char *msg) {
    char buf[512];
    int n = snprintf(buf, sizeof(buf), "WK_I: %s\n", msg);
    if (n <= 0) return;
    if (n > (int)sizeof(buf) - 1) n = (int)sizeof(buf) - 1;
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd >= 0) { (void)write(fd, buf, (size_t)n); close(fd); }
}

static BOOL g_force_sec = NO;
static BOOL (*orig_isSec)(id, SEL);
static BOOL my_isSec(id self, SEL _cmd) {
    if (g_force_sec) return YES;
    return orig_isSec ? orig_isSec(self, _cmd) : NO;
}

static void dump_by_url_vs_enum(void) {
    Class cls = objc_getClass("LSApplicationExtensionRecord");
    NSURL *url = [NSURL fileURLWithPath:@"/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/GPUExtension.appex" isDirectory:YES];
    NSError *eu = nil, *eb = nil;
    id ru = [[cls alloc] initWithURL:url error:&eu];
    id rb = [[cls alloc] initWithBundleIdentifier:@"com.apple.WebKit.GPU" error:&eb];
    char msg[480];
    snprintf(msg, sizeof(msg), "GPU byID=%s(%ld) byURL=%s(%ld) cls=%s bid=%s url=%s desc=%.120s",
             rb ? "OK" : "NO", eb ? (long)eb.code : 0L,
             ru ? "OK" : "NO", eu ? (long)eu.code : 0L,
             ru ? class_getName([ru class]) : "-",
             (ru && [ru respondsToSelector:@selector(bundleIdentifier)] && [ru bundleIdentifier]) ? [[ru bundleIdentifier] UTF8String] : "-",
             (ru && [ru respondsToSelector:@selector(URL)] && [ru URL]) ? [[[ru URL] path] UTF8String] : "-",
             ru ? [[ru description] UTF8String] : "-");
    wk_say(msg);
    if (ru) {
        for (NSString *selName in @[@"extensionPointRecord", @"containingBundleRecord", @"effectiveExtensionPointRecord", @"recordID", @"persistentIdentifier", @"SDKVersion", @"platform", @"compatibilityState"]) {
            SEL s = NSSelectorFromString(selName);
            if ([ru respondsToSelector:s]) {
                id v = ((id (*)(id, SEL))objc_msgSend)(ru, s);
                snprintf(msg, sizeof(msg), "ru.%s = %.140s", selName.UTF8String, v ? [[v description] UTF8String] : "nil");
                wk_say(msg);
            }
        }
        // Check bool getters safely
        for (NSString *selName in @[@"isSecuredSystemContent", @"isSystemContent", @"isPlaceholder", @"isRegistered", @"isOnCryptex", @"requiresPostProcessing", @"isDeletable", @"isLaunchProhibited"]) {
            SEL s = NSSelectorFromString(selName);
            if ([ru respondsToSelector:s]) {
                BOOL b = ((BOOL (*)(id, SEL))objc_msgSend)(ru, s);
                snprintf(msg, sizeof(msg), "ru.%s = %d", selName.UTF8String, b ? 1 : 0);
                wk_say(msg);
            }
        }
    }
    // Enumerate LSApplicationExtensionRecord
    if ([cls respondsToSelector:@selector(enumeratorWithOptions:)]) {
        int tot = 0, wk = 0;
        id en = [cls enumeratorWithOptions:0];
        for (id item in en) {
            tot++;
            NSString *bid = [item respondsToSelector:@selector(bundleIdentifier)] ? [item bundleIdentifier] : nil;
            if (bid && [bid containsString:@"WebKit"]) {
                wk++;
                snprintf(msg, sizeof(msg), "enum hit: %s", bid.UTF8String);
                wk_say(msg);
            }
        }
        snprintf(msg, sizeof(msg), "enum total=%d wk=%d", tot, wk);
        wk_say(msg);
        // Also try enumeratorWithOptions:0x40 (cryptex/system)? Wait: check 0x1, 0x2, 0x10
        for (unsigned long long opt = 1; opt <= 0x80; opt <<= 1) {
            int t2 = 0, w2 = 0;
            id e2 = [cls enumeratorWithOptions:opt];
            for (id item in e2) {
                t2++;
                NSString *bid = [item respondsToSelector:@selector(bundleIdentifier)] ? [item bundleIdentifier] : nil;
                if (bid && [bid containsString:@"WebKit"]) w2++;
            }
            if (w2 > 0 || t2 != tot) {
                snprintf(msg, sizeof(msg), "enum(0x%llx) total=%d wk=%d", opt, t2, w2);
                wk_say(msg);
            }
        }
    }
    // Also check LSApplicationExtensionRecord initWithURL: on Info.plist / bundleIdentifier via LSPlugInKitProxy
    Class pkCls = objc_getClass("LSPlugInKitProxy");
    if (pkCls) {
        SEL s = sel_registerName("pluginKitProxyForIdentifier:");
        if ([pkCls respondsToSelector:s]) {
            id pk = ((id (*)(Class, SEL, id))objc_msgSend)(pkCls, s, @"com.apple.WebKit.GPU");
            snprintf(msg, sizeof(msg), "LSPlugInKitProxy(GPU) = %s", pk ? [[pk description] UTF8String] : "nil");
            wk_say(msg);
        }
    }
}

static void inspect_rec_and_reg(void) {
    NSURL *url = [NSURL fileURLWithPath:@"/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/GPUExtension.appex" isDirectory:YES];
    NSError *e = nil;
    id b = [[objc_getClass("MIExtensionKitBundle") alloc] initWithBundleURL:url error:&e];
    BOOL cr = NO;
    NSError *de = nil;
    id dc = [b dataContainerCreatingIfNeeded:NO forPersona:nil makeLive:NO created:&cr error:&de];
    id g = [[objc_getClass("MIInstalledInfoGatherer") alloc] initWithAppExtensionBundle:b inBundleIdentifier:nil dataContainers:dc ? @[dc] : @[]];
    NSError *re = nil;
    id r = [g bundleRecordWithError:&re];
    if (!r) { wk_say("rec nil"); return; }

    char msg[480];
    BOOL bRespSec = [b respondsToSelector:@selector(isSecuredSystemContent)];
    BOOL bSec = bRespSec ? ((BOOL (*)(id, SEL))objc_msgSend)(b, @selector(isSecuredSystemContent)) : NO;
    BOOL rRespSec = [r respondsToSelector:@selector(isSecuredSystemContent)];
    BOOL rSec = rRespSec ? ((BOOL (*)(id, SEL))objc_msgSend)(r, @selector(isSecuredSystemContent)) : NO;
    snprintf(msg, sizeof(msg), "MI b.hasSec=%d(%d) r.hasSec=%d(%d)", bRespSec, bSec, rRespSec, rSec);
    wk_say(msg);

    NSDictionary *d = [r legacyRecordDictionary];
    NSArray *keys = [[d allKeys] sortedArrayUsingSelector:@selector(compare:)];
    NSString *ks = [keys componentsJoinedByString:@","];
    snprintf(msg, sizeof(msg), "dict(%lu) keys: %.420s", (unsigned long)keys.count, ks.UTF8String);
    wk_say(msg);
    for (NSString *k in @[@"ApplicationType", @"Path", @"Container", @"IsSystemPlaceholder", @"IsDeletable", @"SignerIdentity", @"CodeInfoIdentifier", @"Entitlements", @"CFBundleExecutable", @"_LSBundlePlugins", @"UIApplicationSupportsIndirectInputEvents"]) {
        id v = d[k];
        if (v) {
            snprintf(msg, sizeof(msg), "d[%s]=%.140s", k.UTF8String, [[v description] UTF8String]);
            wk_say(msg);
        }
    }
    // Check ls database dirs
    for (NSString *p in @[@"/var/db/lsd", @"/private/var/db/lsd", @"/var/containers/Shared/SystemGroup"]) {
        struct stat st = {0};
        int rc = stat(p.UTF8String, &st);
        snprintf(msg, sizeof(msg), "stat(%s)=%d mode=0%o uid=%u", p.UTF8String, rc, (unsigned)st.st_mode, (unsigned)st.st_uid);
        wk_say(msg);
    }

    // Check if swizzling isSecuredSystemContent -> YES changes -54!
    id ws = [objc_getClass("LSApplicationWorkspace") defaultWorkspace];
    if (rRespSec) {
        Method m = class_getInstanceMethod([r class], @selector(isSecuredSystemContent));
        if (m) orig_isSec = (typeof(orig_isSec))method_setImplementation(m, (IMP)my_isSec);
        g_force_sec = YES;
        NSError *regErr = nil;
        BOOL ok = [ws registerBuiltinStandaloneExtension:r personaUniqueStrings:nil operationUUID:[NSUUID UUID] requestContext:nil saveObserver:nil registrationError:&regErr];
        g_force_sec = NO;
        snprintf(msg, sizeof(msg), "reg(forceSec=1) ok=%d err=%s:%ld(%s)",
                 ok ? 1 : 0,
                 regErr ? regErr.domain.UTF8String : "-",
                 regErr ? (long)regErr.code : 0L,
                 regErr ? regErr.localizedDescription.UTF8String : "");
        wk_say(msg);
    }
    if (bRespSec && !rRespSec) {
        wk_say("NOTE: only bundle responds to isSecuredSystemContent");
    }
    // Also check registerApplicationDictionary: directly
    if (d && [ws respondsToSelector:@selector(registerApplicationDictionary:)]) {
        NSMutableDictionary *md = [d mutableCopy];
        if (!md[@"Path"]) md[@"Path"] = url.path;
        BOOL ok2 = [ws registerApplicationDictionary:md];
        snprintf(msg, sizeof(msg), "regAppDict ok=%d", ok2 ? 1 : 0);
        wk_say(msg);
        NSError *eb2 = nil;
        id rb2 = [[objc_getClass("LSApplicationExtensionRecord") alloc] initWithBundleIdentifier:@"com.apple.WebKit.GPU" error:&eb2];
        snprintf(msg, sizeof(msg), "after regAppDict GPU byID=%s(%ld)", rb2 ? "OK" : "NO", eb2 ? (long)eb2.code : 0L);
        wk_say(msg);
    }
}

int main(void) {
    @autoreleasepool {
        alarm(110);
        sleep(42);
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        dlopen("/System/Library/PrivateFrameworks/InstalledContentLibrary.framework/InstalledContentLibrary", RTLD_NOW);
        dump_by_url_vs_enum();
        inspect_rec_and_reg();
    }
    return 0;
}
'''


def compile_dylib(tmp: Path) -> bytes:
    src = HERE.parent / 'fix27ad/dada_mi_nopersona_v3.m'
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

    with tempfile.TemporaryDirectory(prefix='dada-fix30i-') as td:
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
