/*
 * libdada-wk.dylib (v2, -fno-objc-arc)
 * 1. lsd/installd: MIDaemonConfiguration.deviceHasPersonas -> NO
 * 2. MobileSafari/extensionkitservice/runningboardd/lsd:
 *    LSApplicationExtensionRecord initWithBundleIdentifier:error: fallback to
 *    initWithURL:error: for the 5 com.apple.WebKit.* cryptex bundles.
 * 3. MobileSafari ONLY: logs the exact caller symbol of the fallback +
 *    any NSError / RBSLaunchRequest / _EX / extensionPointRecord lookup
 *    involved when WebKit tries to launch WebContent/Networking/GPU.
 */
#import <Foundation/Foundation.h>
#import <mach-o/dyld.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <dlfcn.h>
#include <execinfo.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static BOOL g_is_mi_proc;
static BOOL g_is_ls_proc;
static BOOL g_is_safari;
static BOOL g_hooked_mi;
static BOOL g_hooked_ls;
static BOOL g_hooked_safari_diag;
static int g_mi_logs;
static int g_ls_logs;
static int g_err_logs;
static int g_ep_logs;
static int g_rbs_logs;

static void wk_log(const char *msg) {
    char buf[512];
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

static void log_caller(const char *tag) {
    void *bt[8];
    int n = backtrace(bt, 8);
    char line[440];
    int pos = snprintf(line, sizeof(line), "%s bt:", tag);
    for (int i = 2; i < n && pos < (int)sizeof(line) - 48; i++) {
        Dl_info info;
        if (dladdr(bt[i], &info) && info.dli_sname) {
            pos += snprintf(line + pos, sizeof(line) - (size_t)pos, " %.60s", info.dli_sname);
        } else if (dladdr(bt[i], &info) && info.dli_fname) {
            const char *base = strrchr(info.dli_fname, '/');
            pos += snprintf(line + pos, sizeof(line) - (size_t)pos, " %s+%p",
                            base ? base + 1 : info.dli_fname,
                            (void *)((char *)bt[i] - (char *)info.dli_fbase));
        }
    }
    wk_log(line);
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
        if (g_ls_logs < 8) {
            g_ls_logs++;
            char msg[256];
            snprintf(msg, sizeof(msg), "byID %s -> ORIG OK", bid);
            wk_log(msg);
        }
        return ret;
    }
    SEL urlSel = sel_registerName("initWithURL:error:");
    id fresh = ((id (*)(Class, SEL))objc_msgSend)(objc_getClass("LSApplicationExtensionRecord"), sel_registerName("alloc"));
    NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:wkPath] isDirectory:YES];
    NSError *urlErr = nil;
    id ret2 = ((id (*)(id, SEL, id, NSError **))objc_msgSend)(fresh, urlSel, url, &urlErr);
    if (ret2 != nil) {
        if (err) *err = nil;
        if (g_ls_logs < 6) {
            g_ls_logs++;
            char msg[256];
            snprintf(msg, sizeof(msg), "byID %s -> FALLBACK OK (orig=%ld)",
                     bid, origErr ? (long)[origErr code] : 0L);
            wk_log(msg);
            if (g_is_safari && g_ls_logs <= 3) log_caller(bid);
        }
        return ret2;
    }
    if (err) *err = urlErr ? urlErr : origErr;
    if (g_ls_logs < 8) {
        g_ls_logs++;
        char msg[256];
        snprintf(msg, sizeof(msg), "byID %s -> FAIL orig=%ld url=%ld",
                 bid, origErr ? (long)[origErr code] : 0L, urlErr ? (long)[urlErr code] : 0L);
        wk_log(msg);
    }
    return nil;
}

static id (*orig_extPt)(id, SEL);
static id my_extPt(id self, SEL _cmd) {
    id ret = orig_extPt(self, _cmd);
    if (g_is_safari && g_ep_logs < 8) {
        NSString *bid = [self respondsToSelector:sel_registerName("bundleIdentifier")]
            ? ((id (*)(id, SEL))objc_msgSend)(self, sel_registerName("bundleIdentifier")) : nil;
        if (bid && [bid containsString:@"WebKit"]) {
            g_ep_logs++;
            char msg[320];
            snprintf(msg, sizeof(msg), "extPt(%s) -> %s",
                     [bid UTF8String], ret ? [[ret description] UTF8String] : "NIL");
            wk_log(msg);
        }
    }
    return ret;
}

static id (*orig_rbsExec)(id, SEL, NSError **);
static id my_rbsExec(id self, SEL _cmd, NSError **err) {
    NSError *localErr = nil;
    id ret = orig_rbsExec(self, _cmd, &localErr);
    if (err) *err = localErr;
    if (g_is_safari && g_rbs_logs < 16) {
        g_rbs_logs++;
        NSString *desc = [self description];
        char msg[440];
        snprintf(msg, sizeof(msg), "RBS exec ret=%d err=%s:%ld %.180s req=%.120s",
                 ret ? 1 : 0,
                 localErr ? [[localErr domain] UTF8String] : "-",
                 localErr ? (long)[localErr code] : 0L,
                 localErr ? [[localErr localizedDescription] UTF8String] : "",
                 desc ? [desc UTF8String] : "");
        wk_log(msg);
    }
    return ret;
}

