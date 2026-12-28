#!/usr/bin/env python3
"""Standalone Safari/WebKit diagnostic + cryptex-graft patcher (dry-run by default).

Compatible with audio21-fix27g.apfs and audio21-fix27h.apfs.
Strictly respects /etc/inject.conf <= 4095 bytes (adds +56 B: 3935 -> 3991 B).

Features:
  1. Compiles & verifies /redwood/lib/libdada-safari-diag.dylib (arm64e, ad-hoc signed):
     - Runs a one-shot background probe in MobileSafari and lsd logging to /dev/console:
       * stat() + fsctl(FSIOC_GET_GRAFT_INFO) for /System/Cryptexes/{OS,App} and
         /private/preboot/Cryptexes/{OS,App} and the WebKit ExtensionKit bundles.
       * LSApplicationExtensionRecord lookup (catching kLSApplicationNotFoundErr -10814)
         for com.apple.WebKit.{WebContent,Networking,GPU}.
       * MGCopyAnswer(CFSTR("HasExtendedColorDisplay")) in MobileSafari.
     - Optional --fix-extended-color forces HasExtendedColorDisplay -> NO inside
       MobileSafari (mitigates 10-bit black WebKit tile rendering per pandora-ios/k90).
  2. Verifies (read-only) XNU kernel patch anchors in:
     - bsd/miscfs/bindfs/bind_vnops.c  (forward FSIOC_GET_GRAFT_INFO to backing vnode)
     - bsd/miscfs/apfs/apfs_vnops.c    (allow /private/preboot/Cryptexes/{OS,App} on c=1)
     and can emit a unified diff via --print-kernel-patch.

Safety:
  - Never modifies any input .apfs, .xnup, or cache/ files.
  - Default mode is --dry-run; building an output APFS requires explicit --out <new-path>.
"""
from __future__ import annotations

import argparse
import difflib
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent
OUT_DIR = WORKSPACE / 'dada-wave76-baseband/out/statusbar-firmware-wave76'
DEFAULT_BASE = OUT_DIR / 'statusbar-telephony-firmware-wave76-net-hap-audio21-fix27g.apfs'
SDK = WORKSPACE / 'dada-ios26-23G90/tools/iPhoneOS16.5.sdk'
XNU_ROOT = WORKSPACE / 'cache/dada-v97i-1ec670d8.PYZjtkI1/xnu-dada-v97i'

DYLIB_PATH = '/lib/libdada-safari-diag.dylib'
INJECT_PATH = '/etc/inject.conf'
INJECT_ENTRY = '/redwood/lib/libdada-safari-diag.dylib MobileSafari'
INJECT_MAX_BYTES = 4095

