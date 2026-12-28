/*
 * libdada-wk.dylib (compile with -fno-objc-arc)
 * Unified, surgical Safari/WebKit fix for iOS 26 on HakiOS:
 *   1. In `lsd` and `installd`:
 *      Swizzles -[MIDaemonConfiguration deviceHasPersonas] -> NO so
 *      MILaunchServicesDatabaseGatherer stops dropping all 5 OS-cryptex
 *      WebKit .appex bundles (proven: enum total=854 wk=5, LSPlugInKitProxy OK).
 *   2. In `MobileSafari`, `extensionkitservice`, `runningboardd`, and `lsd`:
 *      Swizzles -[LSApplicationExtensionRecord initWithBundleIdentifier:error:]
 *      so if the orig lookup returns nil (-10814) for one of the 5 known
 *      com.apple.WebKit.* ExtensionKit bundles, it falls back cleanly to
 *      -[LSApplicationExtensionRecord initWithURL:error:] (proven OK(0) live!).
 */
#import <Foundation/Foundation.h>
#import <mach-o/dyld.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static BOOL g_is_mi_proc;
static BOOL g_is_ls_proc;
static BOOL g_hooked_mi;
static BOOL g_hooked_ls;
static int g_mi_logs;
static int g_ls_logs;

static void wk_log(const char *msg) {
    char buf[384];
    int n = snprintf(buf, sizeof(buf), "wk-fix[%s:%d]: %s\n",
                     getprogname() ?: "?", (int)getpid(), msg);
    if (n <= 0) return;
    if (n > (int)sizeof(buf) - 1) n = (int)sizeof(buf) - 1;
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd >= 0) {
        (void)write(fd, buf, (size_t)n);
        close(fd);
    }
}

static BOOL my_deviceHasPersonas(id self, SEL _cmd) {
    (void)self; (void)_cmd;
    if (g_mi_logs < 2) {
        g_mi_logs++;
        wk_log("deviceHasPersonas -> NO");
    }
    return NO;
}

static const char *wk_path_for_bid(const char *bid) {
    if (!bid) return NULL;
    if (strcmp(bid, "com.apple.WebKit.WebContent") == 0)
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/WebContentExtension.appex";
    if (strcmp(bid, "com.apple.WebKit.Networking") == 0)
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/NetworkingExtension.appex";
    if (strcmp(bid, "com.apple.WebKit.GPU") == 0)
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/GPUExtension.appex";
    if (strcmp(bid, "com.apple.WebKit.WebContent.EnhancedSecurity") == 0)
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/WebContentEnhancedSecurityExtension.appex";
    if (strcmp(bid, "com.apple.WebKit.WebContent.CaptivePortal") == 0)
        return "/System/Cryptexes/OS/System/Library/ExtensionKit/Extensions/WebContentCaptivePortalExtension.appex";
    return NULL;
}

static id (*orig_initWithBID)(id, SEL, id, NSError **);
static id my_initWithBID(id self, SEL _cmd, id bidObj, NSError **err) {
    const char *bid = [bidObj isKindOfClass:[NSString class]] ? [(NSString *)bidObj UTF8String] : NULL;
    const char *wkPath = wk_path_for_bid(bid);
    if (!wkPath) {
        return orig_initWithBID(self, _cmd, bidObj, err);
    }
    NSError *origErr = nil;
    id ret = orig_initWithBID(self, _cmd, bidObj, &origErr);
    if (ret != nil) {
        if (err) *err = origErr;
        if (g_ls_logs < 12) {
            g_ls_logs++;
            char msg[256];
            snprintf(msg, sizeof(msg), "byID %s -> ORIG OK", bid);
            wk_log(msg);
        }
        return ret;
    }
    /* orig consumed self when returning nil under CoreServices; allocate fresh instance */
    SEL urlSel = sel_registerName("initWithURL:error:");
    id fresh = ((id (*)(Class, SEL))objc_msgSend)(objc_getClass("LSApplicationExtensionRecord"), sel_registerName("alloc"));
    NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:wkPath] isDirectory:YES];
    NSError *urlErr = nil;
    id ret2 = ((id (*)(id, SEL, id, NSError **))objc_msgSend)(fresh, urlSel, url, &urlErr);
    if (ret2 != nil) {
        if (err) *err = nil;
        if (g_ls_logs < 16) {
            g_ls_logs++;
            char msg[256];
            snprintf(msg, sizeof(msg), "byID %s -> FALLBACK URL OK (orig=%ld)",
                     bid, origErr ? (long)[origErr code] : 0L);
            wk_log(msg);
        }
        return ret2;
    }
    if (err) *err = urlErr ? urlErr : origErr;
    if (g_ls_logs < 16) {
        g_ls_logs++;
        char msg[256];
        snprintf(msg, sizeof(msg), "byID %s -> FAIL orig=%ld url=%ld",
                 bid, origErr ? (long)[origErr code] : 0L, urlErr ? (long)[urlErr code] : 0L);
        wk_log(msg);
    }
    return nil;
}

static void wk_try_hook(void) {
    if (g_is_mi_proc && !g_hooked_mi) {
        Class cls = objc_getClass("MIDaemonConfiguration");
        if (cls != Nil) {
            Method m = class_getInstanceMethod(cls, sel_registerName("deviceHasPersonas"));
            if (m != NULL) {
                method_setImplementation(m, (IMP)my_deviceHasPersonas);
                g_hooked_mi = YES;
                wk_log("hooked MIDaemonConfiguration.deviceHasPersonas");
            }
        }
    }
    if (g_is_ls_proc && !g_hooked_ls) {
        Class cls = objc_getClass("LSApplicationExtensionRecord");
        if (cls != Nil) {
            Method m = class_getInstanceMethod(cls, sel_registerName("initWithBundleIdentifier:error:"));
            if (m != NULL) {
                orig_initWithBID = (typeof(orig_initWithBID))method_setImplementation(m, (IMP)my_initWithBID);
                g_hooked_ls = YES;
                wk_log("hooked LSApplicationExtensionRecord.initWithBundleIdentifier:error:");
            }
        }
    }
}

static void wk_image_added(const struct mach_header *mh, intptr_t slide) {
    (void)mh; (void)slide;
    if ((g_is_mi_proc && !g_hooked_mi) || (g_is_ls_proc && !g_hooked_ls)) {
        wk_try_hook();
    }
}

__attribute__((constructor))
static void wk_init(void) {
    const char *prog = getprogname();
    if (!prog) return;
    if (strcmp(prog, "lsd") == 0 || strcmp(prog, "installd") == 0) {
        g_is_mi_proc = YES;
    }
    if (strcmp(prog, "MobileSafari") == 0 ||
        strcmp(prog, "extensionkitservice") == 0 ||
        strcmp(prog, "runningboardd") == 0 ||
        strcmp(prog, "lsd") == 0) {
        g_is_ls_proc = YES;
    }
    if (!g_is_mi_proc && !g_is_ls_proc) return;
    wk_try_hook();
    if ((g_is_mi_proc && !g_hooked_mi) || (g_is_ls_proc && !g_hooked_ls)) {
        _dyld_register_func_for_add_image(wk_image_added);
    }
}
