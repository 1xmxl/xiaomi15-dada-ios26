/* Only Preferences with a denied bluetoothd. No CoreBluetooth link/load. */
#include <mach-o/dyld.h>
#include <sys/sysctl.h>
#include "cb_barrier116.h"
_Static_assert(ATOMIC_POINTER_LOCK_FREE==2 && ATOMIC_LONG_LOCK_FREE==2, "dyld callback requires lock-free publication");
static struct cb116_state cb116;

static int cb116_bootargs(char *p,size_t *bytes) {
    return sysctlbyname("kern.bootargs",p,bytes,NULL,0);
}
static void cb116_log(const char *event) {
    char line[96];
    int n=snprintf(line,sizeof(line),"D116 CB p=%d %s\n",(int)getpid(),event);
    if (n<=0 || (size_t)n>=sizeof(line)) return;
    int fd=open("/dev/console",O_WRONLY|O_NOCTTY|O_NONBLOCK|O_CLOEXEC);
    if (fd<0) return;
    (void)write(fd,line,(size_t)n);
    close(fd);
}
static void cb116_skip(id obj,SEL cmd) {
    (void)obj; (void)cmd;
    if (cb116_first_skip(&cb116)) cb116_log("skip _sendBarrier");
}
static bool cb116_patch(uintptr_t base) {
    uint64_t size=0;
    if (!cb116_image((const unsigned char *)base,32+CB116_MAX_CMDS,&size)) return false;
    Class cls=objc_lookUpClass("CBXpcConnection");
    if (!cls) return false;
    SEL sel=sel_registerName("_sendBarrier");
    Method method=class_getInstanceMethod(cls,sel);
    if (!method) return false;
    /* Never modify a superclass method inherited by a different class. */
    unsigned count=0;
    Method *own=class_copyMethodList(cls,&count);
    bool found=false;
    for (unsigned i=0;own && i<count;++i) if (own[i]==method) { found=true; break; }
    free(own);
    if (!found) return false;
    IMP prior=method_getImplementation(method);
    uintptr_t pc=(uintptr_t)__builtin_ptrauth_strip((void *)prior,0);
    if (!cb116_abi(class_getName(cls),sel_getName(method_getName(method)),
                   method_getTypeEncoding(method),method_getNumberOfArguments(method),
                   base,size,pc)) return false;
    IMP previous=method_setImplementation(method,(IMP)cb116_skip);
    if (previous!=prior) {
        if (method_getImplementation(method)==(IMP)cb116_skip)
            method_setImplementation(method,previous);
        return false;
    }
    return true;
}
static void cb116_try(void *unused) {
    (void)unused;
    if (!pthread_main_np()) return;
    uintptr_t base=cb116_claim(&cb116);
    if (!base) return;
    bool ok=cb116_patch(base);
    cb116_finish(&cb116,ok);
    if (ok) cb116_log("installed 23G90");
}
/* dyld guarantees the mapped load commands are readable. Never call ObjC,
 * enumerate images or synchronously dispatch under the loader lock. */
static void cb116_added(const struct mach_header *header,intptr_t slide) {
    (void)slide;
    if (atomic_load(&cb116.image)) return;
    uint64_t len;
    if (cb116_image((const unsigned char *)header,32+CB116_MAX_CMDS,&len) &&
        cb116_publish(&cb116,(uintptr_t)header))
        dispatch_async_f(dispatch_get_main_queue(),NULL,cb116_try);
}
static void cb116_start(void) {
    if (!cb116_policy(getprogname(),getenv("RW_CB_BARRIER_FIX"),cb116_bootargs)) return;
    /* Registering also delivers already-loaded images. Try synchronously
     * only after dyld returns. UIKit posts will-resign on the main thread. */
    _dyld_register_func_for_add_image(cb116_added);
    cb116_try(NULL);
    if (atomic_load(&cb116.phase)==CB116_INSTALLED) return;
    dispatch_async_f(dispatch_get_main_queue(),NULL,cb116_try);
    NSNotificationCenter *nc=[NSNotificationCenter defaultCenter];
    [nc addObserverForName:NSBundleDidLoadNotification object:nil queue:nil usingBlock:^(NSNotification *note){
        if (atomic_load(&cb116.image) && atomic_load(&cb116.phase)==CB116_IDLE)
            dispatch_async_f(dispatch_get_main_queue(),NULL,cb116_try);
    }];
    [nc addObserverForName:UIApplicationWillResignActiveNotification object:nil queue:nil usingBlock:^(NSNotification *note){
        if (pthread_main_np()) cb116_try(NULL);
        else dispatch_async_f(dispatch_get_main_queue(),NULL,cb116_try);
    }];
}