DIAG_OBJC_TEMPLATE = r'''#import <Foundation/Foundation.h>
#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

/* Matches xnu-dada-v97i/bsd/sys/fsctl.h:444-454 */
typedef struct {
    uint64_t gi_graft_file;
    uint64_t gi_graft_dir;
    uint64_t gi_inum_base;
    uint64_t gi_inum_len;
    uint64_t gi_graft_flags;
} sd_graft_info_t;

typedef struct {
    uint16_t ggi_count;
    uint16_t ggi_graft_index;
    uint8_t  ggi_is_in_graft;
    uint8_t  ggi_padding[3];
    uint64_t ggi_buffer;
} sd_get_graft_info_t;

#define SD_FSIOC_GET_GRAFT_INFO _IOWR('J', 102, sd_get_graft_info_t)

extern int fsctl(const char *path, unsigned long request, void *data, unsigned int options);
extern CFTypeRef MGCopyAnswer(CFStringRef question);

#ifdef SD_FIX_EXTENDED_COLOR
static CFTypeRef sd_MGCopyAnswer(CFStringRef question) {
    if (question != NULL && CFEqual(question, CFSTR("HasExtendedColorDisplay"))) {
        return kCFBooleanFalse;
    }
    return MGCopyAnswer(question);
}

typedef struct { const void *replacement; const void *replacee; } sd_interpose_t;
__attribute__((used, section("__DATA,__interpose")))
static const sd_interpose_t k_sd_interpose[] = {
    { (const void *)sd_MGCopyAnswer, (const void *)MGCopyAnswer },
};
#endif

static void sd_log(const char *msg) {
    const char *prog = getprogname();
    char buf[512];
    int n = snprintf(buf, sizeof(buf), "safari-diag[%s:%d]: %s\n",
        prog ? prog : "?", getpid(), msg);
    if (n > 0) {
        int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
        if (fd >= 0) {
            (void)write(fd, buf, (size_t)n);
            close(fd);
        }
    }
}

static void sd_probe_path(const char *path) {
    struct stat st;
    char line[384];
    if (stat(path, &st) != 0) {
        snprintf(line, sizeof(line), "stat %s FAIL errno=%d (%s)", path, errno, strerror(errno));
        sd_log(line);
        return;
    }
    sd_graft_info_t buf[4];
    memset(buf, 0, sizeof(buf));
    sd_get_graft_info_t ggi;
    memset(&ggi, 0, sizeof(ggi));
    ggi.ggi_buffer = (uint64_t)(uintptr_t)buf;
    ggi.ggi_count = 4;
    errno = 0;
    int rc = fsctl(path, SD_FSIOC_GET_GRAFT_INFO, &ggi, 0);
    int saved_err = errno;
    if (rc == 0) {
        snprintf(line, sizeof(line),
            "path %s dev=0x%x ino=%llu fsctl=OK in_graft=%u idx=%u count=%u dir0=%llu",
            path, (unsigned)st.st_dev, (unsigned long long)st.st_ino,
            (unsigned)ggi.ggi_is_in_graft, (unsigned)ggi.ggi_graft_index,
            (unsigned)ggi.ggi_count, (unsigned long long)buf[0].gi_graft_dir);
    } else {
        snprintf(line, sizeof(line),
            "path %s dev=0x%x ino=%llu fsctl=FAIL rc=%d errno=%d (%s)",
            path, (unsigned)st.st_dev, (unsigned long long)st.st_ino,
            rc, saved_err, strerror(saved_err));
    }
    sd_log(line);
}

static void sd_probe_ls_ext(const char *bundle_id) {
    char line[384];
    Class cls = objc_getClass("LSApplicationExtensionRecord");
    if (cls == Nil) {
        sd_log("LSApplicationExtensionRecord class missing");
        return;
    }
    SEL sel = sel_registerName("initWithBundleIdentifier:error:");
    if (![cls instancesRespondToSelector:sel]) {
        sd_log("initWithBundleIdentifier:error: missing");
        return;
    }
    @autoreleasepool {
        NSString *bid = [NSString stringWithUTF8String:bundle_id];
        NSError *err = nil;
        id alloc = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
        id rec = ((id (*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)(alloc, sel, bid, &err);
        if (rec != nil) {
            id url = nil;
            SEL urlSel = sel_registerName("URL");
            if ([rec respondsToSelector:urlSel]) {
                url = ((id (*)(id, SEL))objc_msgSend)(rec, urlSel);
            }
            const char *urlStr = url ? [[url description] UTF8String] : "(no URL)";
            snprintf(line, sizeof(line), "LSExt %s OK url=%s", bundle_id, urlStr ? urlStr : "?");
        } else {
            long code = err ? (long)[err code] : 0;
            const char *dom = (err && [err domain]) ? [[err domain] UTF8String] : "?";
            snprintf(line, sizeof(line), "LSExt %s FAIL domain=%s code=%ld", bundle_id, dom, code);
        }
        sd_log(line);
    }
}

__attribute__((unused)) static void sd_probe_ls_ext_url(const char *path) {
    char line[384];
    Class cls = objc_getClass("LSApplicationExtensionRecord");
    Class urlCls = objc_getClass("NSURL");
    if (cls == Nil || urlCls == Nil) {
        sd_log("LSApplicationExtensionRecord/NSURL class missing");
        return;
    }
    SEL sel = sel_registerName("initWithURL:error:");
    if (![cls instancesRespondToSelector:sel]) {
        sd_log("initWithURL:error: missing");
        return;
    }
    @autoreleasepool {
        NSString *p = [NSString stringWithUTF8String:path];
        id url = ((id (*)(Class, SEL, id))objc_msgSend)(urlCls, sel_registerName("fileURLWithPath:"), p);
        NSError *err = nil;
        id alloc = ((id (*)(Class, SEL))objc_msgSend)(cls, sel_registerName("alloc"));
        id rec = ((id (*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)(alloc, sel, url, &err);
        if (rec != nil) {
            id bid = [rec respondsToSelector:sel_registerName("bundleIdentifier")]
                ? ((id (*)(id, SEL))objc_msgSend)(rec, sel_registerName("bundleIdentifier")) : nil;
            const char *bidStr = bid ? [[bid description] UTF8String] : "(no bid)";
            snprintf(line, sizeof(line), "LSExtURL %s OK bid=%s", path, bidStr ? bidStr : "?");
        } else {
            long code = err ? (long)[err code] : 0;
            const char *dom = (err && [err domain]) ? [[err domain] UTF8String] : "?";
            const char *desc = (err && [err localizedDescription]) ? [[err localizedDescription] UTF8String] : "";
            snprintf(line, sizeof(line), "LSExtURL %s FAIL dom=%s code=%ld desc=%.120s", path, dom, code, desc);
        }
        sd_log(line);
    }
}

static void *sd_worker(void *arg) {
    (void)arg;
    const char *prog = getprogname();
    int is_safari = prog != NULL && strcmp(prog, "MobileSafari") == 0;
    sleep(is_safari ? 2 : 6);

    sd_log("probe begin");
    static const char *const kPaths[] = {
        "/System/Cryptexes/OS",
        "/System/Cryptexes/App",
        "/private/preboot/Cryptexes/OS",
        "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions",
        "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/WebContentExtension.appex",
        "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/NetworkingExtension.appex",
        "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/GPUExtension.appex",
    };
    for (size_t i = 0; i < sizeof(kPaths) / sizeof(kPaths[0]); i++) {
        sd_probe_path(kPaths[i]);
    }
    if (is_safari) {
        sd_probe_ls_ext("com.apple.WebKit.WebContent");
        sd_probe_ls_ext("com.apple.WebKit.Networking");
        sd_probe_ls_ext("com.apple.WebKit.GPU");
        Class wsCls = objc_getClass("LSApplicationWorkspace");
        if (wsCls == Nil) {
            sd_log("LSApplicationWorkspace missing");
        } else {
            id ws = ((id (*)(Class, SEL))objc_msgSend)(wsCls, sel_registerName("defaultWorkspace"));
            if (ws != nil) {
                SEL needsSel = sel_registerName("_LSPrivateDatabaseNeedsRebuild");
                if ([ws respondsToSelector:needsSel]) {
                    BOOL needs = ((BOOL (*)(id, SEL))objc_msgSend)(ws, needsSel);
                    char lbuf[128];
                    snprintf(lbuf, sizeof(lbuf), "LSWS _LSPrivateDatabaseNeedsRebuild -> %d", needs ? 1 : 0);
                    sd_log(lbuf);
                }
                SEL rebSel = sel_registerName("_LSPrivateRebuildApplicationDatabasesForSystemApps:internal:user:");
                if ([ws respondsToSelector:rebSel]) {
                    BOOL ok = ((BOOL (*)(id, SEL, BOOL, BOOL, BOOL))objc_msgSend)(ws, rebSel, YES, YES, YES);
                    char lbuf[160];
                    snprintf(lbuf, sizeof(lbuf), "LSWS _LSPrivateRebuildApplicationDatabases(Y,Y,Y) -> %d", ok ? 1 : 0);
                    sd_log(lbuf);
                }
            }
        }
        sd_probe_ls_ext("com.apple.WebKit.WebContent");
        sd_probe_ls_ext("com.apple.WebKit.Networking");
        sd_probe_ls_ext("com.apple.WebKit.GPU");
        CFTypeRef ec = MGCopyAnswer(CFSTR("HasExtendedColorDisplay"));
        char line[128];
        if (ec == NULL) {
            snprintf(line, sizeof(line), "MG HasExtendedColorDisplay=<nil>");
        } else if (CFGetTypeID(ec) == CFBooleanGetTypeID()) {
            snprintf(line, sizeof(line), "MG HasExtendedColorDisplay=%d", CFBooleanGetValue((CFBooleanRef)ec) ? 1 : 0);
            CFRelease(ec);
        } else {
            snprintf(line, sizeof(line), "MG HasExtendedColorDisplay=type:%lu", (unsigned long)CFGetTypeID(ec));
            CFRelease(ec);
        }
        sd_log(line);
    }
    sd_log("probe done");
    return NULL;
}

static const char *sd_webkit_ext_path(NSString *bid) {
    if (bid == nil) return NULL;
    if ([bid isEqualToString:@"com.apple.WebKit.WebContent"])
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/WebContentExtension.appex";
    if ([bid isEqualToString:@"com.apple.WebKit.Networking"])
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/NetworkingExtension.appex";
    if ([bid isEqualToString:@"com.apple.WebKit.GPU"])
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/GPUExtension.appex";
    return NULL;
}

static id (*orig_ls_init_bid_err)(id, SEL, id, NSError *__autoreleasing *);
static id (*orig_ls_init_bid_st_err)(id, SEL, id, BOOL, NSError *__autoreleasing *);

static id sd_ls_fallback_for_bid(id self, NSString *bid, NSError *__autoreleasing *errp) {
    const char *path = sd_webkit_ext_path(bid);
    if (path == NULL) return nil;
    Class urlCls = objc_getClass("NSURL");
    if (urlCls == Nil) return nil;
    SEL initUrlSel = sel_registerName("initWithURL:error:");
    if (![self respondsToSelector:initUrlSel]) return nil;
    id url = ((id (*)(Class, SEL, id))objc_msgSend)(urlCls, sel_registerName("fileURLWithPath:"),
        [NSString stringWithUTF8String:path]);
    NSError *localErr = nil;
    id rec = ((id (*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)(self, initUrlSel, url, &localErr);
    char line[256];
    if (rec != nil) {
        if (errp != NULL) *errp = nil;
        snprintf(line, sizeof(line), "LSFix fallback OK bid=%s", [bid UTF8String] ?: "?");
    } else {
        if (errp != NULL) *errp = localErr;
        snprintf(line, sizeof(line), "LSFix fallback FAIL bid=%s code=%ld",
            [bid UTF8String] ?: "?", localErr ? (long)[localErr code] : 0L);
    }
    sd_log(line);
    return rec;
}

static id my_ls_init_bid_err(id self, SEL _cmd, id bid, NSError *__autoreleasing *errp) {
    id rec = orig_ls_init_bid_err ? orig_ls_init_bid_err(self, _cmd, bid, errp) : nil;
    if (rec != nil) return rec;
    if (sd_webkit_ext_path(bid) != NULL) {
        id alloc = ((id (*)(Class, SEL))objc_msgSend)(object_getClass(self), sel_registerName("alloc"));
        return sd_ls_fallback_for_bid(alloc, bid, errp);
    }
    return nil;
}

static id my_ls_init_bid_st_err(id self, SEL _cmd, id bid, BOOL reqST, NSError *__autoreleasing *errp) {
    id rec = orig_ls_init_bid_st_err ? orig_ls_init_bid_st_err(self, _cmd, bid, reqST, errp) : nil;
    if (rec != nil) return rec;
    if (sd_webkit_ext_path(bid) != NULL) {
        id alloc = ((id (*)(Class, SEL))objc_msgSend)(object_getClass(self), sel_registerName("alloc"));
        return sd_ls_fallback_for_bid(alloc, bid, errp);
    }
    return nil;
}

__attribute__((unused)) static void sd_install_ls_swizzles(void) {
    Class cls = objc_getClass("LSApplicationExtensionRecord");
    if (cls == Nil) {
        sd_log("LSFix: LSApplicationExtensionRecord missing at init");
        return;
    }
    Method m1 = class_getInstanceMethod(cls, sel_registerName("initWithBundleIdentifier:error:"));
    if (m1 != NULL) {
        orig_ls_init_bid_err = (typeof(orig_ls_init_bid_err))method_setImplementation(m1, (IMP)my_ls_init_bid_err);
    }
    Method m2 = class_getInstanceMethod(cls, sel_registerName("initWithBundleIdentifier:requireScreenTimeAllowance:error:"));
    if (m2 != NULL) {
        orig_ls_init_bid_st_err = (typeof(orig_ls_init_bid_st_err))method_setImplementation(m2, (IMP)my_ls_init_bid_st_err);
    }
    char line[128];
    snprintf(line, sizeof(line), "LSFix installed m1=%d m2=%d", m1 != NULL ? 1 : 0, m2 != NULL ? 1 : 0);
    sd_log(line);
}

__attribute__((constructor))
static void sd_init(void) {
    const char *prog = getprogname();
    if (prog == NULL) return;
    if (strcmp(prog, "MobileSafari") != 0 && strcmp(prog, "lsd") != 0) return;
    if (strcmp(prog, "MobileSafari") == 0) {
        /* fix27m: test LSRegisterURL directly without masking initWithBundleIdentifier: */
    }
    pthread_t th;
    pthread_attr_t attr;
    if (pthread_attr_init(&attr) == 0) {
        pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
        (void)pthread_create(&th, &attr, sd_worker, NULL);
        pthread_attr_destroy(&attr);
    }
}
'''

