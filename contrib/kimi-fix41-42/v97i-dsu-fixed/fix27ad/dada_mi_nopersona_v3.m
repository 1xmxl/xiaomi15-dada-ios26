/*
 * libdada-mi-nopersona.dylib (v3)
 * Keeps the proven deviceHasPersonas -> NO swizzle in lsd, installd, and
 * com.apple.MobileInstallationHelperService, and adds one-shot inspection of
 * the returned WebKit ICLAppExtensionRecord and any registerBuiltinStandaloneExtension
 * / ICLWorkspace error inside lsd.
 */
#import <Foundation/Foundation.h>
#import <mach-o/dyld.h>
#import <objc/message.h>
#import <objc/runtime.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static BOOL g_hooked_cfg;
static BOOL g_hooked_gather;
static BOOL g_hooked_ws;
static int g_call_logs;
static int g_entry_logs;
static int g_reg_logs;

static void mp_log(const char *msg) {
    char buf[512];
    int n = snprintf(buf, sizeof(buf), "mi-nopersona[%s:%d]: %s\n",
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
    if (g_call_logs < 3) {
        g_call_logs++;
        mp_log("deviceHasPersonas -> NO");
    }
    return NO;
}

static id (*orig_entryForBundle)(id, SEL, id, id, id, NSError *__autoreleasing *);
static id my_entryForBundle(id self, SEL _cmd, id b, id c, id p, NSError *__autoreleasing *e) {
    id ret = orig_entryForBundle ? orig_entryForBundle(self, _cmd, b, c, p, e) : nil;
    if (b != nil && g_entry_logs < 12) {
        @autoreleasepool {
            SEL bidSel = sel_registerName("identifier");
            NSString *bid = [b respondsToSelector:bidSel] ? ((id (*)(id, SEL))objc_msgSend)(b, bidSel) : nil;
            if (bid && [bid containsString:@"WebKit"]) {
                g_entry_logs++;
                NSDictionary *dict = nil;
                SEL dSel = sel_registerName("legacyRecordDictionary");
                if (ret && [ret respondsToSelector:dSel]) {
                    dict = ((id (*)(id, SEL))objc_msgSend)(ret, dSel);
                }
                NSURL *u = nil;
                SEL uSel = sel_registerName("bundleURL");
                if (ret && [ret respondsToSelector:uSel]) {
                    u = ((id (*)(id, SEL))objc_msgSend)(ret, uSel);
                }
                BOOL secured = NO;
                SEL sSel = sel_registerName("isSecuredSystemContent");
                if (ret && [ret respondsToSelector:sSel]) {
                    secured = ((BOOL (*)(id, SEL))objc_msgSend)(ret, sSel);
                }
                id extAttr = dict[@"EXAppExtensionAttributes"] ?: dict[@"NSExtension"];
                id extPt = [extAttr isKindOfClass:[NSDictionary class]] ? extAttr[@"EXExtensionPointIdentifier"] ?: extAttr[@"NSExtensionPointIdentifier"] : nil;
                id appType = dict[@"ApplicationType"];
                id isPl = dict[@"IsPlaceholder"];
                id puid = dict[@"PersonaUniqueString"] ?: dict[@"CFBundlePersonaUniqueString"];
                char msg[440];
                snprintf(msg, sizeof(msg),
                         "WK %s -> %s keys=%lu sec=%d type=%s pl=%s ext=%s pers=%s url=%s",
                         bid.UTF8String,
                         ret ? class_getName([ret class]) : "NIL",
                         (unsigned long)(dict ? dict.count : 0),
                         secured ? 1 : 0,
                         appType ? [[appType description] UTF8String] : "-",
                         isPl ? [[isPl description] UTF8String] : "-",
                         extPt ? [[extPt description] UTF8String] : "-",
                         puid ? [[puid description] UTF8String] : "-",
                         u ? u.path.UTF8String : "-");
                mp_log(msg);
            }
        }
    }
    return ret;
}

static BOOL (*orig_regStandalone)(id, SEL, id, id, id, id, id, NSError *__autoreleasing *);
static BOOL my_regStandalone(id self, SEL _cmd, id rec, id pers, id uuid, id ctx, id obs, NSError *__autoreleasing *err) {
    NSError *localErr = nil;
    BOOL ok = orig_regStandalone ? orig_regStandalone(self, _cmd, rec, pers, uuid, ctx, obs, &localErr) : NO;
    if (err) *err = localErr;
    if (g_reg_logs < 16) {
        @autoreleasepool {
            SEL bidSel = sel_registerName("bundleIdentifier");
            NSString *bid = (rec && [rec respondsToSelector:bidSel]) ? ((id (*)(id, SEL))objc_msgSend)(rec, bidSel) : nil;
            if (!bid || [bid containsString:@"WebKit"]) {
                g_reg_logs++;
                char msg[384];
                snprintf(msg, sizeof(msg), "regStandalone(%s, p=%s) ok=%d err=%s:%ld(%s)",
                         bid ? bid.UTF8String : "?",
                         pers ? [[pers description] UTF8String] : "nil",
                         ok ? 1 : 0,
                         localErr ? localErr.domain.UTF8String : "-",
                         localErr ? (long)localErr.code : 0L,
                         localErr ? localErr.localizedDescription.UTF8String : "");
                mp_log(msg);
            }
        }
    }
    return ok;
}

static void mp_try_hook(void) {
    if (!g_hooked_cfg) {
        Class cls = objc_getClass("MIDaemonConfiguration");
        if (cls != Nil) {
            Method m = class_getInstanceMethod(cls, sel_registerName("deviceHasPersonas"));
            if (m != NULL) {
                method_setImplementation(m, (IMP)my_deviceHasPersonas);
                g_hooked_cfg = YES;
                mp_log("hooked MIDaemonConfiguration.deviceHasPersonas");
            }
        }
    }
    if (!g_hooked_gather) {
        Class gcls = objc_getClass("MILaunchServicesDatabaseGatherer");
        if (gcls != Nil) {
            Method m = class_getClassMethod(gcls, sel_registerName("entryForBundle:inContainer:forPersona:withError:"));
            if (m != NULL) {
                orig_entryForBundle = (typeof(orig_entryForBundle))method_setImplementation(m, (IMP)my_entryForBundle);
                g_hooked_gather = YES;
                mp_log("hooked MILaunchServicesDatabaseGatherer.entryForBundle");
            }
        }
    }
    if (!g_hooked_ws) {
        Class wcls = objc_getClass("LSApplicationWorkspace");
        if (wcls != Nil) {
            Method m = class_getInstanceMethod(wcls, sel_registerName("registerBuiltinStandaloneExtension:personaUniqueStrings:operationUUID:requestContext:saveObserver:registrationError:"));
            if (m != NULL) {
                orig_regStandalone = (typeof(orig_regStandalone))method_setImplementation(m, (IMP)my_regStandalone);
                g_hooked_ws = YES;
                mp_log("hooked LSApplicationWorkspace.registerBuiltinStandaloneExtension");
            }
        }
    }
}

static void mp_image_added(const struct mach_header *mh, intptr_t slide) {
    (void)mh; (void)slide;
    if (!g_hooked_cfg || !g_hooked_gather || !g_hooked_ws) mp_try_hook();
}

__attribute__((constructor))
static void mp_init(void) {
    const char *prog = getprogname();
    if (prog == NULL) return;
    if (strcmp(prog, "lsd") != 0 &&
        strcmp(prog, "installd") != 0 &&
        strcmp(prog, "com.apple.MobileInstallationHelperService") != 0) {
        return;
    }
    mp_try_hook();
    if (!g_hooked_cfg || !g_hooked_gather || !g_hooked_ws) {
        _dyld_register_func_for_add_image(mp_image_added);
    }
}
