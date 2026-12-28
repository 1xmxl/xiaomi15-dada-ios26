/*
 * libdada-mi-nopersona.dylib (v2)
 * Root-cause fix for Safari/WebKit blank webpage (-10814 on all 5 OS-cryptex WebKit .appex):
 *   On HakiOS (single-user, no real kpersona), MIDaemonConfiguration.deviceHasPersonas == YES
 *   causes +[MILaunchServicesDatabaseGatherer entryForBundle:inContainer:forPersona:withError:]
 *   to call _AllPersonasAssociatedWithIdentifier() -> nil (err=nil) and silently drop all 5
 *   WebKit ExtensionKit bundles.
 *
 * Swizzles -[MIDaemonConfiguration deviceHasPersonas] -> NO inside lsd, installd, and
 * com.apple.MobileInstallationHelperService ONLY. Also logs first 8 entryForBundle: calls
 * for live verification without modifying behavior.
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
static int g_call_logs;
static int g_entry_logs;

static void mp_log(const char *msg) {
    char buf[384];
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
    if (g_call_logs < 4) {
        g_call_logs++;
        mp_log("deviceHasPersonas -> NO");
    }
    return NO;
}

static id (*orig_entryForBundle)(id, SEL, id, id, id, NSError *__autoreleasing *);
static id my_entryForBundle(id self, SEL _cmd, id b, id c, id p, NSError *__autoreleasing *e) {
    id ret = orig_entryForBundle ? orig_entryForBundle(self, _cmd, b, c, p, e) : nil;
    if (b != nil && g_entry_logs < 24) {
        @autoreleasepool {
            SEL bidSel = sel_registerName("identifier");
            NSString *bid = [b respondsToSelector:bidSel] ? ((id (*)(id, SEL))objc_msgSend)(b, bidSel) : nil;
            if (bid && ([bid containsString:@"WebKit"] || g_entry_logs < 4)) {
                g_entry_logs++;
                char msg[256];
                snprintf(msg, sizeof(msg), "entryForBundle(%s, p=%s) -> %s err=%ld",
                         bid.UTF8String,
                         p ? [[p description] UTF8String] : "nil",
                         ret ? class_getName([ret class]) : "NIL",
                         (e && *e) ? (long)[*e code] : 0L);
                mp_log(msg);
            }
        }
    }
    return ret;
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
            SEL sel = sel_registerName("entryForBundle:inContainer:forPersona:withError:");
            Method m = class_getClassMethod(gcls, sel);
            if (m != NULL) {
                orig_entryForBundle = (typeof(orig_entryForBundle))method_setImplementation(m, (IMP)my_entryForBundle);
                g_hooked_gather = YES;
                mp_log("hooked MILaunchServicesDatabaseGatherer.entryForBundle");
            }
        }
    }
}

static void mp_image_added(const struct mach_header *mh, intptr_t slide) {
    (void)mh; (void)slide;
    if (!g_hooked_cfg || !g_hooked_gather) mp_try_hook();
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
    if (!g_hooked_cfg || !g_hooked_gather) {
        _dyld_register_func_for_add_image(mp_image_added);
    }
}