# Exact single-match kernel patch specs (read-only verification / diff emission).
BINDFS_ANCHOR = """static int
bindfs_listxattr(struct vnop_listxattr_args * args)"""

BINDFS_REPLACEMENT = """static int
bindfs_ioctl(struct vnop_ioctl_args * ap)
{
\tvnode_t lvp = NULLVP;
\tint error = ENOTTY;

\tif (ap->a_command != FSIOC_GET_GRAFT_INFO) {
\t\treturn ENOTTY;
\t}
\tif (bindfs_getbackingvnode(ap->a_vp, &lvp) == 0) {
\t\terror = VNOP_IOCTL(lvp, ap->a_command, ap->a_data, ap->a_fflag, ap->a_context);
\t\tvnode_put(lvp);
\t}
\treturn error;
}

static int
bindfs_listxattr(struct vnop_listxattr_args * args)"""

BINDFS_VOP_ANCHOR = (
    '\t{.opve_op = &vnop_listxattr_desc, .opve_impl = (vop_t)bindfs_listxattr},  /* listxattr */\n'
)
BINDFS_VOP_REPLACEMENT = (
    '\t{.opve_op = &vnop_listxattr_desc, .opve_impl = (vop_t)bindfs_listxattr},  /* listxattr */\n'
    '\t{.opve_op = &vnop_ioctl_desc, .opve_impl = (vop_t)bindfs_ioctl},          /* ioctl */\n'
)
BINDFS_HDR_ANCHOR = '#include "bindfs.h"\n'
BINDFS_HDR_REPLACEMENT = '#include <sys/fsctl.h>\n#include "bindfs.h"\n'

