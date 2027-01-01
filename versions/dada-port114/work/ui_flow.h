/* V104c test boot only. UIKit runs on the main queue, gesture timing off it. */
#include <sys/sysctl.h>
#include <notify.h>
#include <errno.h>
static BOOL flowSettingsActive;
#define FLOW_SETTINGS "com.dada.flow.settings.active"
static int flowFD = -1;
static unsigned flowStep;
static int flow_state(void) {
    int flags = 0;
    size_t n = sizeof(flags);
    return sysctlbyname("hw.dada_uiflow", &flags, &n, NULL, 0) == 0 && n == sizeof(flags) ? flags : 0;
}
/* Bit 5 survives a SpringBoard relaunch. A new process may not start a
 * second run once the first gesture was accepted by the kernel. */
static BOOL flow_can_start(void) { return (flow_state() & 33) == 1; }
static BOOL flow_ready(void) { return (flow_state() & 13) == 1; }
static void flow_log(const char *action) {
    char line[144];
    snprintf(line,sizeof line,"flow104c step=%u %s t=%llu state=%d",flowStep,action,page_time()/1000000,flow_state() & 31);
    icon_say(line);
}
static BOOL flow_event(unsigned type, unsigned finger, unsigned x, unsigned y) {
    struct { uint64_t tick; uint32_t type, finger, x, y; } e = {0,type,finger,x,y};
    ssize_t n;
    do { n=write(flowFD,&e,sizeof e); } while (n<0 && errno==EINTR);
    return n==sizeof e;
}
static BOOL flow_gesture(const char *name, int x, int y, int endX, int endY, int moves) {
    if (!flow_ready()) return NO;
    swipe_finish();
    if (!flow_ready()) return NO;
    flowStep++;
    flow_log(name);
    if (!strncmp(name,"desktop-",8) || strstr(name,"-page-")) {
        __atomic_store_n(&flowDown, page_time(), __ATOMIC_RELAXED);
        __atomic_store_n(&flowPass, flowStep, __ATOMIC_RELEASE);
    }
    if (!flow_event(1,9,x,y)) return NO;
    int a=x,b=y;
    BOOL ok=YES;
    if (!moves) usleep(65000);
    for (int i=1; i<=moves; ++i) {
        usleep(8000);
        a=x+(endX-x)*i/moves;
        b=y+(endY-y)*i/moves;
        if (!flow_ready() || !flow_event(2,9,a,b)) {ok=NO; break;}
    }
    if (!flow_event(3,9,a,b)) return NO;
    return ok && flow_ready();
}
static BOOL flow_up(const char *name) {
    return flow_gesture(name,32767,65280,33200,35800,18);
}
static id flow_get(id target, const char *name) {
    SEL sel=sel_registerName(name);
    if (!target || ![target respondsToSelector:sel]) return nil;
    return ((id(*)(id,SEL))objc_msgSend)(target,sel);
}
static BOOL flow_locked(void) {
    id lock=flow_get(objc_getClass("SBLockScreenManager"),"sharedInstance");
    SEL sel=sel_registerName("isUILocked");
    return [lock respondsToSelector:sel] && ((BOOL(*)(id,SEL))objc_msgSend)(lock,sel);
}
static NSString *flow_front(void) {
    id app=flow_get(UIApplication.sharedApplication,"_accessibilityFrontMostApplication");
    return flow_get(app,"bundleIdentifier");
}
static BOOL flow_find(UIView *v, UIWindow *win, NSString *bundle, CGPoint *p) {
    if (v.hidden || v.alpha < 0.05 || !v.window) return NO;
    if ([v isKindOfClass:objc_getClass("SBIconView")] || [v isKindOfClass:objc_getClass("SBIconImageView")]) {
        NSString *bid=dada_icon_bundle_id(v);
        if (bid.length && (!bundle || [bundle caseInsensitiveCompare:bid]==NSOrderedSame)) {
            CGPoint c=[v convertPoint:CGPointMake(CGRectGetMidX(v.bounds),CGRectGetMidY(v.bounds)) toView:win];
            UIView *hit=[win hitTest:c withEvent:nil];
            if (hit && CGRectContainsPoint(win.bounds,c) && ([hit isDescendantOfView:v] ||
                ([v isDescendantOfView:hit] && [bid isEqual:dada_icon_bundle_id(hit)]))) {
                CGPoint screen=[win convertPoint:c toCoordinateSpace:win.screen.coordinateSpace];
                CGRect b=win.screen.bounds;
                if (CGRectContainsPoint(b,screen) && b.size.height>b.size.width) {
                    *p=CGPointMake(screen.x*65535/b.size.width,screen.y*65535/b.size.height);
                    return YES;
                }
            }
        }
    }
    for (UIView *sub in v.subviews) if (flow_find(sub,win,bundle,p)) return YES;
    return NO;
}
static BOOL flow_icon(NSString *bid, CGPoint *p) {
    if (flow_locked()) return NO;
    NSString *front=flow_front();
    if (front.length && ![front isEqual:@"com.apple.springboard"]) return NO;
    for (UIView *image in flowViews.allObjects) {
        if (!image.window || (bid && ![bid isEqual:dada_icon_bundle_id(image)])) continue;
        UIView *icon=image;
        BOOL hidden=NO;
        for (UIView *u=image; u; u=u.superview) {
            if (u.hidden || u.alpha<0.05) {hidden=YES; break;}
            if ([u isKindOfClass:objc_getClass("SBIconView")]) icon=u;
        }
        if (!hidden && flow_find(icon,image.window,bid,p)) return YES;
    }
    for (UIScene *s in UIApplication.sharedApplication.connectedScenes) {
        if (![s isKindOfClass:UIWindowScene.class]) continue;
        for (UIWindow *win in ((UIWindowScene *)s).windows)
            if (!win.hidden && flow_find(win,win,bid,p)) return YES;
    }
    return NO;
}
static BOOL flow_home(void) {
    for (int i=0; i<16 && flow_ready(); i++) {
        __block BOOL found=NO;
        dispatch_sync(dispatch_get_main_queue(), ^{
            @try { CGPoint p; found=flow_icon(nil,&p); }
            @catch (NSException *e) { found=NO; }
        });
        if (found) return YES;
        usleep(200000);
    }
    return NO;
}
static BOOL flow_tap(NSString *bid,const char *name) {
    __block CGPoint p=CGPointZero;
    __block BOOL found=NO;
    dispatch_sync(dispatch_get_main_queue(), ^{
        @try { found=flow_icon(bid,&p); }
        @catch (NSException *e) { found=NO; }
    });
    BOOL camera=[bid isEqual:@"com.apple.camera"];
    if (!found) {
        if (!flow_home()) return NO;
        if (camera) {
            if (!flow_gesture("camera-page-left",54503,37602,28726,41800,17)) return NO;
        } else {
            if (!flow_gesture("settings-page-right",29163,48083,51444,46414,17)) return NO;
        }
        usleep(850000);
        if (!flow_home()) return NO;
        dispatch_sync(dispatch_get_main_queue(), ^{
            @try { found=flow_icon(bid,&p); }
            @catch (NSException *e) { found=NO; }
        });
    }
    if (found) return flow_gesture(name,p.x,p.y,p.x,p.y,0);
    flow_log("icon-unavailable");
    return NO;
}
static BOOL flow_pair(BOOL settings) {
    if (!flow_gesture(settings ? "settings-left":"desktop-left",57015,42597,24903,41287,19)) return NO;
    usleep(570000);
    if (!flow_gesture(settings ? "settings-right":"desktop-right",29490,45874,59636,45219,22)) return NO;
    usleep(780000);
    return flow_ready();
}
static BOOL flow_run(void) {
    for (unsigned i=0; i<160 && !(flow_state() & 16); i++) usleep(250000);
    if ((flow_state() & 23) != 17) return NO;
    usleep(270000);
    BOOL home=NO;
    for (int attempt=0; attempt<2 && !home; attempt++) {
        if ((flow_state() & 7)!=1) return NO;
        if (flow_state()&8) {
            usleep(750000);
            if ((flow_state()&15)==9) {
                flow_log("wake");
                if (!flow_event(4,1,0,0)) return NO;
                usleep(88000);
                if (!flow_event(5,1,0,0)) return NO;
                usleep(1300000);
            }
        }
        if (!flow_ready()) continue;
        __block BOOL locked=NO;
        dispatch_sync(dispatch_get_main_queue(), ^{ locked=flow_locked(); });
        if (attempt && !locked) break;
        if (!flow_up("home-swipe")) continue;
        usleep(1300000);
        home=flow_home();
    }
    if (!home) {flow_log("home-unavailable"); return NO;}
    flow_log("home-ready");
    if (!flow_pair(NO) || !flow_home() || !flow_pair(NO) || !flow_home()) return NO;
    if (!flow_tap(@"com.apple.camera","camera-tap")) return NO;
    for (int i=0; i<75 && flow_ready() && !(flow_state()&2); ++i) usleep(200000);
    BOOL live=(flow_state()&2)!=0;
    flow_log(live ? "camera-streaming":"camera-timeout");
    if (live) usleep(1800000);
    if (!flow_up("camera-home")) return NO;
    usleep(1300000);
    for (int i=0; i<25 && (flow_state()&2); ++i) usleep(200000);
    if ((flow_state()&3)!=1 || !flow_home()) return NO;
    flow_log("camera-stopped-home");
    dispatch_sync(dispatch_get_main_queue(), ^{ flowSettingsActive=NO; });
    if (!live || !flow_tap(@"com.apple.Preferences","settings-tap")) return NO;
    for (int i=0; i<50 && flow_ready(); i++) {
        usleep(200000);
        __block BOOL visible=NO;
        dispatch_sync(dispatch_get_main_queue(), ^{
            @try { visible=flowSettingsActive || [flow_front() isEqual:@"com.apple.Preferences"]; }
            @catch (NSException *e) { visible=NO; }
        });
        if (visible) {
            flow_log("settings-front");
            usleep(1500000);
            if (!flow_pair(YES) || !flow_up("settings-home")) return NO;
            usleep(1300000);
            if (!flow_home()) return NO;
            flow_log("desktop-returned");
            return flow_pair(NO) && flow_pair(NO) && !(flow_state()&2);
        }
    }
    flow_log("settings-unconfirmed");
    return NO;
}
static void start_ui_flow(void) {
    if (!flow_can_start()) return;
    int token = 0;
    BOOL registered = notify_register_dispatch(FLOW_SETTINGS,&token,dispatch_get_main_queue(),^(int t){ flowSettingsActive=YES; }) == NOTIFY_STATUS_OK;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0), ^{
        @autoreleasepool {
            flowFD=open("/dev/redwood-touch",O_WRONLY|O_CLOEXEC);
            flow_log("start");
            BOOL ok=flowFD>=0 && flow_run();
            if (!ok && flowFD>=0 && flowStep && !(flow_state()&12)) {
                /* Also lock on failure while a requested camera launch may still be pending. */
                flow_log("camera-lock-fallback");
                flow_event(4,1,0,0);
                usleep(88000);
                flow_event(5,1,0,0);
                for (int i=0;i<40 && (flow_state()&2);i++) usleep(100000);
            }
            if (flowFD>=0) close(flowFD);
            if (registered) notify_cancel(token);
            swipe_finish();
            dispatch_sync(dispatch_get_main_queue(), ^{
                flowViews = nil;
                pageTrace = NO;
            });
            flow_log(ok ? "done":"abort");
        }
    });
}