static id (*orig_errInit)(id, SEL, id, NSInteger, id);
static id my_errInit(id self, SEL _cmd, id dom, NSInteger code, id ui) {
    id ret = orig_errInit(self, _cmd, dom, code, ui);
    if (g_is_safari && g_err_logs < 24 && dom && code != 0) {
        const char *ds = [dom isKindOfClass:[NSString class]] ? [(NSString *)dom UTF8String] : "";
        if (strstr(ds, "Extension") || strstr(ds, "RBS") || strstr(ds, "WebKit") ||
            strstr(ds, "BrowserEngine") || strstr(ds, "XPC") || strstr(ds, "OSStatus") ||
            code == -10814 || code == -54) {
            g_err_logs++;
            NSString *ld = [ui isKindOfClass:[NSDictionary class]] ? [ui objectForKey:NSLocalizedDescriptionKey] : nil;
            char msg[420];
            snprintf(msg, sizeof(msg), "ERR %s:%ld %.200s",
                     ds, (long)code, ld ? [[ld description] UTF8String] : "");
            wk_log(msg);
        }
    }
    return ret;
}

static BOOL (*orig_safari_ok)(id, SEL, id *);
static BOOL my_safari_ok(id self, SEL _cmd, id *err) {
    id localErr = nil;
    BOOL ok = orig_safari_ok(self, _cmd, &localErr);
    if (err) *err = localErr;
    if (g_is_safari && g_rbs_logs < 20) {
        g_rbs_logs++;
        char msg[360];
        snprintf(msg, sizeof(msg), "RBS bool=%d err=%s",
                 ok ? 1 : 0, localErr ? [[localErr description] UTF8String] : "nil");
        wk_log(msg);
    }
    return ok;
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
            if (g_is_safari) {
                Method m2 = class_getInstanceMethod(cls, sel_registerName("extensionPointRecord"));
                if (m2 != NULL) {
                    orig_extPt = (typeof(orig_extPt))method_setImplementation(m2, (IMP)my_extPt);
                }
            }
        }
    }
    if (g_is_safari && !g_hooked_safari_diag) {
        Class eCls = objc_getClass("NSError");
        if (eCls != Nil && !orig_errInit) {
            Method em = class_getInstanceMethod(eCls, sel_registerName("initWithDomain:code:userInfo:"));
            if (em != NULL) {
                orig_errInit = (typeof(orig_errInit))method_setImplementation(em, (IMP)my_errInit);
            }
        }
        Class rCls = objc_getClass("RBSLaunchRequest");
        if (rCls != Nil) {
            Method rm = class_getInstanceMethod(rCls, sel_registerName("execute:"));
            if (rm != NULL && !orig_safari_ok) {
                orig_safari_ok = (typeof(orig_safari_ok))method_setImplementation(rm, (IMP)my_safari_ok);
            }
            Method rm2 = class_getInstanceMethod(rCls, sel_registerName("executeWithError:"));
            if (rm2 != NULL && !orig_rbsExec) {
                orig_rbsExec = (typeof(orig_rbsExec))method_setImplementation(rm2, (IMP)my_rbsExec);
            }
            if (orig_safari_ok || orig_rbsExec) {
                g_hooked_safari_diag = YES;
                wk_log("hooked Safari diag (NSError + RBSLaunchRequest)");
            }
        }
    }
}

static void wk_image_added(const struct mach_header *mh, intptr_t slide) {
    (void)mh; (void)slide;
    if ((g_is_mi_proc && !g_hooked_mi) ||
        (g_is_ls_proc && !g_hooked_ls) ||
        (g_is_safari && !g_hooked_safari_diag)) {
        wk_try_hook();
    }
}

__attribute__((constructor))
static void wk_init(void) {
    const char *prog = getprogname();
    if (!prog) return;
    if (strcmp(prog, "lsd") == 0 || strcmp(prog, "installd") == 0) g_is_mi_proc = YES;
    if (strcmp(prog, "MobileSafari") == 0) { g_is_ls_proc = YES; g_is_safari = YES; }
    else if (strcmp(prog, "extensionkitservice") == 0 ||
             strcmp(prog, "runningboardd") == 0 ||
             strcmp(prog, "lsd") == 0) {
        g_is_ls_proc = YES;
    }
    if (!g_is_mi_proc && !g_is_ls_proc) return;
    wk_try_hook();
    if ((g_is_mi_proc && !g_hooked_mi) ||
        (g_is_ls_proc && !g_hooked_ls) ||
        (g_is_safari && !g_hooked_safari_diag)) {
        _dyld_register_func_for_add_image(wk_image_added);
    }
}