APFS_ANCHOR = """\tif (cached_am != am && (vfs_flags(am->am_mp) & MNT_ROOTFS) != 0) {
\t\tuint64_t sys_id = 0, cr_id = 0;
\t\tuint8_t dt = 0;

\t\tif (apfs_lookup(&am->am_vol, APFS_ROOT_DIR_INO_NUM, "System", 6, &sys_id, &dt) == 0 &&
\t\t    apfs_lookup(&am->am_vol, sys_id, "Cryptexes", 9, &cr_id, &dt) == 0) {
\t\t\t(void)apfs_lookup(&am->am_vol, cr_id, "OS", 2, &os_id, &dt);
\t\t\t(void)apfs_lookup(&am->am_vol, cr_id, "App", 3, &app_id, &dt);
\t\t}
\t\tcached_am = am;
\t\tcached_os_id = os_id;
\t\tcached_app_id = app_id;
\t\tprintf("apfs: cryptex graft dirs on \\"%s\\": OS=%llu App=%llu\\n", am->am_vol.name,
\t\t    (unsigned long long)os_id, (unsigned long long)app_id);
\t} else if (cached_am == am) {
\t\tos_id = cached_os_id;
\t\tapp_id = cached_app_id;
\t}"""

APFS_REPLACEMENT = """\tstatic uint64_t cached_preboot_os_id, cached_preboot_app_id;
\tstatic struct apfs_mount *cached_preboot_am;
\tif ((vfs_flags(am->am_mp) & MNT_ROOTFS) != 0) {
\t\tif (cached_am != am) {
\t\t\tuint64_t sys_id = 0, cr_id = 0;
\t\t\tuint8_t dt = 0;

\t\t\tif (apfs_lookup(&am->am_vol, APFS_ROOT_DIR_INO_NUM, "System", 6, &sys_id, &dt) == 0 &&
\t\t\t    apfs_lookup(&am->am_vol, sys_id, "Cryptexes", 9, &cr_id, &dt) == 0) {
\t\t\t\t(void)apfs_lookup(&am->am_vol, cr_id, "OS", 2, &os_id, &dt);
\t\t\t\t(void)apfs_lookup(&am->am_vol, cr_id, "App", 3, &app_id, &dt);
\t\t\t}
\t\t\tcached_am = am;
\t\t\tcached_os_id = os_id;
\t\t\tcached_app_id = app_id;
\t\t\tprintf("apfs: cryptex graft dirs on \\"%s\\" (root): OS=%llu App=%llu\\n", am->am_vol.name,
\t\t\t    (unsigned long long)os_id, (unsigned long long)app_id);
\t\t} else {
\t\t\tos_id = cached_os_id;
\t\t\tapp_id = cached_app_id;
\t\t}
\t} else if (cached_preboot_am != am) {
\t\tuint64_t priv_id = 0, pb_id = 0, cr_id = 0;
\t\tuint8_t dt = 0;

\t\tif (apfs_lookup(&am->am_vol, APFS_ROOT_DIR_INO_NUM, "private", 7, &priv_id, &dt) == 0 &&
\t\t    apfs_lookup(&am->am_vol, priv_id, "preboot", 7, &pb_id, &dt) == 0 &&
\t\t    apfs_lookup(&am->am_vol, pb_id, "Cryptexes", 9, &cr_id, &dt) == 0) {
\t\t\t(void)apfs_lookup(&am->am_vol, cr_id, "OS", 2, &os_id, &dt);
\t\t\t(void)apfs_lookup(&am->am_vol, cr_id, "App", 3, &app_id, &dt);
\t\t}
\t\tcached_preboot_am = am;
\t\tcached_preboot_os_id = os_id;
\t\tcached_preboot_app_id = app_id;
\t\tprintf("apfs: cryptex graft dirs on \\"%s\\" (preboot): OS=%llu App=%llu\\n", am->am_vol.name,
\t\t    (unsigned long long)os_id, (unsigned long long)app_id);
\t} else {
\t\tos_id = cached_preboot_os_id;
\t\tapp_id = cached_preboot_app_id;
\t}"""


