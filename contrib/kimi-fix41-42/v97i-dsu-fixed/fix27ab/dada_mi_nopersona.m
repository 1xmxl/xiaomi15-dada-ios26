/*
 * libdada-mi-nopersona.dylib
 * Root-cause fix for Safari/WebKit blank webpage (-10814 on all 5 OS-cryptex WebKit .appex):
 *   On HakiOS (single-user, no real kpersona), MIDaemonConfiguration.deviceHasPersonas == YES
 *   causes +[MILaunchServicesDatabaseGatherer entryForBundle:inContainer:forPersona:withError:]
 *   to call _AllPersonasAssociatedWithIdentifier() which returns nil (err=nil) and silently
 *   drops all 5 WebKit ExtensionKit bundles.
 *   Proven live in auto-fix41-27aa-90s.log:
 *     p=nil  -> entry=NIL err=nil (5/5)
 *     noPers -> entry=ICLAppExtensionRecord err=nil (5/5, keys=24)
 *
 * Swizzles -[MIDaemonConfiguration deviceHasPersonas] -> NO inside installd & lsd ONLY.
 * Uses _dyld_register_func_for_add_image so zero sleep/dlopen blocking; never touches apps.
 */
#import <Foundation/Foundation.h>
#import <mach-o/dyld.h>
#import <objc/runtime.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static BOOL g_hooked;
static BOOL g_logged_call;

static void mp_log(const char *msg) {
    char buf[256];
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
    if (!g_logged_call) {
        g_logged_call = YES;
        mp_log("deviceHasPersonas -> NO");
    }
    return NO;
}

static void mp_try_hook(void) {
    if (g_hooked) return;
    Class cls = objc_getClass("MIDaemonConfiguration");
    if (cls == Nil) return;
    SEL sel = sel_registerName("deviceHasPersonas");
    Method m = class_getInstanceMethod(cls, sel);
    if (m == NULL) return;
    method_setImplementation(m, (IMP)my_deviceHasPersonas);
    g_hooked = YES;
    mp_log("hooked MIDaemonConfiguration.deviceHasPersonas");
}

static void mp_image_added(const struct mach_header *mh, intptr_t slide) {
    (void)mh; (void)slide;
    if (!g_hooked) mp_try_hook();
}

__attribute__((constructor))
static void mp_init(void) {
    const char *prog = getprogname();
    if (prog == NULL) return;
    if (strcmp(prog, "lsd") != 0 && strcmp(prog, "installd") != 0) return;
    mp_try_hook();
    if (!g_hooked) {
        _dyld_register_func_for_add_image(mp_image_added);
    }
}