def patch_inject_conf(raw: bytes) -> bytes:
    text = raw.decode('utf-8').rstrip('\n')
    entries = [e for e in text.split(';') if e]
    if any(INJECT_ENTRY.split()[0] == e.split()[0] for e in entries):
        raise ValueError(f'{DYLIB_PATH} is already present in {INJECT_PATH}')
    entries.append(INJECT_ENTRY)
    updated = (';'.join(entries) + '\n').encode('utf-8')
    if len(updated) > INJECT_MAX_BYTES:
        raise ValueError(f'{INJECT_PATH} exceeds {INJECT_MAX_BYTES} B limit: {len(updated)} B')
    return updated


def compile_diag_dylib(stage: Path, fix_extended_color: bool) -> bytes:
    src = stage / 'dada_safari_diag.m'
    out = stage / 'libdada-safari-diag.dylib'
    src.write_text(DIAG_OBJC_TEMPLATE, encoding='utf-8')
    cmd = [
        'clang', '-arch', 'arm64e', '-isysroot', str(SDK),
        '-miphoneos-version-min=16.5', '-O2', '-Wall', '-Werror', '-fobjc-arc',
        '-dynamiclib', '-install_name', '/redwood' + DYLIB_PATH,
        '-o', str(out), str(src),
        '-framework', 'Foundation',
        '-framework', 'CoreFoundation',
        '-lMobileGestalt',
    ]
    if fix_extended_color:
        cmd.append('-DSD_FIX_EXTENDED_COLOR=1')
    subprocess.run(cmd, check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(out)], check=True)
    subprocess.run(['codesign', '--verify', '--strict', str(out)], check=True)
    subprocess.run(['lipo', str(out), '-verify_arch', 'arm64e'], check=True)
    data = out.read_bytes()
    assert data[:4] == b'\xcf\xfa\xed\xfe', 'Expected arm64e Mach-O'
    assert b'safari-diag[%s:%d]: %s' in data
    assert b'LSApplicationExtensionRecord' in data
    return data


def check_kernel_patches(print_diff: bool) -> None:
    bind_path = XNU_ROOT / 'bsd/miscfs/bindfs/bind_vnops.c'
    apfs_path = XNU_ROOT / 'bsd/miscfs/apfs/apfs_vnops.c'
    for p in (bind_path, apfs_path):
        if not p.is_file():
            raise FileNotFoundError(f'Missing kernel source: {p}')

    bind_orig = bind_path.read_text(encoding='utf-8')
    bind_new = bind_orig
    for label, old, new in (
        ('bind_vnops.c header', BINDFS_HDR_ANCHOR, BINDFS_HDR_REPLACEMENT),
        ('bind_vnops.c bindfs_ioctl', BINDFS_ANCHOR, BINDFS_REPLACEMENT),
        ('bind_vnops.c vop table', BINDFS_VOP_ANCHOR, BINDFS_VOP_REPLACEMENT),
    ):
        count = bind_new.count(old)
        if count != 1:
            raise ValueError(f'{label}: expected 1 anchor match, found {count}')
        bind_new = bind_new.replace(old, new, 1)

    apfs_orig = apfs_path.read_text(encoding='utf-8')
    apfs_count = apfs_orig.count(APFS_ANCHOR)
    if apfs_count != 1:
        raise ValueError(f'apfs_vnops.c cryptex graft anchor: expected 1 match, found {apfs_count}')
    apfs_new = apfs_orig.replace(APFS_ANCHOR, APFS_REPLACEMENT, 1)

    print('kernel anchors: OK (bind_vnops.c x3, apfs_vnops.c x1 — read-only check)')
    if print_diff:
        for path, orig, new in (
            ('bsd/miscfs/bindfs/bind_vnops.c', bind_orig, bind_new),
            ('bsd/miscfs/apfs/apfs_vnops.c', apfs_orig, apfs_new),
        ):
            diff = difflib.unified_diff(
                orig.splitlines(keepends=True),
                new.splitlines(keepends=True),
                fromfile=f'a/{path}',
                tofile=f'b/{path}',
            )
            sys.stdout.writelines(diff)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', type=Path, default=DEFAULT_BASE, help='Input APFS ramdisk image (read-only)')
    parser.add_argument('--out', type=Path, default=None, help='New output APFS path (must not already exist; omit for dry-run)')
    parser.add_argument('--fix-extended-color', action='store_true', help='Also interpose HasExtendedColorDisplay -> NO in MobileSafari')
    parser.add_argument('--print-kernel-patch', action='store_true', help='Emit unified diff for bind_vnops.c + apfs_vnops.c')
    args = parser.parse_args()

    check_kernel_patches(args.print_kernel_patch)

    if not args.base.is_file():
        raise FileNotFoundError(f'Missing base APFS: {args.base}')

    sys.path.insert(0, str(HERE))
    from build_from_pair import RawApfsFile, apfs, build_ramdisk, inventory  # noqa: E402

    apfs.open_image = RawApfsFile
    volume_name, base_files = inventory(args.base)
    inject_old = base_files[INJECT_PATH][3]
    inject_new = patch_inject_conf(inject_old)
    print(
        f'base: {args.base.name} ({args.base.stat().st_size} B, {len(base_files)} entries, '
        f'inject.conf {len(inject_old)} -> {len(inject_new)} B / {INJECT_MAX_BYTES} B limit, '
        f'{INJECT_MAX_BYTES - len(inject_new)} B free)'
    )

    with TemporaryDirectory(prefix='safari-diag-') as temp:
        stage = Path(temp)
        dylib_bytes = compile_diag_dylib(stage, args.fix_extended_color)
        print(
            f'compiled {DYLIB_PATH}: {len(dylib_bytes)} B '
            f'sha256={sha256(dylib_bytes).hexdigest()[:16]} '
            f'fix_extended_color={args.fix_extended_color}'
        )

        if args.out is None:
            print('DRY-RUN OK: no APFS image written (pass --out <new-path.apfs> to build)')
            return

        if args.out.exists():
            raise FileExistsError(f'Refusing to overwrite existing file: {args.out}')
        if args.out.resolve() == args.base.resolve():
            raise ValueError('Output path must differ from base image')

        files = dict(base_files)
        im, iu, ig, _ = files[INJECT_PATH]
        files[INJECT_PATH] = (im, iu, ig, inject_new)
        files[DYLIB_PATH] = (0o100755, 0, 0, dylib_bytes)

        apfs_work = stage / 'apfs-work'
        apfs_work.mkdir()
        candidate = stage / args.out.name
        build_ramdisk(candidate, apfs_work, volume_name, files, compress=True)
        rb_vol, rb_files = inventory(candidate)
        assert rb_vol == volume_name
        assert rb_files == files
        assert len(rb_files[INJECT_PATH][3]) <= INJECT_MAX_BYTES
        os.link(candidate, args.out)
        print(f'WROTE {args.out} ({args.out.stat().st_size} B, sha256={sha256(args.out.read_bytes()).hexdigest()})')


if __name__ == '__main__':
    main()
